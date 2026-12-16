# Rust Build Lab

A deliberately unoptimized local queue for comparing Rust build costs. Run `cargo test --locked --workspace --tests` or `cargo run --locked -p lab-server`. Submit a job with:

```sh
curl -H 'Content-Type: application/json' --data '{"id":1,"task":{"kind":"sum","values":[4,5]},"labels":[]}' http://127.0.0.1:8080/jobs
curl http://127.0.0.1:8080/jobs
```

The client binary validates and normalizes one JSON job from stdin. The gRPC health service listens on loopback port 8081. This is a teaching fixture, with in-memory state, no authentication or durability, and fail-fast handling of internal worker failures.

## Measure
From the latest checkout run `python3 benchmarks/measure.py 00-baseline HEAD` then `python3 benchmarks/compare.py`. Only benchmark trusted commits. Requires Linux, Python 3.12+, GNU time/coreutils/binutils and rustup. Set TMPDIR to a spacious filesystem.
