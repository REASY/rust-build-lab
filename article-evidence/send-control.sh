#!/usr/bin/env bash
# Run in a lab checkout with the pinned compiler, GNU time and coreutils.
set -euo pipefail
cd "$(dirname "$0")/.."
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
src=experiments/obligations.rs
rustc -vV >&2
sha256sum "$src" >&2
grep -Fxq 'fn assert_send(_: impl Future<Output = usize> + Send) {}' "$src"
grep -Fxq 'trait Handler: Send + Sync {' "$src"
grep -Fxq 'type Inner = dyn Handler;' "$src"

# Keep the object Send + Sync even when Handler stops requiring it.
# Every variant still checks the same method call in the same async block.
for supertraits in yes no; do
  for future in yes no; do
    file="$temp/$supertraits-$future.rs"
    cp "$src" "$file"
    if [[ $supertraits == no ]]; then
      sed -i -e 's/^trait Handler: Send + Sync {/trait Handler {/' \
        -e 's/^type Inner = dyn Handler;/type Inner = dyn Handler + Send + Sync;/' "$file"
    fi
    if [[ $future == no ]]; then
      sed -i 's/impl Future<Output = usize> + Send/impl Future<Output = usize>/' "$file"
    fi
  done
done

printf 'block,position,field,handler_supertraits,future_send,wall_s,user_s,system_s,max_rss_kib\n'
# Balanced Latin square. Each condition occupies each position once.
order=(0 1 7 2 6 3 5 4)
for block in {1..8}; do
  for pos in {1..8}; do
    case $(((order[pos-1] + block - 1) % 8)) in
      0) field=concrete; supertraits=yes; future=yes ;;
      1) field=erased;   supertraits=yes; future=yes ;;
      2) field=concrete; supertraits=yes; future=no ;;
      3) field=erased;   supertraits=yes; future=no ;;
      4) field=concrete; supertraits=no;  future=yes ;;
      5) field=erased;   supertraits=no;  future=yes ;;
      6) field=concrete; supertraits=no;  future=no ;;
      7) field=erased;   supertraits=no;  future=no ;;
    esac
    /usr/bin/time -o "$temp/time" -f '%e,%U,%S,%M' \
      rustc --crate-name obligations --edition 2024 --crate-type lib \
        --emit metadata "$temp/$supertraits-$future.rs" --cfg "$field" \
        -o "$temp/obligations.rmeta"
    printf '%s,%s,%s,%s,%s,%s\n' "$block" "$pos" "$field" "$supertraits" "$future" "$(cat "$temp/time")"
  done
done
