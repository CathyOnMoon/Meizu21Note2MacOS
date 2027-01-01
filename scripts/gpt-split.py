#!/usr/bin/env python3
"""Preview route A from a complete, local six-LUN backup. No ADB, filesystem resize or device writes.

    python3 -I scripts/gpt-split.py plan --dump ../evidence/gpt-dump --size-gib 64 --out ../evidence/gpt-preview
    python3 -I scripts/gpt-split.py show --dump ../evidence/gpt-dump
    python3 -I scripts/gpt-split.py show --plan ../evidence/gpt-preview

The before/after GPT regions are for offline comparison only. Shortening a partition does NOT shrink F2FS.
Keep the raw regions private. This is not a recovery bundle and must not be applied to a phone.
"""
import argparse
import json
import os
import pathlib
import re
import sys
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gpt_backup import DUMP_FILES, NODES, gpt, json_bytes, load, save, validate  # noqa: E402
import gpt_uefi  # noqa: E402

GIB = 1 << 30
PREVIEW_FILES = ('plan.json', 'gpt-primary.before', 'gpt-backup.before', 'gpt-primary.after', 'gpt-backup.after')


def load_dump(directory):
    # Never fall back to ADB for a partial or mixed UEFI snapshot (even a dangling marker).
    root = pathlib.Path(directory).expanduser()
    if any(os.path.lexists(root / name) for name in gpt_uefi.DUMP_FILES):
        return gpt_uefi.load_dump(root)
    return validate(load(directory, DUMP_FILES))


def table(disk, geometry):
    rows = []
    for e in geometry.entries:
        size = (e['end'] - e['start'] + 1) * geometry.sector
        offset = (e['index'] - 1) * 128
        type_guid = uuid.UUID(bytes_le=geometry.table[offset:offset + 16])
        rows.append(dict(index=e['index'], name=e['name'], first_lba=e['start'], last_lba=e['end'],
                         bytes=size, gib=round(size / GIB, 4), type_guid=str(type_guid), attributes=e['flags']))
    # Only the geometry and partition types go into the report, not hardware serials or unique GUIDs.
    return dict(disk=dict(node=disk['node'], lun=disk['lun']), sector=geometry.sector,
                total_lba=geometry.total, entries=rows)


def print_table(title, info):
    print(f"{title}: {info['disk']['node']} on LUN {info['disk']['lun']}, logical sector {info['sector']} bytes, "
          f"{info['total_lba']} LBAs ({info['total_lba'] * info['sector'] / GIB:.2f} GiB)")
    uefi = info['disk']['node'] == gpt_uefi.MAIN_NODE
    columns = 'Attributes' if uefi else 'Type GUID / attributes'
    print(f'Index  Name                        First LBA       Last LBA          GiB  {columns}')
    for r in info['entries']:
        name = r['name'] if re.fullmatch(r'[A-Za-z0-9_.-]{1,36}', r['name']) else '[nonstandard]'
        if uefi and name not in gpt_uefi.DISPLAY_NAMES:
            name = '[other]'
        kind = '' if uefi else f"{r['type_guid']} "
        print(f"{r['index']:5d}  {name:24s} {r['first_lba']:13d} {r['last_lba']:14d} {r['gib']:12.4f}  "
              f"{kind}{r['attributes']:#x}")


def plan(dump, size_gib, out):
    disk, before = load_dump(dump)
    size = gpt.size_bytes(size_gib)
    user = next(e for e in before.entries if e['name'] == 'userdata')
    primary, backup, layout = before.split(size, user['index'])
    gpt.require(layout['unixnu_bytes'] == size, 'library returned a different size')
    after = gpt.GPT(primary, backup, before.sector, before.total)
    record = dict(preview_only=True, name='unixnu', layout=layout, before=table(disk, before), after=table(disk, after))
    save(out, {'plan.json': json_bytes(record),
               'gpt-primary.before': before.primary, 'gpt-backup.before': before.backup,
               'gpt-primary.after': after.primary, 'gpt-backup.after': after.backup})
    print(f"Preview only: unixnu {size / GIB:.6f} GiB, LBA {layout['unixnu_start']}..{layout['unixnu_end']} "
          f"(entry {layout['unixnu_index']}); userdata {layout['old_userdata_bytes'] / GIB:.3f} -> "
          f"{layout['new_userdata_bytes'] / GIB:.3f} GiB; alignment gap at the end {layout['tail_gap_bytes']} bytes")
    print('F2FS has not been checked or resized. Do not write these tables to a device.')


def show_plan(directory):
    files = load(directory, PREVIEW_FILES)
    record = json.loads(files['plan.json'])
    gpt.require(record['preview_only'] is True, 'expected an offline preview')
    info = record['before']
    disk, sector, total = info['disk'], info['sector'], info['total_lba']
    allowed = [dict(node='/dev/block/' + n, lun=0) for n in NODES] + [dict(node=gpt_uefi.MAIN_NODE, lun=0)]
    gpt.require(disk in allowed and type(disk['lun']) is int and type(sector) is int and
                sector in (512, 4096) and type(total) is int and total > 0, 'invalid preview geometry')
    for stage in ('before', 'after'):
        geometry = gpt.GPT(files[f'gpt-primary.{stage}'], files[f'gpt-backup.{stage}'], sector, total)
        gpt.require(record[stage] == table(disk, geometry), 'preview disagrees with GPT regions')
    print_table('before', record['before'])
    print_table('after (preview only, not F2FS-checked)', record['after'])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('plan', help='preview new GPT regions offline')
    p.add_argument('--dump', required=True, help='complete directory from gpt-dump.py or gpt_uefi.py')
    p.add_argument('--size-gib', required=True, help='size of the new partition in GiB, whole MiB increments')
    p.add_argument('--out', required=True, help='new private preview directory outside git')
    s = sub.add_parser('show', help='print the partition table of a dump or a preview')
    source = s.add_mutually_exclusive_group(required=True)
    source.add_argument('--dump')
    source.add_argument('--plan')
    args = parser.parse_args()
    try:
        if args.command == 'plan':
            plan(args.dump, args.size_gib, args.out)
        elif args.dump:
            disk, geometry = load_dump(args.dump)
            print_table('GPT as read', table(disk, geometry))
        else:
            show_plan(args.plan)
    except (OSError, UnicodeError, KeyError, TypeError, json.JSONDecodeError):
        print('STOP: cannot read the snapshot or write a new private preview', file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
