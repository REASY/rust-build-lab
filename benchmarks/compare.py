"""Print a Markdown table (and median summary when repeated) from saved samples."""

import json
import statistics
import sys
from pathlib import Path

COLUMNS = (
    ("cold", "Cold s", 3, False),
    ("warm", "Warm s", 3, False),
    ("private", "Private s", 3, False),
    ("shared", "Shared s", 3, False),
    ("test_command_s", "Tests s", 3, False),
    ("test_count", "Test EXEs", 0, False),
    ("test_bytes", "Test MiB", 2, True),
    ("server_bytes", "Server MiB", 2, True),
    ("target_bytes", "Target MiB", 2, True),
)


def extract_metric(row: dict, key: str, as_mib: bool) -> float:
    raw = row[key]["seconds"] if isinstance(row[key], dict) else row[key]
    return raw / 2**20 if as_mib else float(raw)


def format_value(value: float, decimals: int) -> str:
    if decimals == 0:
        return str(int(round(value)))
    return f"{value:.{decimals}f}"


def format_delta(before: float, after: float, decimals: int) -> str:
    if decimals == 0:
        diff = int(round(after - before))
        if diff == 0:
            return "unchanged"
        return f"+{diff}" if diff > 0 else f"−{abs(diff)}"
    if before == 0:
        return "n/a"
    if round(before, decimals) == round(after, decimals):
        return "unchanged"
    pct = (after - before) / before * 100.0
    sign = "+" if pct > 0 else "−"
    return f"{sign}{abs(pct):.1f}%"


def main() -> None:
    root = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / "results"
    )
    paths = sorted(root.rglob("result.json"))
    rows = [json.loads(p.read_text()) for p in paths]
    if not rows:
        sys.exit("no samples found")

    # Archived samples have numbered directories. New runs record their order
    # explicitly so copying files cannot reverse the comparison.
    rows.sort(key=lambda row: row.get("sample_index", 0))
    revisions: dict[str, set[str]] = {}
    for row in rows:
        revisions.setdefault(row["ref"], set()).add(row["revision"])

    header = "| Revision | " + " | ".join(label for _, label, _, _ in COLUMNS) + " |"
    align = "|---|" + "|".join("---:" for _ in COLUMNS) + "|"
    print(header)
    print(align)

    by_ref: dict[str, list[dict]] = {}
    for row in rows:
        label = row["ref"]
        if len(revisions[label]) > 1:
            label = f"{label} ({row['revision']})"
        by_ref.setdefault(label, []).append(row)

    for ref in by_ref:
        for row in by_ref[ref]:
            cells = [
                format_value(extract_metric(row, key, as_mib), decimals)
                for key, _, decimals, as_mib in COLUMNS
            ]
            print("| " + " | ".join([ref, *cells]) + " |")

    if any(len(group) > 1 for group in by_ref.values()):
        refs = list(by_ref)
        medians = {
            ref: {
                key: statistics.median(
                    extract_metric(row, key, as_mib) for row in by_ref[ref]
                )
                for key, _, _, as_mib in COLUMNS
            }
            for ref in refs
        }
        print()
        print(f"### Medians ({', '.join(f'{r}: n={len(by_ref[r])}' for r in refs)})")
        print()
        if len(refs) == 2:
            a, b = refs
            print(f"| Metric | {a} | {b} | Change |")
            print("| --- | ---: | ---: | ---: |")
            for key, label, decimals, _ in COLUMNS:
                va, vb = medians[a][key], medians[b][key]
                print(
                    f"| {label} | {format_value(va, decimals)} | "
                    f"{format_value(vb, decimals)} | "
                    f"{format_delta(va, vb, decimals)} |"
                )
        else:
            print(header)
            print(align)
            for ref in refs:
                cells = [
                    format_value(medians[ref][key], decimals)
                    for key, _, decimals, _ in COLUMNS
                ]
                print("| " + " | ".join([ref, *cells]) + " |")


if __name__ == "__main__":
    main()
