#!/usr/bin/env python3
"""Generate the payload's Apple device tree from board.toml [adt] and the hardware DTS on the host.

The payload step of CI compiles device_tree.source (device:dts/m2468.dts with the SoC feed's dts
directory) and runs UniXNU's devicetree.generate over the blob and board.toml [adt] / [payload.adt].
That is pure Python and dtc, so it can run here in a second instead of after the 25-minute kernel
build of a kernel-tier run (run 52797598267 died there: struct.error from a [adt] table whose
keys were not the typed property tables the generator expects).

    python3 scripts/check-adt.py [--seed 8HEX] [--kernel kernel.macho] [--ramdisk seed.img]

Needs dtc (brew install dtc) and the sibling checkouts UniXNU/ and UniXNU-sm8550-common/ next to
this repository, each at the revision configs/companion-pins.toml and feeds.toml pin. Exit status 0
when the device tree generates and the nodes and properties the kernel and DarwinBoot read are
present. The seed is the public default 00000001 unless given; the real one is never passed here.
Nothing is written outside a temporary directory and nothing here touches a device.

Scope: board.toml's own [adt] and [payload.adt] tables over the hardware DTS. CI merges the arch,
SoC and OS profiles into the board first, so its kernel.macho.adt is larger (16416 bytes against
13624 here on 2026-12-31); what the profiles add is UniXNU's business, what this checks is the
device repository's part of the tree.

/chosen/memory-map must describe the Data seed as it is packed: the seed tool always writes the
DBRDISK1 format (a 32 GiB logical volume in 21 MiB), so a board with data_gib needs
[payload.adt] packed_data_ramdisk = true. The first kernel boot (2026-12-31) had RAMDisk instead;
DarwinBoot sized the seed at its logical size and refused it: "returned: Bad Buffer Size". With
--kernel and --ramdisk (the downloaded images) the window arithmetic of DarwinBoot.c is replayed
over the real files: kernel span, tree, seed and the 32 MiB the loader keeps free, against
/chosen/darwinboot-memory-size.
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

MIB = 1024 * 1024
WINDOW_MIN, WINDOW_MAX = 0x10000000, 0x400000000   # DarwinWindowSizeValid, WindowSize.h
BLOCK = 32 * MIB                                    # BLOCK_SIZE the loader keeps free at the end of the window
PAGE = 4096


def pinned(checkout, revision, name, as_checked_out=False):
    head = subprocess.run(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    if head != revision and not as_checked_out:
        raise SystemExit(f'{name} checkout {checkout} is at {head[:12]}, the pin is {revision[:12]}: check out the pinned revision')
    return checkout


def adt_summary(data):
    """Walk the flat ADT of UniXNU's devicetree.node: (nodes, properties, {path: {name: value}})."""
    stats = {'nodes': 0, 'props': 0}
    nodes = {}

    def walk(position, parent):
        count, children = struct.unpack_from('<II', data, position)
        position += 8
        props = {}
        name = None
        for _ in range(count):
            key, length = struct.unpack_from('<32sI', data, position)
            position += 36
            value = data[position:position + length]
            position += length + (-length % 4)
            key = key.rstrip(b'\0').decode()
            stats['props'] += 1
            if key == 'name':
                name = value.rstrip(b'\0').decode()
            else:
                props[key] = value
        if name is None or len(name) > 31:
            raise SystemExit('ADT property order is invalid: a node must start with its name')
        stats['nodes'] += 1
        path = parent + '/' + name
        nodes[path] = props
        for _ in range(children):
            position = walk(position, path)
        return position

    end = walk(0, '')
    if end != len(data):
        raise SystemExit(f'ADT is {len(data)} bytes, the node structure ends at {end}')
    return stats['nodes'], stats['props'], nodes


def u64(value):
    return struct.unpack('<Q', value)[0]


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def check_memory_map(nodes, board):
    """/chosen/memory-map and /chosen/darwinboot-memory-size as DarwinBoot.c reads them."""
    adt = board['payload'].get('adt', {})
    mappings = nodes.get('/device-tree/chosen/memory-map', {})
    if 'RAMDisk' in mappings and 'PackedRAMDisk' in mappings:
        raise SystemExit('the loader refuses a tree with both RAMDisk and PackedRAMDisk')
    for name in ('RAMDisk', 'PackedRAMDisk'):
        if name in mappings and len(mappings[name]) != 16:
            raise SystemExit(f'/chosen/memory-map {name} is {len(mappings[name])} bytes, the loader needs 16')
    if board['payload']['runtime'].get('data_gib') and 'PackedRAMDisk' not in mappings:
        raise SystemExit('board.toml asks for a Data seed (data_gib) but the tree says RAMDisk: the seed tool always packs '
                         'it (DBRDISK1, the logical size in data_gib), DarwinBoot would size it at its logical size and '
                         'refuse it with Bad Buffer Size. Set packed_data_ramdisk = true in [payload.adt].')
    if not adt.get('packed_data_ramdisk') and 'PackedRAMDisk' in mappings:
        raise SystemExit('the tree says PackedRAMDisk but [payload.adt] has no packed_data_ramdisk')
    size = nodes['/device-tree/chosen'].get('darwinboot-memory-size')
    if size is None or len(size) != 8:
        raise SystemExit('/chosen/darwinboot-memory-size is missing or not 8 bytes: DarwinBoot returns EFI_COMPROMISED_DATA')
    window = u64(size)
    if not WINDOW_MIN <= window <= WINDOW_MAX or window % 0x200000:
        raise SystemExit(f'/chosen/darwinboot-memory-size {window:#x} is outside {WINDOW_MIN:#x}..{WINDOW_MAX:#x} in 2 MiB steps: '
                         'the loader returns EFI_COMPROMISED_DATA')
    packed = 'PackedRAMDisk' in mappings
    return window, packed


def ramdisk_layout(path):
    """RamdiskLayout of DarwinBoot.c / PackedRamdisk.h over the seed file: (bytes in the window, packed)."""
    raw = pathlib.Path(path).read_bytes()
    size = len(raw)
    if size > 256 * MIB:
        raise SystemExit(f'{path.name} is {size} bytes: the loader refuses a ramdisk over 256 MiB')
    if size < 8 or raw[:8] != b'DBRDISK1':
        return align(size, 16384), False
    if size < 32 or struct.unpack_from('<II', raw, 8) != (1, PAGE):
        raise SystemExit(f'{path.name}: DBRDISK1 header with another version or page size than 1 and {PAGE}')
    logical, count = struct.unpack_from('<QQ', raw, 16)
    if not 0 < logical <= 1 << 40 or logical % PAGE or count > 65536 or count > (size - 32) // 16:
        raise SystemExit(f'{path.name}: DBRDISK1 header the loader rejects (logical {logical:#x}, {count} extents)')
    cursor, end = 32 + count * 16, 0
    for index in range(count):
        offset, length = struct.unpack_from('<QQ', raw, 32 + index * 16)
        if (not length or (offset | length) % PAGE or offset < end or offset > logical
                or length > logical - offset or length > size - cursor):
            raise SystemExit(f'{path.name}: DBRDISK1 extent {index} the loader rejects')
        end, cursor = offset + length, cursor + length
    if cursor != size:
        raise SystemExit(f'{path.name}: DBRDISK1 extents end at {cursor}, the file is {size} bytes')
    return align(size, 16384), True


def kernel_span(path):
    """The span of the segments DarwinBoot copies: ParseKernelHeader over the root header."""
    image = pathlib.Path(path).read_bytes()
    if len(image) < 32 or struct.unpack_from('<I', image, 0)[0] != 0xfeedfacf or struct.unpack_from('<I', image, 4)[0] != 0x100000c:
        raise SystemExit(f'{path.name} is not a 64-bit Mach-O')
    span = [0, 0]
    position, count = 32, struct.unpack_from('<I', image, 16)[0]
    for _ in range(count):
        command, length = struct.unpack_from('<II', image, position)
        if command == 0x19:
            address, size = struct.unpack_from('<QQ', image, position + 24)
            if size:
                span = [min(span[0] or address, address), max(span[1], address + size)]
        position += length
    base, end = span
    if not base or end - base > 256 * MIB - 2 * MIB or base % PAGE:
        raise SystemExit(f'{path.name}: segments span {end - base:#x} bytes at {base:#x}: the loader returns EFI_LOAD_ERROR')
    return end - base


def check_window(window, packed, tree_size, ramdisk_bytes, kernel):
    """PlaceImage and the Used check of DarwinBoot.c; the trust cache and the GPU addon are not counted."""
    used = align(kernel, 16384) + 16384                  # boot args, then the tree
    used = align(used + tree_size, 16384)                # ramdisk
    used = align(used + ramdisk_bytes, 16384)            # trust cache, addon, root policies: all empty here
    if used > window - BLOCK:
        raise SystemExit(f'the loader would refuse this boot: used {used / MIB:.1f} MiB (kernel {kernel / MIB:.1f}, tree '
                         f'{tree_size}, ramdisk {ramdisk_bytes / MIB:.1f} MiB{" packed" if packed else " dense"}) against the '
                         f'{window / MIB:.0f} MiB window less {BLOCK // MIB} MiB: Bad Buffer Size')
    return used


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seed', default='00000001', help='platform seed for /chosen/unique-chip-id (8 hex digits; the public default)')
    parser.add_argument('--as-checked-out', action='store_true',
                        help='do not compare the sibling checkouts with the pins (CI, where the checkouts are the build inputs)')
    parser.add_argument('--kernel', type=pathlib.Path, help='a built kernel.macho: replay the loader window arithmetic')
    parser.add_argument('--ramdisk', type=pathlib.Path, help='the Data seed of the same build (scratch-data.img, data.dbr)')
    args = parser.parse_args()
    if len(args.seed) != 8 or any(c not in '0123456789abcdefABCDEF' for c in args.seed):
        raise SystemExit('--seed must be 8 hex digits')
    if bool(args.kernel) != bool(args.ramdisk):
        raise SystemExit('--kernel and --ramdisk go together')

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
    nodes, props, table = adt_summary(adt)
    top = [path.rsplit('/', 1)[1] for path in table if path.count('/') == 2]
    wanted = ['chosen', 'cpus', 'psci', 'arm-io', 'defaults', 'product', 'buttons']
    missing = [name for name in wanted if f'/device-tree/{name}' not in table]
    if missing:
        raise SystemExit('the device tree lacks the nodes the kernel reads: ' + ', '.join(missing))
    defaults = board.get('adt', {}).get('defaults', {})
    if 'kern' in defaults.get('u32', {}):
        raise SystemExit('board.toml [adt.defaults.u32] has a child table "kern": write "kern.maxvnodes" as a quoted key')
    window, packed = check_memory_map(table, board)

    report = f'window {window / MIB:.0f} MiB, memory-map ' + ', '.join(sorted(table['/device-tree/chosen/memory-map']))
    if args.kernel:
        ramdisk_bytes, seed_packed = ramdisk_layout(args.ramdisk)
        if packed != seed_packed:
            raise SystemExit(f'the tree says {"PackedRAMDisk" if packed else "RAMDisk"} but {args.ramdisk.name} is '
                             f'{"packed" if seed_packed else "a dense image"}: DarwinBoot returns EFI_COMPROMISED_DATA')
        used = check_window(window, packed, len(adt), ramdisk_bytes, kernel_span(args.kernel))
        report += f'; replay with {args.kernel.name} and {args.ramdisk.name}: used {used / MIB:.1f} MiB of the window'
    print(f'PASS: ADT {len(adt)} bytes, {nodes} nodes, {props} properties; root children: '
          + ', '.join(top) + '; ' + report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
