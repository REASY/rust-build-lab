# Where did those 16 minutes go?

Here’s a line of Rust I would have skipped over in a code review.

```rust
self.actual.call(peer, request).await
```

That’s the entire body of `HeldSnapshot::call`. If you’d asked me to find something expensive on that line, I’d have followed the call into `actual`.

The method lives in a supervisor test for [Wakeframe](https://github.com/REASY/wakeframe), a Rust runtime for AI agents. The supervisor launches an agent in a Firecracker microVM. It can checkpoint the VM between turns and restore it when the session resumes.

In one compiler trace, I attributed **82.5 seconds** of trait checking to work under that method. In the same trace, LLVM object emission took 17.6 seconds and linking took 3.4.

I’d already made the supervisor’s library test executable 130 MiB smaller. Then I replayed the compiler command for that one test target with and without a change to twelve adapters. The patched version compiled **16 minutes and 29 seconds** faster in that pair. The patch saved all of **10,312 bytes**.

I’d spent quite a while looking for those minutes in the wrong file.

## A fairly convincing suspect

At the [revision I timed](article-evidence/README.md#how-big-were-the-two-workspaces), Wakeframe had 65 workspace packages and 3,987 `.rs` files. Tokei counted **1.73 million lines of Rust**. [Just over a million](article-evidence/README.md#how-much-of-wakeframe-was-test-code) belonged to tests and their private helpers.

In the supervisor service package alone, about 69,000 of the 110,000 lines were test code. The package didn’t even have a top-level `tests/` directory.

My `target/` directory had grown to about 55 GiB. I [counted 149 test executables](article-evidence/wakeframe.json) weighing in at 14.62 GiB between them. The supervisor’s library test was a single 673.6 MiB file.

I expected a lot of debug information. The surprise was the string table.

| Supervisor library test | Before | After the transport changes | Reduction |
| --- | ---: | ---: | ---: |
| Entire ELF file | 673.60 MiB | 543.15 MiB | 130.45 MiB |
| `.strtab` | 370.16 MiB | 271.02 MiB | 99.15 MiB |
| `.text` | 176.26 MiB | 157.56 MiB | 18.69 MiB |
| `.symtab` | 29.92 MiB | 27.36 MiB | 2.56 MiB |

The rows below the first are selected sections of the file. Before the change, `.strtab` was more than twice the size of `.text`. About **76% of the bytes I got back** came out of that one string table.

On Linux, set `binary` to the path of an unstripped executable and try this.

```bash
readelf -SW "$binary" | grep -E '\.(text|strtab|symtab|dynstr|debug_info|debug_line) '
readelf -lW "$binary"
```

The first command shows [ELF sections](https://gabi.xinuos.com/elf/03-sheader.html). The sizes are hexadecimal. A symbol in `.symtab` can refer to its name by an offset into `.strtab`. Rust’s mangled names can describe some fairly elaborate types. The longest function name I recorded ran to 1,689 characters.

The second command shows [the segments the loader sees](https://gabi.xinuos.com/elf/07-pheader.html). Look for `LOAD` and the section-to-segment mapping below it. In the lab server executable I’ll get to shortly, `.dynstr` is mapped. The ordinary `.strtab`, `.symtab` and the DWARF sections sit outside the loadable segments. They still take up space every time I keep another copy of the file. To find out what’s resident while the service handles requests, I’d run that workload and look at [`/proc/PID/smaps`](https://man7.org/linux/man-pages/man5/proc_pid_smaps.5.html).

One name kept turning up in the supervisor’s symbols. It was `tonic`, the Rust gRPC library. Inside those long names was a detail that seemed spectacularly uninteresting to a server. How had this particular caller asked it to stop?

## How far does a type travel?

Two `async move { … }` blocks at different source locations can look identical and still have distinct [anonymous future types](https://doc.rust-lang.org/reference/expressions/block-expr.html#async-blocks). I was passing those futures straight through to tonic. Its [`serve_with_incoming_shutdown`](https://docs.rs/tonic/latest/tonic/transport/server/struct.Router.html#method.serve_with_incoming_shutdown) is generic over the shutdown signal, the stream of connections and the connection type, among other things.

When rustc collects the [concrete instances it needs to generate](https://rustc-dev-guide.rust-lang.org/backend/monomorph.html), a different shutdown type can give it a different instance of the serving function. That distinction can travel into other generic code. How much survives in the executable depends on what gets used, inlined, shared or discarded.

I built a little job queue called [Rust Build Lab](README.md) so you can try these experiments without waiting 23 minutes. By the same count, the whole lab workspace comes to **449 lines of Rust**. Here’s [how it starts the gRPC health server](crates/transport/src/lib.rs).

```rust
use std::future::Future;
use tokio::net::TcpListener;
use tokio_stream::wrappers::TcpListenerStream;

type Shutdown = std::pin::Pin<Box<dyn Future<Output = ()> + Send + 'static>>;

pub async fn health<F: Future<Output = ()> + Send + 'static>(
    listener: TcpListener,
    stop: F,
) -> Result<(), tonic::transport::Error> {
    serve_health(listener, Box::pin(stop)).await
}

async fn serve_health(
    listener: TcpListener,
    stop: Shutdown,
) -> Result<(), tonic::transport::Error> {
    let (_reporter, service) = tonic_health::server::health_reporter();
    tonic::transport::Server::builder()
        .add_service(service)
        .serve_with_incoming_shutdown(TcpListenerStream::new(listener), stop)
        .await
}
```

How far does `F` travel? As far as the call to `serve_health`.

On its own, `Box::pin(stop)` gives you a `Pin<Box<F>>`. There’s `F`, still in the type. The important bit is `stop: Shutdown`. That parameter tells Rust to coerce the pinned box to `Shutdown` at the call site. The little `health` wrapper stays generic. Inside `serve_with_incoming_shutdown`, tonic sees the same shutdown type for every caller.

I wanted a faster build out of this, too. If two callers differ only in how they ask the server to stop, why send two versions of tonic’s serving loop through LLVM? Even if the linker throws one copy away, it can’t give me back the time I spent compiling it.

The box can cost an allocation, and polling through the trait object uses dynamic dispatch. I’m quite comfortable investigating that trade for a signal I install once at startup. I’d want to know a lot more about the workload before doing it for every task I spawn.

In Wakeframe I also gave Unix sockets, TCP and TLS a common connection enum and put the incoming streams behind one type. Function symbol names containing `serve_with_incoming_shutdown` went from 1,740 to 46. Those containing `tonic` went from 93,655 to 10,594. A function in Wakeframe can mention a tonic type in its name, so I treat those counts as a clue. The section sizes tell me what happened to the file. Several changes landed together. I can’t say how many bytes or seconds, if any, I saved by erasing the shutdown type alone.

In the little job queue, changing both HTTP and gRPC shutdown wrappers **grew** the server by 80,072 bytes. [The server has one call site for each](crates/server/src/main.rs). The tests link separately. More call sites in the tests give the server executable nothing extra to share.

Back in Wakeframe I had a much smaller file. I was still waiting 17 minutes and 35 seconds for it to compile.

## The last ten minutes

Open a [Cargo timing report](https://doc.rust-lang.org/cargo/reference/timings.html) and start at the right edge. Find the last job to finish. Then find the second to last.

Here are three library test targets from [one Wakeframe build](article-evidence/wakeframe.json). Start and finish times are seconds from the start of the build.

| Library test | Started | Ran for | Finished |
| --- | ---: | ---: | ---: |
| Gateway | 125.92 | 338.59 | 464.51 |
| Supervisor core | 275.62 | 479.34 | 754.96 |
| Supervisor service | 325.16 | 1,054.83 | 1,379.99 |

Cargo counted 339 fresh units and 464 dirty ones. The build finished at 1,380 seconds. For the last **625 seconds** the only unit left was the supervisor service test.

Suppose I could make that compilation instantaneous. If everything else kept exactly the same schedule, I’d still be waiting for supervisor core until 754.96 seconds. Keep that in mind when I get to the 16 minutes.

I captured the rustc invocation Cargo had used for the supervisor test. Asking Cargo for one package in isolation can change [which features get enabled](https://doc.rust-lang.org/cargo/reference/features.html#feature-unification) and which dependency artifacts it picks up. I wanted to know what kept *this* compiler process busy.

## A quarter of a million cheap questions

For a diagnostic run, I started with a fresh incremental directory and enabled rustc’s [self-profiler](https://doc.rust-lang.org/unstable-book/compiler-flags/self-profile.html), query keys and `-Ztime-passes`. It took 27 minutes and 52 seconds and left behind 3.5 GiB of trace data. That’s a lot of disk space to spend investigating a disk space problem.

At first the cost seemed spread all over the compiler. Type checking took 644 seconds, MIR borrow checking 529, and the monomorphization collector spent 456 walking its graph. Where would you start?

All three can ask rustc questions. Answering one [query](https://rustc-dev-guide.rust-lang.org/query.html) can involve asking several more. If I charge the entire interval to the caller and then add the time spent answering those questions, I count the same second twice.

I used `analyzeme` to get [self-time](https://github.com/rust-lang/measureme/blob/master/analyzeme/src/analysis.rs). Take a recorded interval and subtract its direct children on the same thread. Keep in mind that two threads can still accumulate a second apiece in one second of wall time.

One query kept showing up under all three phases. Here’s my [recorded breakdown](article-evidence/README.md#what-survives-from-wakeframe) of `evaluate_obligation` provider calls by the trait rustc was evaluating.

| Trait | Provider calls | Self-time |
| --- | ---: | ---: |
| `Send` | 455,933 | 894.5 s |
| `Sync` | 360,286 | 676.0 s |
| Everything else | 259,920 | 1.5 s |

That last row deserves a second look. A quarter of a million calls took a second and a half **between them**.

Grouping the same work by enclosing method put `HeldSnapshot::call` near the top, with 82.5 seconds across compiler phases. That’s an attribution in one instrumented trace. Deleting the method might move some of those questions to another caller.

```rust
self.actual.call(peer, request).await
```

This time I looked at the field.

## The future was already boxed

`HeldSnapshot` owned a `SupervisorHandler` outright. Another expensive adapter, `EvidenceOnlyHandler`, shared one.

```rust
struct EvidenceOnlyHandler {
    inner: Arc<SupervisorHandler>,
}
```

The supervisor knows about sessions, admission, an execution queue, evidence and publication readers. The queue contains a channel sender. Follow the type of a message through that channel and you’re off on a tour of requests, replies and errors.

Here’s the bit I’d missed. I was already using [`#[async_trait]`](https://docs.rs/async-trait/latest/async_trait/). With its default settings, the async `call` method returns something like this.

```rust
Pin<Box<dyn Future<Output = Result<ControlResponse, ServiceError>> + Send + 'a>>
```

The adapter makes its own future, even if all it does is await the one it got back. To turn that outer future into a `dyn Future + Send`, rustc has to establish that it’s safe to send. It captures `&self`. That reference can travel to another thread even before the first poll.

Here’s one branch of the argument for the adapter with the `Arc`.

```text
The forwarding future must be Send
  └─ it captures &EvidenceOnlyHandler, which must be Send
      └─ EvidenceOnlyHandler must be Sync
          └─ Arc<SupervisorHandler> must be Sync
              └─ SupervisorHandler must be Send + Sync
                  └─ sessions, admission, queue, evidence, publications …
```

The middle two steps follow from the rules for [`Sync`](https://doc.rust-lang.org/std/marker/trait.Sync.html) and [`Arc`](https://doc.rust-lang.org/std/sync/struct.Arc.html#thread-safety). Atomic reference counting takes care of sharing ownership. The contents still have to be safe to share.

There’s another place those requirements show up. To implement the RPC interface at all, the adapter must satisfy its supertraits.

```rust
pub trait RpcHandler: Send + Sync + 'static {
    // ...
}
```

I found this particularly frustrating. I’d already written down exactly what the adapter needed to know about the handler. So I tried storing it that way.

```diff
-    inner: Arc<SupervisorHandler>,
+    inner: Arc<dyn RpcHandler>,
```

The concrete handler still has to implement `RpcHandler`. Inside the adapter, [the trait object carries its supertrait guarantees](https://doc.rust-lang.org/reference/types/trait-object.html). That gives the compiler a much shorter answer when it asks whether the field is safe to share.

Why would rustc need the long answer more than once? It caches query results, but the key can include the predicate and the environment in which it must hold. Two questions that both look like “is this safe to send?” in a summary can involve different futures and different assumptions. That’s a plausible explanation for some of the repeated work. I can’t tell from the trace summary which subproblems rustc reused.

I’d reached for type erasure twice. With `dyn Future`, I wanted rustc to **generate fewer versions of the server**. With `dyn RpcHandler`, I wanted it to **have less to prove about a forwarding method**.

That’s why it matters where I put the `dyn`. By the time I hand a boxed `dyn Future + Send` to [Tokio](https://docs.rs/tokio/latest/tokio/task/fn.spawn.html), I’ve already asked rustc to prove that the future is `Send`. Changing what the adapter stores gives rustc a shorter way to prove that the `&self` it captures is safe to send.

Ten fields kept their `Arc`. Coercing an existing `Arc` to a trait object reuses the allocation. Two adapters, including `HeldSnapshot`, went from owning a handler inline to owning a `Box<dyn RpcHandler>`. I kept the concrete type in one fixture that needed access to the handler’s internal state. One of the changed adapters, `EvidenceOnlyHandler`, is in the real service. I care about the cost of dispatch there even though I timed a test build.

## Three clocks

Then I turned the profiler off.

| Supervisor service library test | Concrete handlers | Trait objects |
| --- | ---: | ---: |
| Compilation wall time | 23m 12.50s | 6m 43.57s |
| User CPU time | 1,305.14 s | 403.56 s |
| Incremental directory | 748.4 MiB | 731.0 MiB |
| Executable | 569,531,368 bytes | 569,521,056 bytes |
| Peak RSS during compilation | 3.32 GiB | 3.48 GiB |

I replayed the compiler command from Wakeframe `89b998ca8` with and without the handler patch committed as `e6a003eb5`. **Both versions already had the shutdown fix** from `950b7b4e8`. Same compiler, features and dependency artifacts. Each invocation got its own output directory and an empty incremental cache. The handler patch replaced 16 lines across 12 files.

The difference was **988.93 seconds, or 71.0%**, in one pair. User CPU time fell by 69.1%. Peak memory rose.

Those two rustc processes overlapped on a shared host. I can’t account for the full difference between the original 17m 35s in Cargo’s timeline and the 23m 12.50s replay. The 27m 52s trace was a third run with instrumentation. The only subtraction I’m willing to make for the headline is straight across the first row of this table.

All 632 test names survived. Of those, 605 passed and 27 were ignored. The wider workspace run had 10,953 passes and three failures. The affected executables matched their baseline hashes and passed individual and full-binary replays. The original run still failed.

I haven’t measured the change in end-to-end workspace time or the runtime cost of the new indirect calls. The [available records](article-evidence/README.md) include the Cargo timeline and the later replays. The original supervisor trace and the raw timing logs behind this table aren’t in the published data.

I keep coming back to the fourth row. **10,312 bytes.** Had I carried on sorting symbols by size, I doubt I’d ever have found those 16 minutes.

## What happens if I take out `Send`?

You can try this without building Wakeframe. All you need for this part is [the lab checkout](README.md#requirements), the pinned compiler, Bash, GNU time and Python.

```bash
./benchmarks/obligations.sh
```

[The entire program](experiments/obligations.rs) fits on a couple of screens. Its one useful method returns 42. Nobody ever runs it.

I gave `Application` eleven levels of branching. Left and right use different type constructors and [`PhantomData`](https://doc.rust-lang.org/reference/special-types-and-traits.html#phantomdatat), so the leaves have 2,048 distinct type paths without storing 2,048 pieces of application data. Eight adapters hold either `Arc<Application>` or `Arc<dyn Handler>`. Each asks a little function to check a future.

```rust
fn assert_send(_: impl Future<Output = usize> + Send) {}

// Inside each adapter
assert_send(async move {
    std::future::ready(()).await;
    self.0.read()
});
```

The script asks rustc for [metadata only](https://doc.rust-lang.org/rustc/command-line-arguments.html#--emit-specifies-the-types-of-output-files-to-generate). No Cargo, Tokio, HTTP server, final machine code or linker. In [six alternating pairs](measurements/obligations.csv) on Rust 1.100.1, median wall times were 0.34 s with the concrete field and 0.06 s with the trait object. A [separate nightly run](measurements/nightly.txt) reported 0.422 s and 0.033 s in `type_check_crate`.

Here’s what goes wrong if I add up the query times from that nightly run. How did rustc fit **707 ms** of `typeck_root` self-time into **422 ms** of type checking?

Open the [intervals](article-evidence/query-intervals.csv). About 146 ms in, threads 4 and 5 both started a `typeck_root` query. One ran for 117 ms, the other for 90 ms, almost entirely inside the first one’s time on the clock. Across 18 calls, the [inclusive times](article-evidence/query-summary.csv) add up to 719 ms. Mark the intervals on a single timeline and they cover just 368 ms.

Now erase the `+ Send` in `assert_send`. How much of the difference between concrete and erased fields should disappear?

Look at the second row.

| `Handler` requires `Send + Sync` | Future must be `Send` | Concrete field | Trait object |
| --- | --- | ---: | ---: |
| Yes | Yes | 0.275 s | 0.040 s |
| Yes | No | 0.200 s | 0.040 s |
| No | Yes | 0.120 s | 0.040 s |
| No | No | 0.030 s | 0.040 s |

These are median wall times from a [separate experiment](article-evidence/send-control.sh) with [eight observations per cell](article-evidence/send-control.csv). The timer reports hundredths of a second, so averaging the middle two samples can give a half tick. When I removed the supertraits, I kept `dyn Handler + Send + Sync` on the erased field. The `read()` call stayed in every version.

With the future bound gone, the concrete version still took five times as long in this run. Removing the handler’s supertraits as well brought the two within a timer tick. Both requirements matter in this contrived example. I wouldn’t divide the supervisor’s 16 minutes between them on the strength of this table.

There’s an important difference from Wakeframe, too. Here `Application` implements `Handler`. The eight wrappers only call `read`. In Wakeframe the wrappers themselves implement `RpcHandler`. The little program lets me change one requirement at a time. It can’t tell me which path the compiler took through Wakeframe.

## Would you still trust the test?

The next handler I tried was in a test that could pass for the wrong reason.

Suppose you ask a service whether an object is available. It says yes. Did it check the publication record, or did it quietly go and read the object to find out?

In supervisor core, `CountedOwner` counts observations and forwards them to the real handler. If anyone tries to read the object instead, it increments another counter and panics.

```diff
 struct CountedOwner {
-    handler: crate::SupervisorEvidenceHandler,
+    handler: Box<dyn RpcHandler>,
     observations: AtomicUsize,
     objects: AtomicUsize,
 }
```

Both fixtures still build the real handler with the catalog and the controller’s certificate pin. The wrapper can still catch a stray object read. One gateway test takes the same idea a step further. It lets the real handler authorize a request and produce the response *before* tampering with the audit information.

For this follow-up (`1c52780f6`), I recorded [one more pair per library test](article-evidence/wakeframe.json).

| Library test | Before | After | Executable change |
| --- | ---: | ---: | ---: |
| Supervisor core | 477.91 s | 417.39 s | +568 bytes |
| Gateway | 316.00 s | 278.59 s | +5,904 bytes |

Both files grew. Both compilations finished sooner. Again, the runs in each pair overlapped. The test lists matched, but the core run skipped the ignored end-to-end case above. The gateway had failures on both versions in different tests, and the broader verification run failed. The gateway candidate passed on a full replay. I’d still want to see the ignored case run before signing off on that test.

## The best result in the little job queue was `[]`

Back to the lab. Axum accepts jobs over HTTP. A Tokio worker produces a receipt. There’s a gRPC health endpoint and a command-line client that reads a job from stdin and writes it back as JSON.

Here’s the comparison I’d run first.

```bash
./benchmarks/compare.sh 00-baseline 01-measure
```

In the [original run](measurements/steps.md), the empty-target build went from 10.766 seconds to 10.282. Almost half a second faster. What did I change?

I added the benchmark scripts and a few lines to the README.

The Rust source is identical. I can’t establish a noise threshold from one pair. I can see how easy it would be to tell a good story about the wrong diff.

In the repeated baseline runs, asking Cargo to build again with no changes took a median of 47 milliseconds. That’s a wonderful result if you spend your day typing `cargo test --no-run` without touching the source. I generally make an edit in between.

So [the driver](benchmarks/measure.py) changes how the store walks a map. It then restores the source, rebuilds and adds a defaulted `priority: u8` field to `Job`. That last edit changes the JSON output, so the driver stops at compilation.

I have a fairly strong opinion about what should happen to the command-line client after the map edit. It never opens the store. Here’s what Cargo rebuilt when I asked for just the client.

```json
["lab_storage", "lab-client"]
```

`Job` already had a tidy home in `model.rs`. Unfortunately, that file belonged to the storage crate. I moved `Job` into a small protocol crate that both the client and storage could depend on directly.

```bash
./benchmarks/boundary.sh
```

Same edit, same request to build the client. Here’s the complete list of rebuilt targets.

```json
[]
```

That empty array is one of my favorite results in the lab. The combined size of the test executables actually grew from 31.91 to 34.30 MiB. I’d keep the new crate. I know exactly which edit it saves a consumer from.

When Cargo does rebuild a crate, rustc may still reuse some of its work. The array lists [Cargo artifacts marked `fresh: false`](https://doc.rust-lang.org/cargo/reference/external-tools.html#compiler-messages). To find out why Cargo started the compiler, turn on [fingerprint logging](https://doc.rust-lang.org/cargo/faq.html) **before** repeating the edit and build.

```bash
CARGO_LOG=cargo::compiler::fingerprint=info \
  cargo test --locked --workspace --tests --no-run -vv 2> fingerprints.log
```


## Five ways to start the same server

The [sum test](crates/server/tests/sum.rs) starts a real HTTP server and sends it `[4, 5]`. It checks the status and JSON content type of the POST, the exact receipt body, and the list returned by a subsequent GET. The Unicode test sends `"λβ!"` and expects three Unicode scalar values out of five UTF-8 bytes. Other tests cover batches, overflow and gRPC health.

Five short files directly under `tests/`. A perfectly ordinary way to organize Rust tests. [Cargo sees five crates](https://doc.rust-lang.org/cargo/reference/cargo-targets.html#integration-tests), each with its own link. The four HTTP crates even compiled the same `mod support;`.

I borrowed [Aleksey Kladov’s layout](https://matklad.github.io/2021/02/27/delete-cargo-integration-tests.html). Here’s the entire new `tests/main.rs`.

```rust
mod batch;
mod health;
mod overflow;
mod sum;
mod support;
mod unicode;
```

I set `autotests = false` and [registered that file](crates/server/Cargo.toml) as one `[[test]]` target called `integration`. The tests still open sockets. The sum is still nine.

| Test layout | Five targets | One target |
| --- | ---: | ---: |
| Combined workspace test files, original run | 87.82 MiB | 36.66 MiB |
| Server executable, original run | 15.91 MiB | 15.91 MiB |
| Empty-target build, original run | 11.179 s | 9.899 s |
| Empty-target build, [later repeat](article-evidence/layout/) | 7.628 s | 8.523 s |

I’ll take the 51 MiB. I wouldn’t promise you a faster clean build from those two runs. Separate crates give Cargo jobs it can schedule in parallel. One crate gives the linker less repeated work. I didn’t time those effects separately.

There’s a small trap in that six-line file. Forget `mod unicode;` and the suite can go green without ever running that HTTP round trip. The driver checks the six original case names, including a separate service test. Cases in one harness can also run concurrently in the same process. I’d leave a test that changes the working directory in a process of its own.

Two empty binary test executables cost another 4.75 MiB. I set `test = false` on their `[[bin]]` entries. With [`cargo test --tests`](https://doc.rust-lang.org/cargo/commands/cargo-test.html#target-selection), Cargo still builds the ordinary server for its package’s integration tests. The client drops out entirely. Explicit `--all-targets` brings both binary test targets back. That’s why the client has its own check.

## Would I ship that profile?

The biggest reduction in lab disk use came from this [workspace profile](https://doc.rust-lang.org/cargo/reference/profiles.html).

```toml
[profile.dev]
debug = "line-tables-only"

[profile.dev.package."*"]
debug = 0
```

The test profile inherits from `dev`. I kept enough information for file and line numbers in workspace code and turned off debug information for non-workspace packages. Allocated target space went from 1,032.68 to 514.40 MiB.

I’m happy with that trade on a day when the backtrace points me straight to a line in my code. I’m less happy when I want to inspect a local variable on that line or step into Tokio. At least on my laptop I can rebuild and try again.

Now imagine the supervisor dies in production. It’s the first time I’ve seen this failure in three months. I have a core dump. Can I open it tomorrow and work out what happened?

That’s a terrible time to discover I’d like a different build.

Wakeframe’s optimized services use `debug = 2` and `strip = "none"` in `[profile.release]`. I request frame pointers separately with `-C force-frame-pointers=yes`. On Linux the build compresses the DWARF sections with zstd. The container build takes the address of each service’s Rust `main` and gives it to `addr2line`. If the result doesn’t point into an actual line of Wakeframe source, the build fails. I record the build ID and SHA-256 and archive the workspace source.

That buys me one checked address. I still have to capture a core, retain the matching executable and libraries, and hope the optimizer left me the variable I wanted. [Separate debug files](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Separate-Debug-Files.html) are another way to keep the matching information.

For the local CLI that hashes test executables, I made a different choice.

```toml
[profile.verification-tool]
inherits = "release"
debug = 0
```

In [one fresh build per profile](article-evidence/wakeframe.json), the recorder’s build outputs went from 2.84 to 1.15 GiB. The CLI itself went from 117.40 to 5.38 MiB. The builds took 132.35 and 109.90 seconds.

In [the lab’s Linux configuration](.cargo/config.toml), `03-linker` switched to mold and enabled [zstd compression](https://github.com/rui314/mold/blob/main/docs/mold.md) at the same time. Its target came down to 470.83 MiB. That one build took longer. To see what compression alone did to a file, I [linked the same server objects twice](article-evidence/compression.sh) with mold.

| Lab server, bytes | Compression off | zstd |
| --- | ---: | ---: |
| Whole file | 22,530,456 | 16,840,416 |
| `.debug_info` | 1,352,540 | 429,363 |
| `.debug_line` | 1,349,187 | 378,309 |
| `.text` | 4,287,139 | 4,287,139 |
| `.strtab` | 7,934,778 | 7,934,778 |

The [hashes](article-evidence/compression.csv) agree for both `.text` and `.strtab`. You can compress debug information all day and leave that string table intact.

## The same receipt, twice

Here’s a less obvious way to get two versions of some generic code into one program. Save a list of receipts to a file. Then serve it over HTTP.

The snapshot code used `serde_json::to_vec`. [Axum’s `Json` response](https://docs.rs/axum/latest/src/axum/json.rs.html) used `serde_json::to_writer` with a writer over `BytesMut`. The writer is a type parameter. The two routes can produce identical bytes and still give the compiler different serializers to instantiate.

First I made [`Store::save`](crates/storage/src/lib.rs) convert its generic path argument to `&Path` immediately. That put the work behind a concrete helper. The old code already called `path.as_ref()` at the write, and the serializer never depended on the path type. I also added a snapshot test in the same commit. I wouldn’t claim a win for that one.

Then I gave storage and HTTP the same [`Receipt::encode_list`](crates/protocol/src/lib.rs). That left me responsible for response headers and error handling. The client and a service helper also share `Job::decode`. The [HTTP request](crates/console/src/lib.rs) still goes through Axum’s `Json<Job>` extractor.

The server file shrank from 16.08 to 16.06 MiB in that last step. I’d be reluctant to keep the hand-written response code for that. I’d be even more reluctant to slip the following change into a performance patch.

Here are two ways to cancel job number one.

```json
{"kind":"cancel","id":1}
```

```json
{"cancel":{"id":1}}
```

What if `id` arrives before `kind`? In the first representation, the decoder can see a field before it knows the variant. Here’s the interesting bit. Even with `kind` **first**, the [internally tagged derive](https://docs.rs/serde_derive/latest/src/serde_derive/de/enum_internally.rs.html) I used collects the other fields as intermediate content and deserializes the selected variant from that. With [external tagging](https://serde.rs/enum-representations.html), the outer key announces the variant up front.

In a [separate recursive example](crates/protocol/examples/tagging.rs), switching representations took `.text` from 491,651 to 432,739 bytes and `.strtab` from 340,100 to 263,650. The example includes the encoder and the decoder. Both programs [round-tripped their own data](measurements/tagging.txt). Neither check asked the new program to read a command saved yesterday by the old one.

I left the lab’s HTTP format alone. In an earlier Wakeframe migration, I could coordinate the readers and writers of an internal protocol. I still had to chase the old keys all the way into SQLite queries. Commit `649c4f55b` reports the supervisor test falling from 1,278.0 to 697.3 MiB. It also changed codecs and upgraded `serde_json`. More work on spawned tasks, transport and JSON followed before the 673.6 MiB file at the start of this story.

## What I’d keep

Here’s where the job queue ended up. These are medians of three observations per endpoint, in A/B, B/A, A/B order. [All six samples](measurements/paired/) came from a shared 32-logical-CPU x86-64 Linux machine with tmpfs scratch space, Rust 1.100.1 and LLVM 23.1.5. The final checkout used mold 2.40.4. I fetched dependencies first and left the OS page cache alone.

| Lab test build | `00-baseline` | `15-erased-handlers` | Change |
| --- | ---: | ---: | ---: |
| Empty target | 11.209 s | 9.904 s | −11.6% |
| No edit | 0.047 s | 0.047 s | Same median |
| Private storage edit | 0.844 s | 0.543 s | −35.7% |
| Shared model edit | 1.388 s | 0.958 s | −31.0% |
| Test executables | 11 | 7 | −4 |
| Combined test files | 315.57 MiB | 37.32 MiB | −88.2% |
| Server executable | 58.16 MiB | 16.06 MiB | −72.4% |
| Server `.text` | 4.67 MiB | 4.09 MiB | −12.5% |
| Allocated target directory | 1,032.68 MiB | 362.36 MiB | −64.9% |

The command is the same at both ends. The final build leaves out the client, adds a snapshot test and changes the crate and harness layout. Only the last step changes the lab’s four forwarding adapters from `Arc<Application>` to `Arc<dyn Handler>`. In the [single observations for tags 14 and 15](measurements/steps.md), the empty-target time went down and **both edit times went up**. I can’t pick out a benefit from the adapter change in the little server.

I’d keep the shared test target. I’d keep the protocol crate. I’d choose the debug settings with whoever has to debug the application. I’d be quite happy to let the little server take a generic shutdown future again.

## Try it on your last edit

From the latest checkout, follow the [setup instructions](README.md#requirements). The [guide](GUIDE.md) covers each tag. Run the current scripts even when comparing older tags.

```bash
# Read the original results without building.
python3 benchmarks/compare.py measurements/paired

# Use trusted tags and allow at least 5 GiB of scratch space.
./benchmarks/compare.sh 03-linker 04-matklad-pattern
./benchmarks/compare.sh --repeat 3 00-baseline 15-erased-handlers
```

The driver builds archived commits in temporary directories with this command.

```bash
cargo test --locked --workspace --tests --no-run \
  --timings --message-format=json-render-diagnostics
```

Wall time includes Cargo startup and writing the report. The driver runs `du -s -B1` after the unchanged build. The executable lengths are already represented in the directory usage. Tests run before the experimental edits. Open `cold.html` and `private.html` in the sample directory to see how much of the build the edit woke up.

If one compiler invocation stands out, here’s how to profile the lab’s integration target with an installed nightly. [`cargo rustc`](https://doc.rust-lang.org/cargo/commands/cargo-rustc.html) sends the extra flags to that final invocation. Check the target and features against the workspace run. Omit the `-Zself-profile-events` option on the first pass if space is tight. Query keys can turn a trace into gigabytes.

```bash
trace=$(mktemp -d)
rustc +nightly -Vv
CARGO_TARGET_DIR="$trace/target" cargo +nightly rustc --locked \
  -p lab-server --test integration --profile test -- \
  -Zself-profile="$trace" -Zself-profile-events=default,query-keys -Ztime-passes
# With a compatible measureme installation
summarize summarize "$trace"/*.mm_profdata
```

Read the top self-times on your compiler. Even the query names can change. Neither of the lab’s [nightly summaries](article-evidence/query-summary.csv) had an `evaluate_obligation` row. Take the profiler off and time both versions on the same toolchain.

The number I’d put next to the 16 minutes is **47 milliseconds**. Cargo was very good at doing nothing right from the start. Make one edit to the store and the two medians were 301 milliseconds apart.

Pick the edit you made three times yesterday. Make it once more with Cargo’s timeline open. If it wakes up a client that has no business knowing about your map, you’ve got a dependency to investigate. If the whole build is waiting for one crate, find out what rustc is doing in there.

And if the profile points to a method that just forwards a request, give that line a second look.
