# Rust Build Lab

A job queue you can take apart one commit at a time. Start with six small crates, five separately linked integration tests, and a generic server. Follow the numbered tags to see which changes reduce disk use, which shorten an edit cycle, and which barely move the needle.

In three alternating pairs, median cold test compilation went from **11.21 s to 9.90 s**. Test files fell from **315.57 MiB to 37.32 MiB**. Unchanged builds stayed at **47 ms**. Several techniques cost more than they saved on a project this small. [See the data and limitations](measurements/README.md).

**Three routes through the lab**

- **Read the story** — [Where did those 16 minutes go?](ARTICLE.md) follows my investigation from a 55 GiB build directory to a one-line Rust method. [Inspect the measurements and reproduction scripts](article-evidence/README.md).
- **Five minutes:** compare test layouts with `./benchmarks/compare.sh 03-linker 04-matklad-pattern`, then run `./benchmarks/obligations.sh` to isolate compiler work without linking anything.
- **Full walkthrough:** read [the experiments](GUIDE.md), inspect each diff and compare your measurements with [the recorded results](measurements/README.md). Every experiment has a tag and every buildable step from 00 through 15 has a raw measurement.

## Requirements

Use Linux x86-64 with rustup, Git, Bash, a C toolchain, mold with zstd support, GNU time at `/usr/bin/time`, GNU coreutils, binutils, jq, and Python 3.12 or newer. The workspace pins Rust 1.100.1 and includes its Cargo lockfile. The lab benchmarks use only the Python standard library. The optional [Wakeframe source count](article-evidence/README.md#how-much-of-wakeframe-was-test-code) has its own prerequisites. Optional query tracing uses a separate nightly. No database, containers, protobuf compiler, or cloud account is required.

On a Debian-family host with rustup and Python already installed:

```sh
sudo apt-get install build-essential git mold time binutils jq
rustup toolchain install 1.100.1 --profile minimal --component rustfmt,clippy
cargo fetch --locked
cargo test --locked --workspace --all-targets --all-features
```

## Compare any two revisions

Stay on the latest checkout. The scripts read local Git objects with `git archive`, so they work even when the older tag predates the benchmark driver. Only use trusted revisions. Cargo can execute build scripts. Uncommitted edits are excluded.

```sh
git tag --list --sort=refname
git diff 03-linker 04-matklad-pattern -- crates/server
./benchmarks/compare.sh --repeat 3 00-baseline 15-erased-handlers
./benchmarks/measure.sh $(git tag --list '0[0-9]-*' '1[0-5]-*' --sort=refname)
./benchmarks/compare.sh
```

The first comparison runs A/B, B/A, A/B. Its median table uses the first requested revision as the baseline. If a name such as `HEAD` resolves to multiple commits, the report lists them separately. The last command lists every local sample under `results/`. For a single run, use `python3 benchmarks/compare.py results/comparison.XXXXXX` with its actual directory name. To inspect the shipped data without compiling, run `python3 benchmarks/compare.py measurements/steps`.

Choose a scratch filesystem with at least 5 GiB free. For example, `TMPDIR=/path/to/scratch ./benchmarks/measure.sh HEAD`. Each sample gets fresh source and target directories. Cargo’s registry cache is shared. The script retains reports and removes only its own temporary checkout and artifacts. Your normal target directory is untouched. Run the driver without custom target triples, compiler caches or Cargo build-directory overrides for comparable native results.

## Run the application

```sh
cargo run --locked -p lab-server
```

From another shell:

```sh
job='{"id":1,"task":{"kind":"sum","values":[4,5]},"labels":[]}'
printf '%s\n' "$job" | cargo run --quiet --locked -p lab-client
curl -sS -H 'Content-Type: application/json' --data "$job" http://127.0.0.1:8080/jobs
curl -sS http://127.0.0.1:8080/jobs
```

Expect a receipt with result 9. The client is a stdin JSON normalizer. The server also exposes standard gRPC health on loopback port 8081. Stop it with Ctrl-C. This is a teaching fixture with in-memory state, no authentication or durability, and fail-fast handling of internal worker failures. Reusing an ID replaces the stored receipt.

## What the commands prove

The common acceptance cases use real loopback requests for checked addition, Unicode scalar counting, nested jobs, overflow and gRPC health. A separate test checks shared state and event delivery. The benchmark refuses samples missing any of those six cases. The snapshot test joins at step 07. The driver measures the normal test selection, while the broader verification command above also compiles examples and binary targets.

For the standalone compiler experiment, see [why the synthetic graph is separate](GUIDE.md#14-and-15--auto-trait-proofs).
