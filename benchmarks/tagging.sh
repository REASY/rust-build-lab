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
  size -A "$binary" | awk '$1==".text" || $1==".strtab"'
done
