#!/usr/bin/env bash
# Observe an actual downstream rebuild using only the importer target.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for tag in 05-harnesses 06-protocol-crate; do
  mkdir "$work/$tag"
  git archive "$tag" | tar -x -C "$work/$tag"
  (
    cd "$work/$tag"
    export CARGO_TARGET_DIR="$work/$tag/target"
    cargo build --quiet --locked -p lab-client
    python3 -c '
from pathlib import Path
p = Path("crates/storage/src/lib.rs")
src = p.read_text()
before = ".values().cloned().collect()"
after = ".iter().map(|(_, r)| r.clone()).collect()"
if src.count(before) != 1:
    raise ValueError(f"expected 1 edit anchor in {p}")
p.write_text(src.replace(before, after, 1))
'
    echo "$tag: rebuilt targets after editing Store::list"
    expected='[]'
    if [[ $tag == 05-harnesses ]]; then expected='["lab-client","lab_storage"]'; fi
    rebuilt=$(cargo build --locked -p lab-client --message-format=json |
      jq -s '[.[] | select(.reason=="compiler-artifact" and .fresh==false) | .target.name]')
    printf '%s\n' "$rebuilt"
    jq -e --argjson expected "$expected" 'sort == $expected' <<< "$rebuilt" >/dev/null
    printf '%s\n' '{"id":1,"task":{"kind":"count","text":"abc"},"labels":[]}' |
      "$CARGO_TARGET_DIR/debug/lab-client" | jq -e '.task.text == "abc"' >/dev/null
  )
done
