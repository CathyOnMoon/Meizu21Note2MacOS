#!/usr/bin/env python3
"""Read the GPT of every UFS LUN of the phone through root ADB in a recovery and save both header copies on the Mac.

Read-only on the phone: blockdev --getss / --getsize64 and dd reads of the GPT regions (protective MBR, header and
entries of each copy) of every /dev/block/sd? disk. Nothing is mounted or written. The output directory is created with
mode 700 and holds, for every disk, disk-<node>.json, gpt-<node>-primary.before and gpt-<node>-backup.before, and for the
main disk (LUN 0, the one that holds userdata) also the three files scripts/gpt-split.py reads:

    disk.json   node, LUN, sector size, total bytes, hardware serial, kernel, TWRP version
    gpt-primary.before, gpt-backup.before

    python3 scripts/gpt-dump.py --main sda --out out/gpt-dump      (phone in TWRP, root ADB; add --serial with several devices)

The hardware serial goes into disk.json because the recovery bundle checks the device with it; the directory stays on
the owner's machine. UniXNU's gpt.py (sibling checkout) validates what was read: header CRCs, primary and backup agree,
entry CRC, no overlaps.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

DEVICE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVICE.parent / 'UniXNU' / 'scripts' / 'dual_sys'))
import gpt  # noqa: E402

GIB = 1 << 30


class ADB:
    def __init__(self, executable, serial=None):
        self.executable = executable
        result = subprocess.run([executable, 'devices'], check=True, capture_output=True, text=True)
        rows = [line.split() for line in result.stdout.splitlines()[1:] if line.strip()]
        devices = [(r[0], r[1]) for r in rows if len(r) >= 2]
        if serial:
            gpt.require((serial, 'recovery') in devices or (serial, 'device') in devices,
                        'selected device is absent, offline or unauthorized')
        else:
            gpt.require(len(devices) == 1 and devices[0][1] in ('device', 'recovery'),
                        'connect exactly one authorized device, or use --serial')
            serial = devices[0][0]
        gpt.require(re.fullmatch(r'[A-Za-z0-9_.:-]+', serial), 'unsupported ADB serial')
        self.serial = serial

    def shell(self, command):
        return subprocess.run([self.executable, '-s', self.serial, 'shell', command], check=True,
                              capture_output=True, text=True).stdout.strip()

    def read(self, path, sector, lba, count):
        result = subprocess.run([self.executable, '-s', self.serial, 'exec-out',
                                 f'dd if={path} bs={sector} skip={lba} count={count} 2>/dev/null'], capture_output=True)
        gpt.require(len(result.stdout) == sector * count, f'short read from {path} at LBA {lba}')
        return result.stdout


def snapshot(adb, node, sector, total):
    """Both GPT regions of a disk, read sector by sector through adb."""
    def read(lba, count):
        return adb.read(node, sector, lba, count)
    h = gpt.header(read(1, 1), sector, 1, total)
    primary = read(0, 2 + h['blocks'])
    backup = read(total - 1 - h['blocks'], 1 + h['blocks'])
    return gpt.GPT(primary, backup, sector, total), primary, backup


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--adb', default='adb')
    parser.add_argument('--serial', help='required when several devices are connected')
    parser.add_argument('--main', default='sda', help='the disk that holds userdata (LUN 0)')
    parser.add_argument('--out', required=True, help='new directory for the dump')
    args = parser.parse_args()
    try:
        adb = ADB(args.adb, args.serial)
        gpt.require(adb.shell('id -u') == '0', 'ADB must run as root: boot the recovery first')
        twrp = adb.shell('getprop ro.twrp.version')
        gpt.require(twrp and adb.shell('getprop sys.boot_completed') != '1', 'boot the TWRP recovery first')
        gpt.require(re.fullmatch(r'sd[a-z]', args.main), '--main must be a disk name such as sda')
        nodes = adb.shell('for d in /dev/block/sd[a-z]; do [ -b "$d" ] && echo "${d##*/}"; done').split()
        gpt.require(args.main in nodes, f'{args.main} not found; disks: {nodes}')
        serial = adb.shell('getprop ro.serialno') or adb.shell('getprop ro.boot.serialno')
        gpt.require(bool(serial), 'the recovery did not report a hardware serial')
        out = pathlib.Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=False)
        os.chmod(out, 0o700)
        for node in nodes:
            path = '/dev/block/' + node
            sector = int(adb.shell(f'blockdev --getss {path}'))
            total_bytes = int(adb.shell(f'blockdev --getsize64 {path}'))
            gpt.require(sector in (512, 4096) and total_bytes > 0 and total_bytes % sector == 0,
                        f'{node}: unsupported geometry {sector}/{total_bytes}')
            geometry, primary, backup = snapshot(adb, path, sector, total_bytes // sector)
            lun = ord(node[2]) - ord('a')
            info = dict(node=path, disk=node, lun=lun, sector=sector, total_bytes=total_bytes,
                        total_lba=total_bytes // sector, entries=[
                            dict(index=e['index'], name=e['name'], first_lba=e['start'], last_lba=e['end'],
                                 bytes=(e['end'] - e['start'] + 1) * sector, guid=e['guid'], attributes=e['flags'])
                            for e in geometry.entries])
            (out / f'disk-{node}.json').write_text(json.dumps(info, indent=2) + '\n', encoding='utf-8')
            (out / f'gpt-{node}-primary.before').write_bytes(primary)
            (out / f'gpt-{node}-backup.before').write_bytes(backup)
            print(f'{path} (LUN {lun}): sector {sector}, {total_bytes / GIB:.2f} GiB, {len(geometry.entries)} partitions')
            for e in geometry.entries:
                print(f"  {e['index']:3d} {e['name']:22s} {e['start']:12d} .. {e['end']:12d}  {(e['end'] - e['start'] + 1) * sector / GIB:10.4f} GiB")
            if node == args.main:
                (out / 'disk.json').write_text(json.dumps(dict(info, serial=serial, kernel=adb.shell('uname -r'), twrp=twrp,
                                                                model=adb.shell('getprop ro.product.model')), indent=2) + '\n',
                                               encoding='utf-8')
                (out / 'gpt-primary.before').write_bytes(primary)
                (out / 'gpt-backup.before').write_bytes(backup)
        print(f'Dump written to {out}; keep it on this machine (it holds the hardware serial).')
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError) as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
