#!/usr/bin/env python3
"""Generate the payload's Apple device tree from board.toml [adt] and the hardware DTS on the host.

The payload step of CI compiles device_tree.source (device:dts/m2468.dts with the SoC feed's dts
directory) and runs UniXNU's devicetree.generate over the blob and board.toml [adt] / [payload.adt].
That is pure Python and dtc, so it can run here in a second instead of after the 25-minute kernel
build of a kernel-tier run (run 52797598267 died there: struct.error from a [adt] table whose
keys were not the typed property tables the generator expects).

    python3 scripts/check-adt.py [--seed 8HEX]

Needs dtc (brew install dtc) and the sibling checkouts UniXNU/ and UniXNU-sm8550-common/ next to
this repository, each at the revision configs/companion-pins.toml and feeds.toml pin. Exit status 0
when the device tree generates and the nodes the kernel reads are present. The seed is the public
default 00000001 unless given; the real one is never passed here. Nothing is written outside a
temporary directory and nothing here touches a device.

Scope: board.toml's own [adt] and [payload.adt] tables over the hardware DTS. CI merges the arch,
SoC and OS profiles into the board first, so its kernel.macho.adt is larger (16416 bytes against
13624 here on 2026-12-31); what the profiles add is UniXNU's business, what this checks is the
device repository's part of the tree.
"""
import argparse
import pathlib
import struct
import subprocess
import sys
import tempfile
import tomllib

DEVICE = pathlib.Path(__file__).resolve().parents[1]
ROOT = DEVICE.parent


def pinned(checkout, revision, name, as_checked_out=False):
    head = subprocess.run(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    if head != revision and not as_checked_out:
        raise SystemExit(f'{name} checkout {checkout} is at {head[:12]}, the pin is {revision[:12]}: check out the pinned revision')
    return checkout


def adt_summary(data):
    """Walk the flat ADT of UniXNU's devicetree.node: (nodes, properties, [(depth, name)])."""
    stats = {'nodes': 0, 'props': 0, 'names': []}

    def walk(position, depth):
        count, children = struct.unpack_from('<II', data, position)
        position += 8
        name = None
        for _ in range(count):
            key, length = struct.unpack_from('<32sI', data, position)
            position += 36
            value = data[position:position + length]
            position += length + (-length % 4)
            if key.rstrip(b'\0') == b'name':
                name = value.rstrip(b'\0').decode()
            stats['props'] += 1
        if name is None or len(name) > 31:
            raise SystemExit('ADT property order is invalid: a node must start with its name')
        stats['nodes'] += 1
        stats['names'].append((depth, name))
        for _ in range(children):
            position = walk(position, depth + 1)
        return position

    end = walk(0, 0)
    if end != len(data):
        raise SystemExit(f'ADT is {len(data)} bytes, the node structure ends at {end}')
    return stats['nodes'], stats['props'], stats['names']


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seed', default='00000001', help='platform seed for /chosen/unique-chip-id (8 hex digits; the public default)')
    parser.add_argument('--as-checked-out', action='store_true',
                        help='do not compare the sibling checkouts with the pins (CI, where the checkouts are the build inputs)')
    args = parser.parse_args()
    if len(args.seed) != 8 or any(c not in '0123456789abcdefABCDEF' for c in args.seed):
        raise SystemExit('--seed must be 8 hex digits')

    board = tomllib.loads((DEVICE / 'board.toml').read_text())
    pins = tomllib.loads((DEVICE / 'configs/companion-pins.toml').read_text())['companion']
    feeds = tomllib.loads((DEVICE / 'feeds.toml').read_text())['source']
    core = pinned(ROOT / 'UniXNU', pins['unixnu']['commit'], 'UniXNU', args.as_checked_out)
    soc = pinned(ROOT / 'UniXNU-sm8550-common', next(f['commit'] for f in feeds if f['kind'] == 'soc'), 'the SoC feed',
                 args.as_checked_out)

    spec = board['device_tree']
    source = DEVICE / spec['source'].partition(':')[2]
    includes = []
    for directory in spec.get('include_dirs', []):
        kind, _, rest = directory.partition(':')
        includes.append({'device': DEVICE, 'soc': soc, 'arch': core / 'profiles/arch/arm64e', 'os': core / 'profiles/os' / board['board']['os_profile']}[kind] / rest)

    sys.path.insert(0, str(core / 'scripts'))
    from unixnu import devicetree  # noqa: E402

    with tempfile.TemporaryDirectory(prefix='m2468-adt-') as scratch:
        blob = pathlib.Path(scratch) / 'hardware.dtb'
        command = ['dtc', '-I', 'dts', '-O', 'dtb', '-o', str(blob)]
        for directory in includes:
            command += ['-i', str(directory)]
        result = subprocess.run([*command, str(source)], capture_output=True, text=True)
        if result.returncode:
            raise SystemExit('dtc failed:\n' + result.stderr[-2000:])
        try:
            adt = devicetree.generate(blob, board, unique_chip_id=args.seed, data=True, trust=True)
        except (struct.error, ValueError, devicetree.Error, KeyError, TypeError) as error:
            raise SystemExit(f'the payload step would fail here - board.toml [adt] / [payload.adt] or the hardware DTS: '
                             f'{type(error).__name__}: {error}')
    nodes, props, names = adt_summary(adt)
    top = [name for depth, name in names if depth == 1]
    wanted = ['chosen', 'cpus', 'psci', 'arm-io', 'defaults', 'product', 'buttons']
    missing = [name for name in wanted if name not in top]
    if missing:
        raise SystemExit('the device tree lacks the nodes the kernel reads: ' + ', '.join(missing))
    defaults = board.get('adt', {}).get('defaults', {})
    if 'kern' in defaults.get('u32', {}):
        raise SystemExit('board.toml [adt.defaults.u32] has a child table "kern": write "kern.maxvnodes" as a quoted key')
    print(f'PASS: ADT {len(adt)} bytes, {nodes} nodes, {props} properties; root children: '
          + ', '.join(top))
    return 0


if __name__ == '__main__':
    sys.exit(main())
