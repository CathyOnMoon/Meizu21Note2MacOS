#!/usr/bin/env python3
"""Plan the userdata split for the macOS root image offline: nothing here talks to a device.

Route A (docs/RISK.md #1) needs a raw partition of about 18 GiB for the root windows. Flyme's kernel (5.15) cannot
shrink its f2fs, so the split is a GPT change only: userdata keeps its start, type, GUID and attributes and ends
earlier; a new partition takes the tail of the old userdata range. Flyme formats /data again afterwards.

The tables are computed by UniXNU's gpt.py (scripts/dual_sys/gpt.py of the sibling checkout, the library of its
dual-system tool): the primary and backup GPT are validated against each other, the entries array is changed in two
places (userdata's last LBA, one empty entry) and both headers get fresh CRCs. What this script writes is a bundle
that scripts/gpt-write.sh later writes to the phone from a root recovery, in its own confirmation round:

    gpt-primary.before / gpt-backup.before   the regions as read from the phone (scripts/gpt-dump.py)
    gpt-primary.after  / gpt-backup.after    the regions to write
    plan.json, plan.env, gpt-write.sh, SHA256SUMS

    python3 scripts/gpt-split.py plan --dump out/gpt-dump --size-gib 64 --out out/gpt-plan
    python3 scripts/gpt-split.py show --dump out/gpt-dump | --plan out/gpt-plan

Needs the sibling checkout UniXNU/ next to this repository. The bundle holds the hardware serial in plan.env
(the recovery script checks it): keep it on the owner's machine, never in a repository.
"""
import argparse
import hashlib
import json
import os
import pathlib
import shlex
import shutil
import struct
import sys
import uuid

DEVICE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVICE.parent / 'UniXNU' / 'scripts' / 'dual_sys'))
import gpt  # noqa: E402  (UniXNU's gpt.py: require, read_gpt, GPT, size_bytes)

GIB = 1 << 30


def load_dump(directory):
    """The main disk's geometry and its two GPT regions, as scripts/gpt-dump.py wrote them."""
    directory = pathlib.Path(directory)
    disk = json.loads((directory / 'disk.json').read_text())
    sector, total = disk['sector'], disk['total_bytes'] // disk['sector']
    primary = (directory / 'gpt-primary.before').read_bytes()
    backup = (directory / 'gpt-backup.before').read_bytes()
    return disk, gpt.GPT(primary, backup, sector, total), primary, backup


def table(disk, geometry, entries):
    rows = []
    for e in entries:
        gib = (e['end'] - e['start'] + 1) * geometry['sector'] / GIB
        rows.append(dict(index=e['index'], name=e['name'], first_lba=e['start'], last_lba=e['end'],
                         bytes=(e['end'] - e['start'] + 1) * geometry['sector'], gib=round(gib, 4),
                         type_guid=str(uuid.UUID(bytes_le=geometry['table'][(e['index'] - 1) * 128:(e['index'] - 1) * 128 + 16])),
                         guid=e['guid'], attributes=e['flags']))
    return dict(disk=disk, sector=geometry['sector'], total_lba=geometry['total'], entries=rows)


def print_table(title, info):
    print(f"{title}: {info['disk']['node']} on {info['disk']['lun']}, logical sector {info['sector']} bytes, "
          f"{info['total_lba']} LBAs ({info['total_lba'] * info['sector'] / GIB:.2f} GiB)")
    print('Index  Name                        First LBA       Last LBA          GiB  Type GUID / attributes')
    for r in info['entries']:
        print(f"{r['index']:5d}  {r['name']:24s} {r['first_lba']:13d} {r['last_lba']:14d} {r['gib']:12.4f}  {r['type_guid']} {r['attributes']:#x}")


def plan(dump, size_gib, out):
    name = 'unixnu'   # fixed by UniXNU's gpt.split(); the UFS driver's patch must look for this name
    disk, before, primary, backup = load_dump(dump)
    size = gpt.size_bytes(size_gib)
    users = [e for e in before.entries if e['name'] == 'userdata']
    gpt.require(len(users) == 1, 'the dump must hold exactly one partition named userdata')
    primary_after, backup_after, layout = before.split(size, users[0]['index'])
    gpt.require(layout['unixnu_bytes'] == size, 'library returned a different size')
    out = pathlib.Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    os.chmod(out, 0o700)
    shutil.copyfile(pathlib.Path(dump) / 'gpt-primary.before', out / 'gpt-primary.before')
    shutil.copyfile(pathlib.Path(dump) / 'gpt-backup.before', out / 'gpt-backup.before')
    (out / 'gpt-primary.after').write_bytes(primary_after)
    (out / 'gpt-backup.after').write_bytes(backup_after)
    shutil.copyfile(DEVICE / 'scripts' / 'gpt-write.sh', out / 'gpt-write.sh')
    serial = disk.get('serial') or ''
    gpt.require(bool(serial), 'the dump has no hardware serial; the recovery script needs it to check the device')
    variables = dict(NAME=name, DISK=disk['node'], HARDWARE_SERIAL=serial, KERNEL=disk.get('kernel', ''),
                     DISK_BYTES=disk['total_bytes'], SECTOR=before.sector,
                     BACKUP_LBA=before.total - 1 - before.h['blocks'],
                     PRIMARY_BLOCKS=2 + before.h['blocks'], BACKUP_BLOCKS=1 + before.h['blocks'],
                     START=layout['unixnu_start'], END=layout['unixnu_end'],
                     OLD_USERDATA_BYTES=layout['old_userdata_bytes'], NEW_USERDATA_BYTES=layout['new_userdata_bytes'],
                     CONFIRM=f"{serial} {name} {size}")
    (out / 'plan.env').write_text(''.join(f'{k}={shlex.quote(str(v))}\n' for k, v in variables.items()),
                                  encoding='utf-8', newline='\n')
    after = gpt.GPT(primary_after, backup_after, before.sector, before.total)
    record = dict(layout=layout, name=name, before=table(disk, dict(before.h, sector=before.sector, total=before.total, table=before.table), before.entries),
                  after=table(disk, dict(after.h, sector=after.sector, total=after.total, table=after.table), after.entries))
    (out / 'plan.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    files = sorted(p for p in out.iterdir() if p.is_file())
    (out / 'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in files),
                                    encoding='utf-8', newline='\n')
    print(f"Planned {name}: {size / GIB:.6f} GiB, LBA {layout['unixnu_start']}..{layout['unixnu_end']} "
          f"(entry {layout['unixnu_index']}); userdata {layout['old_userdata_bytes'] / GIB:.3f} -> "
          f"{layout['new_userdata_bytes'] / GIB:.3f} GiB; alignment gap at the end {layout['tail_gap_bytes']} bytes")
    print(f"Bundle: {out}")
    print('Push the bundle to recovery RAM (/tmp), run: sh gpt-write.sh check, then, in its own confirmation round, apply.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('plan', help='compute the new GPT regions from a dump')
    p.add_argument('--dump', required=True, help='directory written by scripts/gpt-dump.py')
    p.add_argument('--size-gib', required=True, help='size of the new partition in GiB, whole MiB increments')
    p.add_argument('--out', required=True, help='new directory for the bundle')
    s = sub.add_parser('show', help='print the partition table of a dump or a plan')
    s.add_argument('--dump')
    s.add_argument('--plan')
    args = parser.parse_args()
    try:
        if args.command == 'plan':
            plan(args.dump, args.size_gib, args.out)
        elif args.dump:
            disk, geometry, _, _ = load_dump(args.dump)
            print_table('GPT as read', table(disk, dict(geometry.h, sector=geometry.sector, total=geometry.total, table=geometry.table), geometry.entries))
        elif args.plan:
            record = json.loads((pathlib.Path(args.plan) / 'plan.json').read_text())
            print_table('before', record['before'])
            print()
            print_table('after', record['after'])
        else:
            parser.error('show needs --dump or --plan')
    except (ValueError, OSError, KeyError) as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
