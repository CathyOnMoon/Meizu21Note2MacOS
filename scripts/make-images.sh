#!/usr/bin/env bash
# Image set of the Meizu 21 Note: the boot image that carries only the UEFI firmware, and the
# payload FAT volume that goes to the rawdump partition once a kernel exists.
#
# scripts/package.sh (the fixed packaging script of UniXNU) always packs the payload into
# boot.img, which the Meizu ABL ignores and the boot partition cannot hold. This script runs
# the same UniXNU steps for this board's two-part layout:
#   1. firmware step: the board preflight (device tree blob), the UEFI build and its FD
#   2. boot image: gzip(BootShim + FD) in an Android boot header v4, no ramdisk, no device tree
#   3. with --kernel: scripts/package.sh for the kernel, payload and manifest, then the boot
#      image is re-packed without the ramdisk and payload.img is published as esp.img
# Every value comes from board.toml; nothing here names a partition of the phone.
# PYTHON (default python3) must be Python 3.11 or newer, like the UniXNU driver itself.
set -euo pipefail

PYTHON="${PYTHON:-python3}"

usage() {
  cat <<'EOF'
Usage: scripts/make-images.sh [OPTIONS] [-- EXTRA_UNIXNU_ARGS...]

Options:
  --uefi <path>        Firmware checkout (uefi-m2468); forwarded to unixnu (default: UNIXNU_UEFI).
  --kernel             Also build the XNU kernel and the payload (scripts/package.sh), then
                       re-pack boot.img without the ramdisk and publish payload.img as esp.img.
  --init-data          Create a new installation Data seed if none exists (with --kernel).
  --skip-extract       Skip scripts/extract-files.py (clean CI; with --kernel).
  --dry-run            Print the resolved paths and commands without building.
  -h, --help           Show this help text and exit.

Outputs (under <UniXNU>/out/m2468/macos-27.3-26C5035r/m2468_macos/images/):
  boot.img             Android boot image v4: gzip(BootShim + UEFI FD) and a 5-byte placeholder
                       ramdisk. Goes to boot_b.
  SILICIUM_UEFI.fd    The firmware volume (Build/m2468Pkg/DEBUG_CLANGPDB/FV).
  esp.img              payload.img: the FAT volume the UniXNU menu reads. Goes to rawdump
                       (--kernel only).
  kernel.macho        The prelinked kernel (--kernel only).
  SHA256SUMS
EOF
}

DEVICE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
UEFI_ARG="${UNIXNU_UEFI:-}"
WITH_KERNEL=0
INIT_DATA=0
SKIP_EXTRACT=0
DRY_RUN=0
EXTRA_ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --uefi) [ $# -ge 2 ] || { echo "error: --uefi requires a path" >&2; exit 2; }; UEFI_ARG="$2"; shift 2 ;;
    --uefi=*) UEFI_ARG="${1#*=}"; shift ;;
    --kernel) WITH_KERNEL=1; shift ;;
    --init-data) INIT_DATA=1; shift ;;
    --skip-extract) SKIP_EXTRACT=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --) shift; EXTRA_ARGS+=("$@"); break ;;
    *) EXTRA_ARGS+=("$1"); shift ;;
  esac
done

UNIXNU=$("$PYTHON" - "$DEVICE/board.toml" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.load(open(sys.argv[1], 'rb'))
unixnu = data.get('package', {}).get('unixnu', '')
device = Path(sys.argv[1]).resolve().parent
print((device / unixnu).resolve() if unixnu else '')
PY
)
[ -n "$UNIXNU" ] && [ -f "$UNIXNU/unixnu" ] || { echo "error: UniXNU checkout not found (board.toml [package] unixnu)" >&2; exit 1; }
[ -n "$UEFI_ARG" ] || { echo "error: pass --uefi <uefi-m2468 checkout> (or set UNIXNU_UEFI)" >&2; exit 2; }

BOARD_OS=$("$PYTHON" - "$DEVICE/board.toml" <<'PY'
import sys, tomllib
print(tomllib.load(open(sys.argv[1], 'rb'))['board']['os_profile'])
PY
)
CFG="m2468_macos"
OUT="$UNIXNU/out/m2468/$BOARD_OS/$CFG"
IMAGES="$OUT/images"
# The defconfig file name of board.toml [kernel] (unixnu defconfig takes the file name, not the stem).
DEFCONFIG=$("$PYTHON" - "$DEVICE/board.toml" <<'PY'
import sys, tomllib
print(tomllib.load(open(sys.argv[1], 'rb'))['kernel']['defconfig'])
PY
)

unixnu() { echo "+ $PYTHON $UNIXNU/unixnu $*"; "$PYTHON" "$UNIXNU/unixnu" "$@"; }

echo "device:  $DEVICE"
echo "unixnu:  $UNIXNU"
echo "uefi:    $UEFI_ARG"
echo "kernel:  $WITH_KERNEL"
echo "images:  $IMAGES"
if [ "$DRY_RUN" = 1 ]; then
  cat <<EOF
$PYTHON $UNIXNU/unixnu defconfig $DEFCONFIG -D $DEVICE
$PYTHON $UNIXNU/unixnu build firmware --uefi $UEFI_ARG -D $DEVICE
EOF
  [ "$WITH_KERNEL" = 1 ] && echo "scripts/package.sh --os macos-27 --page-size 16k --gpu-backend native --unixnu $UNIXNU --uefi $UEFI_ARG$([ "$INIT_DATA" = 1 ] && echo ' --init-data')$([ "$SKIP_EXTRACT" = 1 ] && echo ' --skip-extract')"
  echo "$PYTHON $UNIXNU/unixnu bootimg --uefi $UEFI_ARG --ramdisk $UEFI_ARG/Resources/ramdisk -D $DEVICE"
  exit 0
fi

mkdir -p "$IMAGES"
unixnu defconfig "$DEFCONFIG" -D "$DEVICE"

if [ "$WITH_KERNEL" = 1 ]; then
  args=(--os macos-27 --page-size 16k --gpu-backend native --unixnu "$UNIXNU" --uefi "$UEFI_ARG")
  [ "$INIT_DATA" = 1 ] && args+=(--init-data)
  [ "$SKIP_EXTRACT" = 1 ] && args+=(--skip-extract)
  [ ${#EXTRA_ARGS[@]} -gt 0 ] && args+=(-- "${EXTRA_ARGS[@]}")
  echo "+ scripts/package.sh ${args[*]}"
  "$DEVICE/scripts/package.sh" "${args[@]}"
fi

# The firmware step runs the board preflight (device tree blob) and the EDK II build; with
# --kernel, release has already built it and this is a no-op that re-checks the FD.
unixnu build firmware --uefi "$UEFI_ARG" -D "$DEVICE"

# boot.img for this board: no payload ramdisk (the ABL ignores the ramdisk; the payload lives
# on rawdump) and no appended device tree (append_dtb = false in board.toml and the firmware
# config). The ramdisk field carries Mu-Silicium's 5-byte placeholder of the firmware
# checkout (Resources/ramdisk): the image shape the Meizu 20 port flashes (package-m2381-boot.py).
RAMDISK="none"
if [ -f "$UEFI_ARG/Resources/ramdisk" ]; then
  RAMDISK="$UEFI_ARG/Resources/ramdisk"
fi
unixnu bootimg --uefi "$UEFI_ARG" --ramdisk "$RAMDISK" -D "$DEVICE"

rm -f "$IMAGES"/boot.img "$IMAGES"/SILICIUM_UEFI.fd "$IMAGES"/boot.json "$IMAGES"/esp.img "$IMAGES"/kernel.macho "$IMAGES"/package.manifest.json
cp "$OUT/boot/boot.img" "$IMAGES/boot.img"
cp "$OUT/boot/boot.json" "$IMAGES/boot.json"
FD=$("$PYTHON" - "$DEVICE/board.toml" <<'PY'
import sys, tomllib
from pathlib import Path
d = tomllib.load(open(sys.argv[1], 'rb'))
print(d['firmware']['fd'].format(target='DEBUG'))
PY
)
cp "$UEFI_ARG/$FD" "$IMAGES/SILICIUM_UEFI.fd"
if [ -f "$OUT/payload/payload.img" ]; then
  cp "$OUT/payload/payload.img" "$IMAGES/esp.img"
fi
if [ -f "$OUT/kernel/kernel.macho" ]; then
  cp "$OUT/kernel/kernel.macho" "$IMAGES/kernel.macho"
fi
if [ -f "$OUT/package.manifest.json" ]; then
  cp "$OUT/package.manifest.json" "$IMAGES/package.manifest.json"
fi
( cd "$IMAGES" && shasum -a 256 boot.img SILICIUM_UEFI.fd $(ls esp.img kernel.macho 2>/dev/null) > SHA256SUMS )
cat "$IMAGES/SHA256SUMS"
echo "images: $IMAGES"
