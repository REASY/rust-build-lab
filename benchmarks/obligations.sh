#!/usr/bin/env bash
# No Cargo dependencies, linking, LLVM code generation, or incremental cache.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
out=$(mktemp -d "$PWD/results/traits.XXXXXX")
echo "Artifacts: $out" >&2
rustc -Vv > "$out/rustc.txt"
args=(--edition 2024 --crate-type lib --emit metadata experiments/obligations.rs)
echo 'sample,mode,wall_s,user_s,system_s,max_rss_kib' > "$out/times.csv"
for i in 1 2 3 4 5 6; do
  modes=(concrete erased)
  if (( i % 2 == 0 )); then modes=(erased concrete); fi
  for mode in "${modes[@]}"; do
    /usr/bin/time -a -o "$out/times.csv" -f "$i,$mode,%e,%U,%S,%M" \
      rustc "${args[@]}" --cfg "$mode" -o "$out/$mode.rmeta"
  done
done
cat "$out/times.csv"
python3 - "$out/times.csv" <<'PY'
import csv, statistics, sys
with open(sys.argv[1]) as fh:
    rows = list(csv.DictReader(fh))
print("\nMedians (6 alternating pairs):")
for mode in ("concrete", "erased"):
    subset = [r for r in rows if r["mode"] == mode]
    wall = statistics.median(float(r["wall_s"]) for r in subset)
    user = statistics.median(float(r["user_s"]) for r in subset)
    rss = statistics.median(int(r["max_rss_kib"]) for r in subset)
    print(f"  {mode:8s}: wall {wall:.2f} s, user {user:.2f} s, max_rss {rss:.0f} KiB")
PY

if [[ ${1:-} == --profile ]]; then
  if ! rustc +nightly -V >/dev/null 2>&1; then
    echo "error: nightly toolchain is required for --profile (run: rustup toolchain install nightly --profile minimal)" >&2
    exit 1
  fi
  rustc +nightly -Vv > "$out/nightly.txt"
  for mode in concrete erased; do
    mkdir "$out/$mode"
    rustc +nightly "${args[@]}" --cfg "$mode" -o "$out/$mode/nightly.rmeta" \
      -Zself-profile="$out/$mode" -Zself-profile-events=default,query-keys \
      -Ztime-passes 2> "$out/$mode/passes.log"
    if command -v summarize >/dev/null; then
      summarize summarize "$out/$mode/"*.mm_profdata > "$out/$mode/queries.txt"
    fi
  done
fi
