"""Benchmark trusted lab revisions in isolated source and target directories."""

import argparse
import io
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST = ["cargo", "test", "--locked", "--workspace", "--tests"]


def output(*command: str, cwd: Path = ROOT) -> str:
    return subprocess.check_output(command, cwd=cwd, text=True).strip()


def size(path: Path) -> int:
    return int(output("du", "-s", "-B1", str(path)).split()[0]) if path.exists() else 0


def edit(path: Path, before: str, after: str) -> str:
    original = path.read_text()
    if original.count(before) != 1:
        raise ValueError(f"edit anchor changed in {path}")
    path.write_text(original.replace(before, after))
    return original


def run(ref: str, destination: Path, scratch: Path, sample_index: int) -> None:
    revision = output(
        "git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"
    )
    src = scratch / "source"
    target = scratch / "target"
    archive = subprocess.check_output(["git", "archive", revision], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(src, filter="data")
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), LC_ALL="C")
    env.pop("CARGO_BUILD_BUILD_DIR", None)
    data = {
        "ref": ref,
        "sample_index": sample_index,
        "revision": revision,
        "rustc": output("rustc", "-Vv", cwd=src),
        "cargo": output("cargo", "-V", cwd=src),
        "host": platform.machine(),
        "cpus": len(os.sched_getaffinity(0)),
        "settings": {
            k: env.get(k)
            for k in (
                "RUSTFLAGS",
                "CARGO_INCREMENTAL",
                "CARGO_BUILD_JOBS",
                "RUSTC_WRAPPER",
            )
        },
    }
    subprocess.run(["cargo", "fetch", "--locked"], cwd=src, env=env, check=True)

    def build(label: str) -> list[dict]:
        if shutil.disk_usage(scratch).free < 3 * 2**30:
            raise RuntimeError("need at least 3 GiB available before each build")
        timing = destination / f"{label}.time"
        command = [
            "/usr/bin/time",
            "-f",
            "%U %S %M",
            "-o",
            str(timing),
            *TEST,
            "--no-run",
            "--timings",
            "--message-format=json-render-diagnostics",
        ]
        with (destination / f"{label}.log").open("w") as log:
            start = time.perf_counter()
            result = subprocess.run(
                command,
                check=False,
                cwd=src,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=log,
            )
            elapsed = time.perf_counter() - start
        if result.returncode:
            raise RuntimeError(f"build failed; inspect {log.name}")
        user, system, rss = timing.read_text().split()
        shutil.copyfile(
            target / "cargo-timings/cargo-timing.html", destination / f"{label}.html"
        )
        units = [json.loads(line) for line in result.stdout.splitlines()]
        units = [u for u in units if u["reason"] == "compiler-artifact"]
        dirty = [u["target"]["name"] for u in units if not u["fresh"]]
        data[label] = {
            "seconds": round(elapsed, 3),
            "user_s": float(user),
            "system_s": float(system),
            "max_rss_kib": int(rss),
            "units": len(units),
            "rebuilt": dirty,
        }
        return units

    artifacts = build("cold")
    build("warm")
    binaries = sorted(
        {
            Path(u["executable"])
            for u in artifacts
            if u["executable"] and u["profile"]["test"]
        }
    )
    debug = target / "debug"
    server = debug / "lab-server"
    data.update(
        target_bytes=size(target),
        incremental_bytes=size(debug / "incremental"),
        test_bytes=sum(f.stat().st_size for f in binaries),
        test_count=len(binaries),
        server_bytes=server.stat().st_size,
        rlib_bytes=sum(f.stat().st_size for f in debug.rglob("*.rlib")),
    )
    sections = output("readelf", "-SW", str(server))
    parsed_sections: dict[str, int] = {}
    for line in sections.splitlines():
        if "]" not in line:
            continue
        cols = line.split("]", 1)[1].split()
        if len(cols) >= 5 and cols[0].startswith("."):
            parsed_sections[cols[0]] = int(cols[4], 16)
    data["sections"] = parsed_sections
    data["symbols"] = len(output("nm", "--defined-only", str(server)).splitlines())
    start = time.perf_counter()
    result = subprocess.run(
        TEST,
        check=False,
        cwd=src,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    data["test_command_s"] = round(time.perf_counter() - start, 3)
    (destination / "tests.log").write_text(result.stdout)
    result.check_returncode()
    names = sorted(re.findall(r"^test (\S+) \.\.\. ok$", result.stdout, re.MULTILINE))
    data["tests"] = names
    required = {
        "sum_round_trip",
        "unicode_round_trip",
        "batch_round_trip",
        "overflow_round_trip",
        "grpc_health",
        "adapters_share_state",
    }
    if not required.issubset({name.split("::")[-1] for name in names}):
        raise RuntimeError("missing required test; inspect tests.log")
    private = src / "crates/storage/src/lib.rs"
    old = edit(
        private,
        ".values().cloned().collect()",
        ".iter().map(|(_, r)| r.clone()).collect()",
    )
    build("private")
    private.write_text(old)
    build("reset")
    model = next(src.glob("crates/*/src/model.rs"))
    edit(
        model,
        "pub struct Job {",
        "pub struct Job {\n    #[serde(default)] pub priority: u8,",
    )
    build("shared")
    (destination / "result.json").write_text(json.dumps(data, indent=2) + "\n")
    print(f"{ref}: {destination}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("refs", nargs="*", default=["HEAD"])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    sample_index = 0
    for i in range(args.repeat):
        for ref in args.refs if i % 2 == 0 else reversed(args.refs):
            dest = Path(tempfile.mkdtemp(prefix="sample-", dir=out))
            print(f"Measuring {ref} in {dest}", flush=True)
            with tempfile.TemporaryDirectory(prefix="rust-build-lab-") as tmp:
                run(ref, dest, Path(tmp), sample_index)
            sample_index += 1


if __name__ == "__main__":
    main()
