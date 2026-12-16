"""Print a Markdown table from saved samples."""

import json
import sys
from pathlib import Path


def main() -> None:
    root = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / "results"
    )
    rows = [json.loads(p.read_text()) for p in root.rglob("result.json")]
    if not rows:
        sys.exit("no samples found")
    print(
        "| Revision | Cold s | Warm s | Private s | Shared s | Tests s | Test EXEs | Test MiB | Server MiB | Target MiB |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in sorted(rows, key=lambda row: row["ref"]):
        fields = [
            r["ref"],
            *[r[k]["seconds"] for k in ("cold", "warm", "private", "shared")],
            r["test_command_s"],
            r["test_count"],
            *[
                round(r[k] / 2**20, 2)
                for k in ("test_bytes", "server_bytes", "target_bytes")
            ],
        ]
        print("| " + " | ".join(map(str, fields)) + " |")


if __name__ == "__main__":
    main()
