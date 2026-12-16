# What happened on one machine

We ran the same workspace test build on an x86-64 Linux host with 32 logical CPUs, Rust 1.100.1, LLVM 23.1.5 and mold 2.40.4. The scratch filesystem was tmpfs. A busy shared host and a RAM-backed target limit generalization. These are development test builds, not release binaries or application throughput measurements.

## Paired comparison

Three runs of each endpoint in A/B, B/A, A/B order. The values below are medians. [Individual samples in execution order](paired/) include the exact source commits. Other jobs ran on this host, including some overlapping checks. Repeat locally before drawing a conclusion from small time differences.

| Metric | 00-baseline | 15-erased-handlers | Change |
| --- | ---: | ---: | ---: |
| Empty-target test build | 11.209 s | 9.904 s | −11.6% |
| Unchanged test build | 0.047 s | 0.047 s | unchanged |
| Private storage edit | 0.844 s | 0.543 s | −35.7% |
| Shared model edit | 1.388 s | 0.958 s | −31.0% |
| Test executables | 11 | 7 | −4 |
| Combined test files | 315.57 MiB | 37.32 MiB | −88.2% |
| Server executable | 58.16 MiB | 16.06 MiB | −72.4% |
| Allocated target directory | 1,032.68 MiB | 362.36 MiB | −64.9% |

All six paired samples reported zero rebuilt units on the warm pass. All six original acceptance cases survived. Step 07 added a snapshot test. The final workspace therefore runs seven tests. A test executable can contain zero, one or many cases.

## Which steps helped?

[Per-tag table](steps.md) · [One JSON observation per step](steps/) · [Tagged enum outputs](tagging.txt)

The table is a walkthrough, not a statistical ranking. Steps 00 and 01 build the same Rust source. Their spread gives a sense of measurement noise.

- **02:** Omitting most development debug data produced the largest disk reduction. Consider what you need from a debugger before copying this policy.
- **03:** The combined linker and compression change saved space. Its single cold sample took longer here. This does not isolate linker speed.
- **04:** Consolidation removed four test binaries and cut combined test size from 87.82 to 36.66 MiB, while the server stayed at 15.91 MiB.
- **05:** Removing two empty binary harnesses saved another 4.75 MiB. This selection also stops compiling the standalone CLI. We exercise it separately.
- **06:** Extracting the model increased total test size slightly. The independent importer experiment justified the boundary. Before the split a storage edit rebuilt both lab_storage and lab-client. Afterward the same edit rebuilt zero targets for the importer.
- **07–09:** No reliable wall-time win at this scale. Changing a tiny function is a poor proxy for a large generic implementation. The snapshot test also changed the workload at 07.
- **10:** The independent enum example measured 2,036,736 bytes internally tagged and 1,859,168 externally tagged. Both round-tripped their own payloads. Their JSON shapes differ. The service never switches representations.
- **11–13:** The boxed-task crate added a test harness. Shared transport and HTTP encoders did little for this small number of call sites. Dynamic dispatch and allocation may cost runtime performance. Do not adopt these changes from the timing table alone.
- **14–15:** The service is too small to establish an auto-trait speedup. See the separate experiment below.

## A compiler-only experiment

[Six alternating pairs](obligations.csv) · [Stable toolchain](rustc.txt) · [Nightly toolchain](nightly.txt) · [Concrete phases](concrete-passes.log) · [Erased phases](erased-passes.log)

On the deliberately deep type graph, stable metadata-only compilation dropped from a median **0.34 s to 0.06 s**. It did not link an executable. GNU time has hundredth-second precision here. A separate diagnostic run on nightly reported 0.422 s and 0.033 s in type checking. Those instrumented values are not included in the stable medians. The workload was constructed to expose a mechanism, not predict a percentage improvement for a production application.

## Reading the data

- Each sample archives the selected commit, fetches locked sources before timing, and starts with an empty target. Dependencies are cached locally. No operating system page cache was flushed.
- Each timed build wraps `cargo test --locked --workspace --tests --no-run --timings --message-format=json-render-diagnostics` with GNU time. Wall time includes starting Cargo and writing the timing report. Peak RSS is the maximum reported for a process, not the sum of concurrent processes.
- The driver measures allocated disk space right after the unchanged build using `du -B1`. Server and test executable figures are logical file sizes. Do not add these to target usage. The rlib field is a sum of matching path sizes. The current `measure.py` reads ELF sections with `readelf -SW`, including `.strtab` and `.symtab`. The tagging example reports `.text` and `.strtab`. Archived JSON files from `16-results` used GNU `size -A`, which omitted `.strtab`.
- Tests run before any experimental edits. “Tests s” includes Cargo startup. “Private” replaces a map traversal in `Store::list`. The driver restores the original and rebuilds, then adds a defaulted public field to `Job`. The latter is a compilation probe only. It would change JSON output, so we discard the experimental tree.
- `rebuilt` lists Cargo artifact names. A library and its test harness can share a name. Inspect the HTML timeline from your own run for scheduling details. Large HTML reports and raw compiler traces are kept locally under ignored `results/`.
