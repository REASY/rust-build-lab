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

if [[ ${1:-} == --profile ]]; then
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
