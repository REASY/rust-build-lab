#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# == 0 )); then
  exec python3 benchmarks/compare.py
fi
mkdir -p results
out=$(mktemp -d "$PWD/results/comparison.XXXXXX")
python3 benchmarks/measure.py --out "$out" "$@" >&2
python3 benchmarks/compare.py "$out" | tee "$out/comparison.md"
