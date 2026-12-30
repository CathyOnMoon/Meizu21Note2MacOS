#!/usr/bin/env python3
"""Fetch the board device tree blob of the UEFI package before the firmware build.

The firmware installs Platforms/Meizu/m2468Pkg/FdtBlob/sm8550-meizu-21note.dtb through
DtPlatformDxe. The blob is compiled from the GPL board sources of the mainline Linux port of
this phone, so it is kept out of both repositories (uefi-m2468 FdtBlob/Source.txt). This
preflight step of board.toml [firmware] downloads the pinned copy of leluo123/m2468-uefi,
checks its SHA-256 and writes it into the firmware checkout.

Environment (set by "unixnu build firmware"): UNIXNU_UEFI (firmware checkout),
UNIXNU_DEVICE (this repository). A blob that already matches is left alone; the build never
runs with a blob that differs from the pin.
"""
import hashlib
import os
import sys
import tomllib
import urllib.request
from pathlib import Path


def main():
    device = Path(os.environ.get('UNIXNU_DEVICE') or Path(__file__).resolve().parents[1])
    uefi = os.environ.get('UNIXNU_UEFI')
    if not uefi:
        sys.exit('fetch-m2468-fdtblob.py: UNIXNU_UEFI (the firmware checkout) is not set; run "unixnu build firmware --uefi DIR"')
    board = tomllib.loads((device / 'board.toml').read_text())
    spec = board.get('firmware', {}).get('fdt_blob')
    if not spec:
        sys.exit('fetch-m2468-fdtblob.py: board.toml has no [firmware.fdt_blob]')
    target = Path(uefi) / spec['path']
    digest = hashlib.sha256()
    if target.is_file():
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest == spec['sha256']:
            print(f'fdt blob: {target} matches {spec["sha256"][:16]}')
            return
        print(f'fdt blob: {target} is {digest[:16]}, replacing it with the pinned blob')
    print(f'fdt blob: fetching {spec["url"]}')
    request = urllib.request.Request(spec['url'], headers={'User-Agent': 'Meizu21Note2MacOS'})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        sys.exit('fetch-m2468-fdtblob.py: the blob is larger than 8 MiB')
    actual = hashlib.sha256(data).hexdigest()
    if actual != spec['sha256']:
        sys.exit(f'fetch-m2468-fdtblob.py: SHA-256 mismatch: {actual} (pinned {spec["sha256"]})')
    if data[:4] != b'\xd0\x0d\xfe\xed':
        sys.exit('fetch-m2468-fdtblob.py: the downloaded file is not a flattened device tree')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    print(f'fdt blob: wrote {target} ({len(data)} bytes, {actual[:16]})')


if __name__ == '__main__':
    main()
