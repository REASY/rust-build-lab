#!/usr/bin/env bash
# Inspect two links of the same objects. This measures file contents only.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export CARGO_TARGET_DIR="$work/target" LINK_PAIR_DIR="$work"
cat > "$work/pair-link" <<'DRIVER'
#!/usr/bin/env bash
set -euo pipefail
args=("$@")
changed=0
for i in "${!args[@]}"; do
  case ${args[i]} in
    -o) out=${args[i+1]} ;;
    -Wl,--compress-debug-sections=zstd)
      args[i]=-Wl,--compress-debug-sections=none
      ((++changed))
      ;;
  esac
done
if ((changed != 1)); then
  echo "Expected exactly one zstd flag. Check Cargo config and RUSTFLAGS." >&2
  exit 1
fi
cc "${args[@]}"
cp "$out" "$LINK_PAIR_DIR/none"
cc "$@"
cp "$out" "$LINK_PAIR_DIR/zstd"
DRIVER
chmod +x "$work/pair-link"
cargo rustc --locked -p lab-server --bin lab-server -- -C linker="$work/pair-link"
LC_ALL=C python3 - "$work" <<'PY'
import hashlib
import subprocess
import sys
from pathlib import Path

print("compression,section,bytes,sha256")
for mode in ("none", "zstd"):
    binary = Path(sys.argv[1]) / mode
    blob = binary.read_bytes()
    print(f"{mode},file,{len(blob)},{hashlib.sha256(blob).hexdigest()}")
    info = subprocess.check_output(["readelf", "-p", ".comment", binary], text=True)
    if "mold " not in info:
        sys.exit("Could not confirm mold from the ELF comment section.")
    sections = subprocess.check_output(["readelf", "-SW", binary], text=True)
    wanted = {".text", ".strtab", ".symtab", ".debug_info", ".debug_line"}
    for line in sections.splitlines():
        fields = line.partition("]")[2].split()
        if len(fields) < 5 or fields[0] not in wanted:
            continue
        wanted.remove(fields[0])
        offset, size = (int(value, 16) for value in fields[3:5])
        digest = hashlib.sha256(blob[offset : offset + size]).hexdigest()
        print(f"{mode},{fields[0]},{size},{digest}")
    if wanted:
        sys.exit(f"Missing ELF sections: {sorted(wanted)}")
PY
