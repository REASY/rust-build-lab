# Read the diff, predict the result, then measure

All commands run from the repository root on the latest revision. Pick any consecutive tags, run `git diff <before> <after>`, and use `./benchmarks/compare.sh <before> <after>`. A faster single sample is a reason to repeat an experiment, not a conclusion.

## 00 and 01 — establish a baseline

The baseline is a real service. Axum receives a job, an async adapter submits it to a bounded Tokio queue, a worker evaluates the task and records a receipt, and a oneshot returns the result. A second listener serves tonic health. Count the integration test roots under `crates/server/tests`.

```sh
./benchmarks/measure.sh 00-baseline
python3 benchmarks/compare.py
# Substitute the sample directory printed by the command.
jq '{cold, warm, private, shared, sections, symbols}' results/sample-*/result.json
```

Start with the right edge of `cold.html`. Which crate finished last? Does the warm report show any rebuilt units? Cargo reports a unit for each compilation, so the same target name can occur more than once. For an unexpected rebuild, use `CARGO_LOG=cargo::core::compiler::fingerprint=info cargo test --workspace --tests --no-run -vv` while reproducing it. Keep the feature set, target, flags and working directory fixed.

## 02 — pay for the debug information you use

Compare `01-measure` with `02-profiles`. The root manifest keeps line tables locally and omits third-party debug information. Test inherits dev. Check `.debug_info`, `.debug_line` and `.text` separately. Less debug information can make inspecting variables harder. Production profiles are unchanged. Before adopting this policy, test whether a stack trace still resolves to a useful source line.

## 03 — measure the linker and DWARF

`03-linker` combines mold with zstd DWARF compression on Linux. That is a combined intervention. To separate the effects, compare the same source with each flag changed independently in scratch copies. A different rustflag can invalidate all dependency artifacts.

```sh
cargo build --locked -p lab-server --timings
readelf -SW target/debug/lab-server | grep -E '\.(text|strtab|symtab|debug_info|debug_line) '
nm -C --defined-only target/debug/lab-server | grep -c tonic
du -h -d 1 target/debug
```

These commands assume the default target location. Symbol-name matches can include downstream types. DWARF compression does not compress the ordinary symbol string table. Disk size does not measure resident memory.

## 04 and 05 — the Matklad pattern

Credit to Aleksey Kladov ([@matklad](https://github.com/matklad)). [Delete Cargo Integration Tests](https://matklad.github.io/2021/02/27/delete-cargo-integration-tests.html) explains the single modularized integration test target. [Unit and Integration Tests](https://matklad.github.io/2022/07/04/unit-and-integration-tests.html) distinguishes how much code a test covers from how much it depends on external state.

At `04-matklad-pattern`, five top-level suites become modules under one explicit test target. This keeps real HTTP and gRPC coverage while avoiding four links. With `autotests = false`, remember to import every new suite. A shared executable also shares process globals. Preserve separate processes when tests require isolation.

At `05-harnesses`, both binaries set `test = false`. We still exercise the service through integration tests. Explicitly selecting every target can rebuild otherwise disabled harnesses. That is why the benchmark consistently uses `--tests`. The client needs its own smoke check, supplied by the next experiment.

## 06 — modules versus crates

A module organizes code inside a compilation unit. A crate introduces a separate dependency edge. Initially the CLI imports `Job` from storage. After extracting `lab-protocol`, the CLI no longer depends on the storage implementation.

```text
Before: client → storage (contains model)
After:  client → protocol ← storage ← service
```

Run `./benchmarks/boundary.sh`. It builds the importer at both tags, applies the same private implementation change in temporary copies, shows Cargo's rebuilt targets and runs the client. The meaningful result is whether a storage edit reaches the importer. A new crate may still increase total cold cost. Check `cargo tree --workspace -i lab-storage` and `cargo tree --workspace -e features -i lab-protocol` on the final checkout.

## 07 — shrink the generic part

`Store::save(impl AsRef<Path>)` converts to `&Path` then calls a concrete helper. Each caller keeps a convenient API, and the serializer no longer depends on its path type. The example is small, and this commit also adds a snapshot test. Do not infer an isolated speedup from its timing. Inspect `git diff 06-protocol-crate 07-thin-wrapper`.

## 08 through 10 — serialization

Step 08 routes string inputs through byte slices. Step 09 moves concrete codec calls into the crate that owns the model. A helper generic over every possible input type would still expose the specialization to callers. Check both the consumer and the protocol library. A larger shared archive can accompany smaller final binaries.

Step 10 is deliberately separate from the service. Run `./benchmarks/tagging.sh` to encode and decode a recursive command with internal and external tagging. Inspect both payloads and the ELF sizes. External tagging exposes the variant before the payload. Changing representations can break stored data and API clients. The public HTTP schema remains stable throughout this lab.

## 11 through 13 — contain concrete types

- `11-boxed-tasks` boxes futures before Tokio sees them. Tasks with different result types still specialize separately. Boxing adds an allocation and dynamic dispatch. In this small workspace the extra crate and test harness cost space.
- `12-transport` retains generic public shutdown arguments while passing a boxed future to concrete HTTP and gRPC serving functions. With few callers per executable, savings may be negligible. Try adding distinct shutdown closures to the same binary before generalizing.
- `13-http-codecs` reuses the vector encoders for output and leaves Axum’s request extractor in place. Tests compare output bytes and the JSON content type. Measure throughput separately if the response path is hot.

## 14 and 15 — auto-trait proofs

`14-profile` introduces [a standalone Rust experiment](experiments/obligations.rs). `15-erased-handlers` changes the service adapter macro from `Arc<Application>` to `Arc<dyn Handler>`. The trait requires `Send + Sync`. Constructing the trait object still requires a valid implementation. The forwarding methods can use those bounds without traversing every concrete field.

```sh
./benchmarks/obligations.sh
# Optional diagnostic run, with an installed nightly:
./benchmarks/obligations.sh --profile
```

Before measuring, check what still runs through the real application.

```sh
git diff 14-profile 15-erased-handlers -- crates/service/src/lib.rs
cargo test --locked -p lab-service --lib tests::adapters_share_state -- --exact
```

Follow the receipt in [the service test](crates/service/src/lib.rs). The fixture calls `Application::start` and subscribes to events on the concrete application. It submits a job through `PublicApi`, checks the event, then verifies that the other three adapters can see the same receipt. The forwarding adapters only need `Handler`. The fixture still needs `Application::subscribe`.

Try the same distinction in a test that counts calls or injects faults. Keep the counters and fault conditions on the wrapper, then change just the field it forwards to. Use `Box<dyn Handler>` for an owned handler or `Arc<dyn Handler>` when the fixture shares it. Check that the test still catches a call down the wrong path.

The standalone case expands an eleven-level binary tree of distinct types using phantom markers. Eight adapters must prove a future that borrows the adapter across an await is Send. The two modes differ only in the type behind the Arc. This intentionally amplifies a compiler workload. No application requests execute. The metadata-only invocation avoids final machine code generation and linking. Six alternating pairs use the pinned compiler. Optional nightly profiles are separate from those measurements.

For a query breakdown install [measureme’s summarize](https://github.com/rust-lang/measureme/tree/main/summarize). If present, the script writes query reports alongside the raw traces. Compare `evaluate_obligation` self-time and the type-checking phase. Record nightly and analyzer versions. A compiler update can change the result entirely.

To investigate a real integration target, use a separate directory and keep diagnostic flags local:

```sh
trace=$(mktemp -d)
CARGO_TARGET_DIR="$trace/target" cargo +nightly rustc --locked -p lab-server \
  --test integration --profile test -- -Zself-profile="$trace" \
  -Zself-profile-events=default,query-keys -Ztime-passes
summarize summarize "$trace"/*.mm_profdata
```

Inspect the selected features before comparing with a workspace build. Query keys can be large and can reveal paths. Remove profiling flags for your actual before/after timing. A reduction in compiler work need not change the final machine code.

## 16 — interpret the evidence

Review [individual results and caveats](measurements/README.md). Keep optimizations that help your workflow. Reconsider abstractions whose only justification was a hoped-for compiler win. For a production decision, also benchmark request throughput, allocation counts and tail latency.
