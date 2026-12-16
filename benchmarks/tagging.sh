#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for mode in internal external; do
  flags=()
  if [[ $mode == external ]]; then flags+=(--features external-demo); fi
  binary=$(cargo build --locked -p lab-protocol --example tagging --message-format=json "${flags[@]}" |
    jq -r 'select(.reason=="compiler-artifact" and .target.name=="tagging") | .executable')
  printf '%s: ' "$mode"
  "$binary"
  stat -c '%s bytes' "$binary"
  readelf -SW "$binary" | python3 -c '
import sys
missing = {".text", ".strtab"}
for line in sys.stdin:
    if "]" not in line:
        continue
    cols = line.split("]", 1)[1].split()
    if len(cols) >= 5 and cols[0] in {".text", ".strtab"}:
        missing.discard(cols[0])
        print(f"{cols[0]:<10s} {int(cols[4], 16):>10d} bytes")
if missing:
    sys.exit(f"missing ELF sections: {sorted(missing)}")
'
done
