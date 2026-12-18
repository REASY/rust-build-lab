# Measurement notes for “Where did those 16 minutes go?”

The [article](../ARTICLE.md) draws on [historical Wakeframe measurements](#what-survives-from-wakeframe), the lab’s [original dataset](../measurements/README.md) and [three additional checks](#additional-checks). They come from separate runs. Use the [lab setup](../README.md#requirements) and run commands from the repository root.

## How big were the two workspaces?

I counted tracked Rust files under `crates/` in Git archives of the supervisor timing baseline and the final lab tag. Package counts come from Cargo’s `workspace_members`. Lines of code use Tokei 13.0.0’s Rust **Code** column, which excludes blank lines and comment-only lines.

| Scope | Revision | Packages | Rust files | Rust lines of code |
| --- | --- | ---: | ---: | ---: |
| Wakeframe workspace | `89b998ca8` | 65 | 3,987 | 1,730,047 |
| ↳ Supervisor service package | `89b998ca8` | 1 | 235 | 110,289 |
| Rust Build Lab workspace | `15-erased-handlers` | 8 | 17 | 449 |

The counts include tests, examples and build scripts in the packages. They exclude downloaded dependencies, build outputs and the lab’s standalone `experiments/obligations.rs`. Including that experiment brings the lab repository to 18 Rust files and 514 lines of code. These numbers describe the source trees. Which code a particular rustc invocation sees also depends on target selection, features, conditional compilation and macro expansion.

To repeat the count with Tokei 13.0.0, run this from each repository root with the corresponding revision.

```bash
(
  set -euo pipefail
  rev=89b998ca8  # Use 15-erased-handlers in Rust Build Lab.
  work=$(mktemp -d)
  trap 'rm -r -- "$work"' EXIT
  git archive "$rev" | tar -x -C "$work"
  cd "$work"
  cargo metadata --locked --offline --no-deps --format-version 1 |
    jq '.workspace_members | length'
  tokei --no-ignore -t Rust crates
  if [[ -d crates/wakeframe-supervisor-service ]]; then
    tokei --no-ignore -t Rust crates/wakeframe-supervisor-service
  fi
)
```

### How much of Wakeframe was test code?

At `89b998ca8`, **1,024,025 lines (59.2%)** belonged to tests and their private helpers. Counting only the packages’ top-level `tests/` directories would have missed 70% of those lines. The supervisor service package alone had 69,289 lines of test-only Rust and no such directory.

| Source category | Workspace | Share | Supervisor service package |
| --- | ---: | ---: | ---: |
| Test-only items and modules outside `crates/*/tests/` | 717,457 | 41.5% | 69,289 |
| Integration tests and helpers in `crates/*/tests/` | 306,568 | 17.7% | 0 |
| Additional fixtures, harnesses and verification tools | 30,900 | 1.8% | 145 |
| Examples and build scripts, excluding their tests | 3,781 | 0.2% | 435 |
| Application, library, CLI and shared code | 671,341 | 38.8% | 40,420 |
| **Total** | **1,730,047** | **100%** | **110,289** |

The [package breakdown](wakeframe-source.csv) assigns each line to one category in its home package. The [counting script](wakeframe-source.py) starts at Cargo targets and follows Rust module declarations, including `#[path]`. It uses Tree-sitter to locate test-only items such as `#[test]`, `#[tokio::test]` and `#[cfg(test)]`, including child modules in other files. For mixed files it counts successive source prefixes with Tokei and checks the sum against the intact file. Code shared with ordinary builds stays in the application and library count.

The extra 30,900 lines include code behind fixture and `test-support` features, the five qualification packages listed in Wakeframe’s `docs/crates.md` and `wakeframe-supervisor-tests`, after accounting for their tests. With those lines included, the share rises to **61.0%**. This classification estimates source use across platforms and features. It can’t tell me how much code ships in a given binary or how much time rustc spends on tests.

To reproduce the CSV, run this from the lab root with the Wakeframe checkout next door, Tokei 13.0.0 with JSON support, Cargo and `uv`. The script is specific to this revision. It records several conditional fields and statements inside macros by line number and counts source before macro expansion.

```bash
(
  set -euo pipefail
  evidence="$PWD/article-evidence"
  work=$(mktemp -d)
  trap 'rm -r -- "$work"' EXIT
  git -C ../wakeframe archive 89b998ca8 | tar -x -C "$work"
  cd "$work"
  uv run --script "$evidence/wakeframe-source.py" > counts.csv
  diff -u "$evidence/wakeframe-source.csv" counts.csv
)
```

## What survives from Wakeframe

[Selected historical records](wakeframe.json) include the source report hashes and measurements used here. The extract omits machine-specific paths, full commands and application logs. It is a subset of saved results. It does not independently reproduce them.

| Claim | Evidence and limits |
| --- | --- |
| 149 test executables, supervisor ELF sizes, symbol counts, recorder profiles | `output/build-optimization-20261208/comparison.json` in the Wakeframe worktree. The two supervisor SHA-256 values match the corresponding `baseline` and `warm` outcome manifests. Both used the same recorded test features and profile. The totals cover selected executables. The separate 55 GiB estimate covers the entire `target/` directory. |
| Source changes for the size comparison | The recorded baseline identifies `2d63f5477`. The later measurement includes working-tree changes. `output/build-analysis-81a3495d3/summary.json` associates the measured candidate with `81a3495d3`. The transport subtree there matches `950b7b4e8` in current history. The two full trees differ. The earlier 1,278.0 → 697.3 MiB figure comes from the message of `649c4f55b`. |
| Workspace timing | Cargo’s test-profile HTML beginning `20261216T040141509Z`. The extract includes the five latest finishes and the gateway library test. `start` and `duration` are seconds. The report contains 464 timed units and 339 fresh ones. Its clock stops at compilation. |
| Supervisor service comparison and trait breakdown | The patch is `89b998ca8..e6a003eb5`. The diagnostic and uninstrumented timings, test inventory and workspace failures come from my original write-up. The compiler trace, method grouping, per-run timing files and test logs for this pair are unavailable here. The displayed trait buckets total 1,572.0 s. I couldn’t reconcile that with the 1,572.5 s aggregate in my original notes. |
| Supervisor core and gateway follow-up | `target/handler-ab.ebUi7U` contains direct compiler replays based on `e6a003eb5`. Within each pair, the recorded rustc commands match after normalizing the per-run paths. The driver reuses dependency artifacts and creates independent directories. The two invocations overlap in each pair. The gateway baseline already includes the core source diff. The final combined diff matches `1c52780f6`. |
| Follow-up verification | The list hashes match within each pair and the retained executable hashes were checked. Core passed 1,065 with 17 ignored, including the composed owner case. Gateway’s first candidate run and a baseline full run failed in different tests. The candidate’s failing case passed alone on both. A candidate full replay passed. The broader follow-up verification command returned 1. |

To inspect the changes in a local Wakeframe checkout, use the following history. Some revisions were local at review time.

```bash
git show 649c4f55b --stat
git diff 40ffb9d4b 950b7b4e8 -- crates/wakeframe-service-transport
git diff 89b998ca8 e6a003eb5 -- crates/wakeframe-supervisor-service
git show 1c52780f6
```

## What the archived lab trace shows

The [query summary](query-summary.csv) contains all rows from `ProfilingData::perform_analysis().query_data` in [analyzeme](https://github.com/rust-lang/measureme/blob/master/analyzeme/src/analysis.rs) 12.0.3. Each row gives the label, summed self-time and inclusive time in nanoseconds, and invocation count. The [intervals](query-intervals.csv) are the timestamp intervals from `iter_full()` for the two labels `type_check_crate` and `typeck_root`, relative to the start of each mode’s phase.

The local `results/traits.NFLGur` nightly version and pass logs match the checked-in [compiler record](../measurements/nightly.txt), [concrete log](../measurements/concrete-passes.log) and [erased log](../measurements/erased-passes.log). SHA-256 of the two source traces is `2d5141ade5f1513d4dd05a0bb5f430d9960e8ccf4e0ddb1aecd970b84c2e2fc4` for concrete and `8538ec0327be82fdaacfb8ab29b0054d088a3cd0aa761992ea350c96dc931a14` for erased. These are lab traces. They provide no direct measurement of Wakeframe.

To see overlap, sort the concrete `typeck_root` intervals by start and merge overlapping ranges. Their union is 367,885,147 ns. The sum before merging is 719,224,991 ns. Subtracting nested events on each thread yields 706,736,640 ns of summed self-time. These are different operations. To generate new traces run `./benchmarks/obligations.sh --profile` with a nightly installed. Record the version because the nightly alias moves.

## Additional checks

I ran these checks at `6a5fc0c`. That commit was amended to `8a1076f`, which differs only in `ARTICLE.md`. Use `8a1076f` for the same lab code and benchmark scripts.

The host ran x86-64 Linux on a Ryzen 9 9950X with 32 logical CPUs available. I used Rust 1.100.1 (`20ddd0171`), Cargo 1.100.1 (`3acc79c0c`), LLVM 23.1.5, mold 2.40.4 and tmpfs scratch space. The host was shared. I didn’t flush the OS cache, pin CPU frequencies or reserve cores.

### Does the future bound explain the whole gap?

[The script](send-control.sh) compiles temporary variants of [the lab experiment](../experiments/obligations.rs) serially. It varies the field, the `Handler` supertraits and the future’s explicit `Send` requirement. When the trait loses its supertraits the object still spells out `+ Send + Sync`. Thus the erased mode still requires those guarantees at the conversion. The concrete mode with both switches off has no equivalent requirement. This is a diagnostic change to the type contract.

An exploratory run removing just the future bound left a difference. The [reported 64 runs](send-control.csv) are a separate balanced experiment. Each condition occupies each position once in eight blocks. GNU time reports hundredths of a second. Here is how to reproduce the medians from the saved CSV.

```bash
python3 - <<'PY'
import collections, csv, statistics
groups = collections.defaultdict(list)
with open("article-evidence/send-control.csv") as f:
    for r in csv.DictReader(f):
        key = r["handler_supertraits"], r["future_send"], r["field"]
        groups[key].append(float(r["wall_s"]))
for key, values in sorted(groups.items()):
    print(key, len(values), statistics.median(values), min(values), max(values))
PY
./article-evidence/send-control.sh
```

### What changed in the ELF?

[The linker wrapper](compression.sh) sends the same object inputs through `cc` and mold twice, replacing `--compress-debug-sections=zstd` with `none` on the first link. It checks the linker comment and reads raw section bytes by file offset and size. The two links share the output path and run sequentially. The [recorded hashes](compression.csv) compare sections within the pair. Different paths and toolchains can change absolute file sizes. No link timings are inferred.

```bash
./article-evidence/compression.sh
```

### Does consolidating tests save time?

The [later 03 sample](layout/03-linker/result.json) and [04 sample](layout/04-matklad-pattern/result.json) used the current driver, one run each in that order with locked dependencies already cached. Both passed all six cases. The [original step results](../measurements/steps.md) used an earlier driver. Treat these as two demonstrations of variability, with no combined speed estimate.

```bash
python3 benchmarks/compare.py article-evidence/layout
./benchmarks/compare.sh 03-linker 04-matklad-pattern
```
