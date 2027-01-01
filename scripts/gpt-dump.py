#!/usr/bin/env python3
"""Back up both GPT copies of the six m2468 UFS LUNs over root ADB in TWRP.

    python3 -I scripts/gpt-dump.py --main sda --out ../evidence/gpt-dump

Only reads on the phone; no mounts or uploads. The disk letters must match the E6 inventory,
but sysfs determines the LUN numbers. Keep the new directory outside git and on this Mac:
disk.json contains the hardware serial, and the GPTs contain device-specific GUIDs.
"""
import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gpt_backup import NODES, disk_info, gpt, identify, json_bytes, load_table, save, validate  # noqa: E402


class ADB:
    def __init__(self, executable, serial=None):
        self.command = [executable]
        rows = self.run('devices').decode().splitlines()[1:]
        devices = [line.split() for line in rows if line.strip()]
        if serial:
            devices = [r for r in devices if r[0] == serial]
        gpt.require(len(devices) == 1 and len(devices[0]) >= 2 and devices[0][1] in ('device', 'recovery'),
                    'connect exactly one authorized device, or select one with --serial')
        gpt.require(re.fullmatch(r'[A-Za-z0-9_.:-]+', devices[0][0]), 'unsupported ADB serial')
        self.command += ['-s', devices[0][0]]

    def run(self, operation, *args):
        # Neither the command line (-s SERIAL) nor remote diagnostics belong on the console.
        result = subprocess.run([*self.command, operation, *args], capture_output=True, timeout=15)
        gpt.require(result.returncode == 0, f'ADB {operation} failed (exit {result.returncode})')
        return result.stdout

    def shell(self, command):
        return self.run('shell', command).decode().strip()

    def number(self, command):
        value = self.shell(command)
        gpt.require(re.fullmatch('[0-9]{1,20}', value), 'invalid numeric response from recovery')
        return int(value)

    def read(self, node, sector, lba, count):
        gpt.require(node in NODES, 'unexpected block device')
        data = self.run('exec-out', f'dd if=/dev/block/{node} bs={sector} skip={lba} count={count} 2>/dev/null')
        gpt.require(len(data) == sector * count, f'{node}: short or oversized GPT read at LBA {lba}')
        return data

    def hardware_serial(self):
        serial = self.shell('getprop ro.serialno') or self.shell('getprop ro.boot.serialno')
        gpt.require(re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', serial), 'missing or invalid hardware serial')
        return serial


def snapshot(adb, node):
    sector = adb.number(f'blockdev --getss /dev/block/{node}')
    size = adb.number(f'blockdev --getsize64 /dev/block/{node}')
    gpt.require(sector in (512, 4096) and size >= 3 * sector and size % sector == 0,
                f'{node}: unsupported disk geometry')
    total = size // sector
    blocks = gpt.header(adb.read(node, sector, 1, 1), sector, 1, total)['blocks']
    return load_table(adb.read(node, sector, 0, 2 + blocks), adb.read(node, sector, total - 1 - blocks, 1 + blocks),
                      sector, total)


def collect(adb, main):
    gpt.require(adb.shell('id -u') == '0', 'root recovery required')
    twrp = adb.shell('getprop ro.twrp.version')
    # E13: TWRP 3.7.1 on this phone also sets sys.boot_completed=1, so identify it by its own property.
    gpt.require(twrp, 'boot the TWRP recovery first')
    gpt.require(adb.shell('getprop ro.product.device') in ('Meizu21Note', 'm2468') or
                adb.shell('getprop ro.product.system.name') == 'twrp_m2468', 'unexpected recovery device')
    serial = adb.hardware_serial()
    nodes = adb.shell('for d in /dev/block/sd[a-z]; do [ -b "$d" ] && printf "%s\\n" "${d##*/}"; done').split()
    gpt.require(sorted(nodes) == list(NODES), 'expected exactly the six E6 disk nodes')
    paths = {n: adb.shell(f'readlink -f /sys/class/block/{n}/device') for n in NODES}
    luns = identify(paths)
    gpt.require(main in NODES and luns[main] == 0, '--main is not UFS LUN 0')
    raw = adb.shell('readlink -f /dev/block/bootdevice/by-name/userdata')
    gpt.require(re.fullmatch(f'/dev/block/{main}[1-9][0-9]{{0,3}}', raw), 'userdata is not on the main disk')
    part = pathlib.PurePosixPath(raw).name
    info = dict(serial=serial, kernel=adb.shell('uname -r'), twrp=twrp, model=adb.shell('getprop ro.product.model'),
                userdata_node=raw, userdata_start_512=adb.number(f'cat /sys/class/block/{part}/start'),
                userdata_bytes=adb.number(f'blockdev --getsize64 {raw}'))

    # Only the GPT regions are buffered, not the disks. Never publish a main disk from a failed scan.
    files = {}
    for node in NODES:
        table = snapshot(adb, node)
        disk = disk_info(node, paths[node], luns[node], table)
        files[f'disk-{node}.json'] = json_bytes(disk)
        files[f'gpt-{node}-primary.before'] = table.primary
        files[f'gpt-{node}-backup.before'] = table.backup
        if node == main:
            files['disk.json'] = json_bytes(dict(disk, **info))
            files['gpt-primary.before'] = table.primary
            files['gpt-backup.before'] = table.backup
        print(f'{node} (LUN {luns[node]}): sector {table.sector}, {table.total} LBAs, {len(table.entries)} partitions')
    gpt.require(adb.hardware_serial() == serial, 'device changed during capture')
    validate(files)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--adb', default='adb')
    parser.add_argument('--serial', help='required when several devices are connected')
    parser.add_argument('--main', default='sda', choices=NODES, help='expected disk for userdata (LUN 0)')
    parser.add_argument('--out', required=True, help='new private directory outside git')
    args = parser.parse_args()
    try:
        files = collect(ADB(args.adb, args.serial), args.main)
        save(args.out, files)
    except subprocess.TimeoutExpired:
        print('STOP: ADB timed out', file=sys.stderr)
        return 1
    except (subprocess.SubprocessError, OSError, UnicodeError, KeyError, TypeError):
        print('STOP: ADB, GPT decoding or local backup failed', file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1
    print('Verified both GPT copies on all six LUNs. Keep the backup private on this Mac.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
