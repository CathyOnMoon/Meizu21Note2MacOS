"""Private, complete m2468 GPT snapshots shared by the reader and the offline planner."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import uuid
import zlib

DEVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVICE.parent / 'UniXNU' / 'scripts' / 'dual_sys'))
import gpt  # noqa: E402

# E6 names these six disks. Their letters are NOT LUN numbers. Check the SCSI addresses
# under the SM8550 UFS controller (docs/HARDWARE.md), not just the last path component.
NODES = ('sda', 'sdb', 'sdc', 'sdd', 'sde', 'sdf')
UFS_DEVICE = re.compile(
    r'(?P<target>/sys/devices/(?:[\w.,@:+-]+/)*1d84000\.ufs(?:hc)?/host(?P<host>[0-9]+)/'
    r'target(?P<hct>(?P=host):[0-9]+:[0-9]+))/(?P=hct):(?P<lun>[0-5])', re.ASCII)
DUMP_FILES = ('disk.json', 'gpt-primary.before', 'gpt-backup.before') + tuple(
    name for node in NODES for name in (f'disk-{node}.json', f'gpt-{node}-primary.before', f'gpt-{node}-backup.before'))
EMPTY = bytes(16)
# E13: Qualcomm's partition tool ends the list on LUN 1-5 with one unused slot that has no type GUID,
# the name last_parti and the remaining space. It is not a partition. LUN 0 has none.
LAST_PARTI = 'last_parti'
TABLE_KEYS = ('first', 'last', 'guid', 'count', 'blocks', 'crc')


def marker(entry, usable):
    """The vendor end-of-list slot: no type GUID, a unique GUID, the name, and nothing else but its range."""
    if entry[:16] != EMPTY or entry[16:32] == EMPTY:
        return False
    try:
        name, separator, rest = entry[56:].decode('utf-16-le').partition('\0')
    except UnicodeDecodeError:
        return False
    first, last = struct.unpack_from('<QQ', entry, 32)
    return (name == LAST_PARTI and bool(separator) and not rest.strip('\0') and
            usable[0] <= first <= last <= usable[1])


def load_table(primary, backup, sector, total):
    """Both copies with the UniXNU gpt.GPT checks, plus the vendor marker. Same attributes and split().

    The result is a gpt.GPT built without its __init__, so split() and the planners see the usual object.
    Only slots that are entirely zero or the last_parti marker may be unused.
    """
    h = gpt.header(primary[sector:2 * sector], sector, 1, total)
    b = gpt.header(backup[-sector:], sector, total - 1, total)
    gpt.require(len(primary) == (2 + h['blocks']) * sector and
                len(backup) == (1 + h['blocks']) * sector, 'short GPT regions')
    gpt.require(all(h[k] == b[k] for k in TABLE_KEYS), 'primary and backup GPT disagree')
    gpt.require(primary[510:512] == b'\x55\xaa', 'missing protective MBR')
    mbr_types = [primary[446 + i * 16 + 4] for i in range(4)]
    gpt.require(mbr_types.count(0xee) == 1 and all(t in (0, 0xee) for t in mbr_types),
                'hybrid or missing protective MBR')
    raw = primary[2 * sector:2 * sector + h['count'] * 128]
    gpt.require(raw == backup[:len(raw)] and zlib.crc32(raw) == h['crc'], 'GPT entry CRC or copy mismatch')
    entries = []
    for i in range(h['count']):
        entry = raw[i * 128:(i + 1) * 128]
        if entry[:16] == EMPTY:
            gpt.require(entry == bytes(128) or marker(entry, (h['first'], h['last'])), 'nonzero unused GPT entry')
            continue
        start, end, flags = struct.unpack_from('<QQQ', entry, 32)
        name = entry[56:128].decode('utf-16-le').split('\0', 1)[0]
        gpt.require(h['first'] <= start <= end <= h['last'], 'partition outside GPT usable range')
        gpt.require(entry[16:32] != EMPTY, 'missing partition GUID')
        entries.append(dict(index=i + 1, name=name, start=start, end=end, flags=flags,
                            guid=str(uuid.UUID(bytes_le=entry[16:32]))))
    ordered = sorted(entries, key=lambda e: e['start'])
    gpt.require(all(a['end'] < b['start'] for a, b in zip(ordered, ordered[1:])), 'overlapping partitions')
    gpt.require(len({e['guid'] for e in ordered}) == len(ordered), 'duplicate partition GUIDs')
    table = gpt.GPT.__new__(gpt.GPT)
    table.sector, table.total, table.primary, table.backup = sector, total, primary, backup
    table.h, table.table, table.entries = h, raw, entries
    return table


def identify(paths):
    gpt.require(set(paths) == set(NODES), 'expected exactly sda through sdf')
    addresses = {node: UFS_DEVICE.fullmatch(path) for node, path in paths.items()}
    gpt.require(all(addresses.values()), 'unrecognized UFS device path')
    gpt.require(len({m['target'] for m in addresses.values()}) == 1, 'disks do not share a UFS target')
    luns = {node: int(m['lun']) for node, m in addresses.items()}
    gpt.require(set(luns.values()) == set(range(6)), 'expected one disk for each UFS LUN 0 through 5')
    return luns


def disk_info(node, path, lun, table):
    entries = [dict(index=e['index'], name=e['name'], first_lba=e['start'], last_lba=e['end'],
                    bytes=(e['end'] - e['start'] + 1) * table.sector, guid=e['guid'], attributes=e['flags'])
               for e in table.entries]
    return dict(node='/dev/block/' + node, disk=node, sys_device=path, lun=lun, sector=table.sector,
                total_bytes=table.sector * table.total, total_lba=table.total, entries=entries)


def json_bytes(value):
    return (json.dumps(value, indent=2) + '\n').encode()


def checksums(files):
    return ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name, data in sorted(files.items())).encode()


def save(directory, files):
    """Publish the manifest last. A failed capture or partial host write is never a usable dump."""
    out = Path(directory).expanduser()
    gpt.require(not out.is_symlink(), 'output directory cannot be a symlink')
    out = out.resolve()
    gpt.require(not any((p / '.git').exists() for p in out.parents), 'keep private GPT files outside git work trees')
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in files.items():
        dest = out / name
        with dest.open('xb') as f:
            dest.chmod(0o600)
            f.write(data)
        gpt.require(dest.read_bytes() == data, 'local readback failed; no completion manifest')
    with (out / 'SHA256SUMS').open('xb') as f:
        (out / 'SHA256SUMS').chmod(0o600)
        f.write(checksums(files))


def load(directory, names):
    """Read only fixed filenames, never paths taken from a checksum file."""
    root = Path(directory).expanduser()
    gpt.require(root.is_dir() and not root.is_symlink(), 'expected a private snapshot directory')

    def read(name):
        path = root / name
        gpt.require(not path.is_symlink() and path.is_file(), f'missing or unsafe file: {name}')
        # UniXNU permits at most 4096 entries of 128 bytes per GPT. Allow room for their JSON, too.
        gpt.require(path.stat().st_size <= 4 << 20, f'oversized file: {name}')
        return path.read_bytes()

    manifest = read('SHA256SUMS')
    files = {name: read(name) for name in names}
    gpt.require(manifest == checksums(files), 'incomplete snapshot or SHA256SUMS mismatch')
    return files


def validate(files):
    """Re-parse all twelve GPT copies. Hashes detect damage, not the origin or identity of a disk."""
    gpt.require(set(files) == set(DUMP_FILES), 'incomplete six-LUN backup')
    disks = {node: json.loads(files[f'disk-{node}.json']) for node in NODES}
    luns = identify({node: d['sys_device'] for node, d in disks.items()})
    main = json.loads(files['disk.json'])
    gpt.require(re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', main['serial']), 'missing device identity')
    gpt.require(type(main['userdata_start_512']) is int and type(main['userdata_bytes']) is int,
                'invalid userdata geometry')
    tables = {}
    for node, info in disks.items():
        sector, size = info['sector'], info['total_bytes']
        gpt.require(type(sector) is int and sector in (512, 4096) and type(size) is int and
                    size > 0 and size % sector == 0, 'invalid disk geometry')
        table = load_table(files[f'gpt-{node}-primary.before'], files[f'gpt-{node}-backup.before'], sector, size // sector)
        gpt.require(info == disk_info(node, info['sys_device'], luns[node], table), f'{node}: disk metadata mismatch')
        tables[node] = table

    node = next(n for n in NODES if luns[n] == 0)
    table = tables[node]
    gpt.require(all(main[k] == v for k, v in disks[node].items()) and files['gpt-primary.before'] == table.primary and
                files['gpt-backup.before'] == table.backup, 'main disk must match both copies of LUN 0')
    users = [(n, e) for n, t in tables.items() for e in t.entries if e['name'] == 'userdata']
    gpt.require(len(users) == 1 and users[0][0] == node, 'expected exactly one userdata, on LUN 0')
    targets = [(n, e['name']) for n, t in tables.items() for e in t.entries if e['name'].lower() == 'unixnu']
    gpt.require(not targets or targets == [(node, 'unixnu')], 'ambiguous unixnu name or wrong LUN')
    user = users[0][1]
    gpt.require(main['userdata_node'] == f"/dev/block/{node}{user['index']}" and
                main['userdata_start_512'] * 512 == user['start'] * table.sector and
                main['userdata_bytes'] == (user['end'] - user['start'] + 1) * table.sector,
                'userdata alias, start or size disagrees with the GPT')
    return disks[node], table
