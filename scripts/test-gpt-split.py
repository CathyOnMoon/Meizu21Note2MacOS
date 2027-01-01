#!/usr/bin/env python3
"""Offline end-to-end checks for gpt-dump.py and gpt-split.py. No real device, ADB or writer.

    python3 -I scripts/test-gpt-split.py -v

Like UniXNU's dual_sys/test_dual_sys.py, keep only the GPT regions in memory, not a multi-GiB disk.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gpt_backup import DUMP_FILES, LAST_PARTI, NODES, gpt, load_table  # noqa: E402

DUMP = runpy.run_path(str(HERE / 'gpt-dump.py'))['main']
SPLIT = runpy.run_path(str(HERE / 'gpt-split.py'))['main']
SERIAL = 'SYNTHETIC_PRIVATE_ID'
NAMES = ['ssd', 'persist', 'misc', 'keystore', 'frp', 'private', 'param', 'rstinfo', 'reserved', 'camera', 'display',
         'erf_a', 'erf_b', 'logo_a', 'logo_b', 'proinfo', 'ftest', 'super', 'vbmeta_system_a', 'vbmeta_system_b',
         'metadata', 'rawdump', 'userdata']


def fixture(names, sector=4096, total=2_000_000, marker=False):
    """A valid six-copy-style GPT; with marker, the vendor last_parti slot follows the last partition (E13)."""
    count = 128
    blocks = count * 128 // sector
    table = bytearray(blocks * sector)
    align = (1 << 20) // sector
    last = total - 2 - blocks
    free = align if marker else 0
    for i, name in enumerate(names):
        first = (i + 1) * align
        end = last - free if i == len(names) - 1 else first + align - 1
        offset = i * 128
        struct.pack_into('<16s16sQQQ', table, offset, uuid.uuid4().bytes_le, uuid.uuid4().bytes_le, first, end, 1 << 60)
        table[offset + 56:offset + 56 + 2 * len(name)] = name.encode('utf-16-le')
    if marker:  # No type GUID, a unique GUID, the free space, bit 60: exactly what the phone's vendor tool left.
        offset = len(names) * 128
        struct.pack_into('<16s16sQQQ', table, offset, bytes(16), uuid.uuid4().bytes_le, last - free + 1, last, 1 << 60)
        table[offset + 56:offset + 56 + 2 * len(LAST_PARTI)] = LAST_PARTI.encode('utf-16-le')
    guid = uuid.uuid4().bytes_le

    def header(here, other, entries):
        data = bytearray(sector)
        struct.pack_into('<8sIIIIQQQQ16sQIII', data, 0, b'EFI PART', 0x10000, 92, 0, 0, here, other,
                         2 + blocks, last, guid, entries, count, 128, zlib.crc32(table))
        struct.pack_into('<I', data, 16, zlib.crc32(data[:92]))
        return data

    mbr = bytearray(sector)
    mbr[450] = 0xee
    struct.pack_into('<II', mbr, 454, 1, min(total - 1, 0xffffffff))
    mbr[510:512] = b'\x55\xaa'
    primary, backup = bytes(mbr + header(1, total - 1, 2) + table), bytes(table + header(total - 1, 1, total - 1 - blocks))
    # UniXNU's gpt.GPT refuses the marker itself; the project loader accepts it.
    return load_table(primary, backup, sector, total) if marker else gpt.GPT(primary, backup, sector, total)


def refreshed(primary, backup, sector):
    """Same edit in both entry arrays, with both header and table CRCs made consistent again."""
    count = struct.unpack_from('<I', primary, sector + 80)[0]
    struct.pack_into('<I', primary, sector + 88, zlib.crc32(primary[2 * sector:2 * sector + count * 128]))
    struct.pack_into('<I', backup, len(backup) - sector + 88, zlib.crc32(backup[:count * 128]))
    for region, at in ((primary, sector), (backup, len(backup) - sector)):
        struct.pack_into('<I', region, at + 16, 0)
        struct.pack_into('<I', region, at + 16, zlib.crc32(region[at:at + 92]))
    return bytes(primary), bytes(backup)


class Recovery:
    """Strict allowlist: any unrecognized shell command or read outside a GPT region fails the test."""
    def __init__(self):
        # The real phone: no marker on LUN 0, the vendor marker on the other five.
        self.disks = {n: fixture(NAMES if n == 'sda' else [f'test_{n}'], 512 if n == 'sdc' else 4096, marker=n != 'sda')
                      for n in NODES}
        self.nodes = list(reversed(NODES))
        self.fault = None
        # TWRP 3.7.1 on the phone sets sys.boot_completed=1 as well (E13).
        self.shell = {'id -u': '0', 'getprop ro.twrp.version': 'test', 'getprop sys.boot_completed': '1',
                      'getprop ro.product.device': 'm2468', 'getprop ro.product.model': 'test', 'uname -r': 'test',
                      'getprop ro.serialno': SERIAL,
                      'readlink -f /dev/block/bootdevice/by-name/userdata': '/dev/block/sda23'}
        # Invert two non-main LUNs to catch implementations that infer the LUN from the letter.
        for node, lun in zip(NODES, (0, 2, 1, 3, 4, 5)):
            self.shell[f'readlink -f /sys/class/block/{node}/device'] = (
                f'/sys/devices/platform/soc/1d84000.ufshc/host0/target0:0:0/0:0:0:{lun}')
            disk = self.disks[node]
            self.shell[f'blockdev --getss /dev/block/{node}'] = str(disk.sector)
            self.shell[f'blockdev --getsize64 /dev/block/{node}'] = str(disk.total * disk.sector)
        user = self.disks['sda'].entries[-1]
        self.shell['cat /sys/class/block/sda23/start'] = str(user['start'] * 8)
        self.shell['blockdev --getsize64 /dev/block/sda23'] = str((user['end'] - user['start'] + 1) * 4096)

    def __call__(self, argv, **kwargs):
        assert argv[0] == 'mock-only' and kwargs['capture_output'] and kwargs['timeout'] > 0
        rc = 0
        if argv[1:] == ['devices']:
            data = f'List of devices attached\n{SERIAL}\trecovery\n'.encode()
        else:
            assert argv[1:3] == ['-s', SERIAL] and len(argv) == 5
            operation, cmd = argv[3:]
            if operation == 'shell':
                if cmd == 'for d in /dev/block/sd[a-z]; do [ -b "$d" ] && printf "%s\\n" "${d##*/}"; done':
                    data = '\n'.join(self.nodes).encode()
                else:
                    assert cmd in self.shell, 'unexpected shell command'
                    data = self.shell[cmd].encode()
            else:
                assert operation == 'exec-out'
                match = re.fullmatch(r'dd if=/dev/block/(sd[a-f]) bs=(\d+) skip=(\d+) count=(\d+) 2>/dev/null', cmd)
                assert match, 'not a read-only dd'
                node = match[1]
                disk = self.disks[node]
                sector, start, count = map(int, match.groups()[1:])
                assert sector == disk.sector
                regions = {(1, 1): disk.primary[sector:2 * sector], (0, 2 + disk.h['blocks']): disk.primary,
                           (disk.total - 1 - disk.h['blocks'], 1 + disk.h['blocks']): disk.backup}
                assert (start, count) in regions, 'outside GPT regions'
                data = regions[start, count]
                if node == 'sdf' and start > 1:
                    if self.fault == 'short':
                        data = data[:-1]
                    elif self.fault == 'exit':
                        rc = 1  # Even a full-length reply is invalid on a transport failure.
                    elif self.fault == 'timeout':
                        raise subprocess.TimeoutExpired(argv, 15)
                    elif self.fault == 'corrupt':
                        data = bytes([data[0] ^ 1]) + data[1:]
        return subprocess.CompletedProcess(argv, rc, data, SERIAL.encode())


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='gpt-test-')
        self.addCleanup(tmp.cleanup)
        self.dump = Path(tmp.name) / 'dump'
        self.preview = Path(tmp.name) / 'preview'
        self.adb = Recovery()

    def cli(self, script, *args, success=True):
        output = io.StringIO()
        runner = self.adb if script is DUMP else AssertionError('offline preview spawned a process')
        with (patch.object(sys, 'argv', ['test', *map(str, args)]),
              patch.object(subprocess, 'run', side_effect=runner), redirect_stdout(output), redirect_stderr(output)):
            rc = script()
        text = output.getvalue()
        self.assertNotIn(SERIAL, text)
        self.assertEqual(rc, 0 if success else 1, text)
        return text

    def capture(self, success=True):
        return self.cli(DUMP, '--adb', 'mock-only', '--out', self.dump, success=success)

    def plan(self, success=True):
        return self.cli(SPLIT, 'plan', '--dump', self.dump, '--size-gib', '1', '--out', self.preview, success=success)

    def test_six_luns_to_private_preview(self):
        self.capture()
        self.assertEqual({p.name for p in self.dump.iterdir()}, set(DUMP_FILES) | {'SHA256SUMS'})
        self.assertEqual(json.loads((self.dump / 'disk-sdb.json').read_text())['lun'], 2)
        self.assertEqual(json.loads((self.dump / 'disk-sdc.json').read_text())['sector'], 512)
        self.assertIn('userdata', self.cli(SPLIT, 'show', '--dump', self.dump))
        self.assertIn('Preview only', self.plan())
        self.assertIn('unixnu', self.cli(SPLIT, 'show', '--plan', self.preview))
        for path in (self.dump, self.preview):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
            for line in (path / 'SHA256SUMS').read_text().splitlines():
                digest, name = line.split('  ')
                self.assertEqual(stat.S_IMODE((path / name).stat().st_mode), 0o600)
                self.assertEqual(hashlib.sha256((path / name).read_bytes()).hexdigest(), digest)
        self.assertFalse((self.preview / 'plan.env').exists())
        self.assertFalse((self.preview / 'gpt-write.sh').exists())
        report = (self.preview / 'plan.json').read_text()
        self.assertNotIn(SERIAL, report)
        self.assertTrue(json.loads(report)['preview_only'])

    def test_two_changes_and_interrupted_copy(self):
        self.capture()
        self.plan()
        old = self.adb.disks['sda']
        primary = (self.preview / 'gpt-primary.after').read_bytes()
        backup = (self.preview / 'gpt-backup.after').read_bytes()
        new = gpt.GPT(primary, backup, old.sector, old.total)
        self.assertEqual([e['name'] for e in new.entries], NAMES + ['unixnu'])
        user, unixnu = new.entries[-2:]
        offset = (user['index'] - 1) * 128
        self.assertEqual(old.table[:offset + 40], new.table[:offset + 40])
        self.assertEqual(old.table[offset + 48:offset + 128], new.table[offset + 48:offset + 128])
        self.assertEqual(old.table[offset + 256:], new.table[offset + 256:])
        self.assertEqual(primary[:old.sector], old.primary[:old.sector])
        self.assertEqual(user['end'] + 1, unixnu['start'])
        self.assertEqual((unixnu['end'] - unixnu['start'] + 1) * old.sector, 1 << 30)
        self.assertEqual(unixnu['start'] * old.sector % (1 << 20), 0)
        self.assertIn(old.entries[-1]['end'] - unixnu['end'], range((1 << 20) // old.sector))
        with self.assertRaisesRegex(ValueError, 'disagree'):
            gpt.GPT(old.primary, backup, old.sector, old.total)
        self.assertEqual((self.preview / 'gpt-primary.before').read_bytes(), old.primary)
        self.assertEqual((self.preview / 'gpt-backup.before').read_bytes(), old.backup)

    def test_invalid_disk_list(self):
        for nodes in (NODES[:-1], NODES + ('sdg',), NODES[:-1] + ('sda',), NODES[:-1] + ('sdf;' + SERIAL,)):
            with self.subTest():
                self.adb.nodes = nodes
                self.capture(False)
                self.assertFalse(self.dump.exists())

    def test_wrong_recovery_or_disk(self):
        device = 'readlink -f /sys/class/block/sda/device'
        for cmd, value in [('id -u', '2000'), ('getprop ro.twrp.version', ''),
                           (device, self.adb.shell[device].replace('1d84000.ufshc', 'usb1')),
                           (device, self.adb.shell[device][:-1] + '1'),
                           ('readlink -f /dev/block/bootdevice/by-name/userdata', '/dev/block/sdf23'),
                           ('cat /sys/class/block/sda23/start', '4'), ('blockdev --getsize64 /dev/block/sda23', '0'),
                           ('blockdev --getss /dev/block/sdf', SERIAL)]:
            with self.subTest(cmd=cmd), patch.dict(self.adb.shell, {cmd: value}):
                self.capture(False)
                self.assertFalse(self.dump.exists())

    def test_wrong_target_or_main_letter(self):
        a, b = (f'readlink -f /sys/class/block/{node}/device' for node in ('sda', 'sdb'))
        other = self.adb.shell[a].replace('host0/target0:0:0/0:', 'host1/target1:0:0/1:')
        with patch.dict(self.adb.shell, {a: other}):
            self.assertIn('target', self.capture(False))
        with patch.dict(self.adb.shell, {a: self.adb.shell[b], b: self.adb.shell[a]}):
            self.assertIn('LUN 0', self.capture(False))
        self.assertFalse(self.dump.exists())

    def test_foreign_unixnu_partition_is_ambiguous(self):
        for name in ('unixnu', 'UnixNU'):
            with self.subTest(name=name):
                self.adb.disks['sdf'] = fixture(['test_sdf', name])
                self.assertIn('ambiguous unixnu', self.capture(False))
                self.assertFalse(self.dump.exists())

    def test_last_lun_failure_never_publishes(self):
        for fault in ('short', 'exit', 'timeout', 'corrupt'):
            with self.subTest(fault=fault):
                self.adb.fault = fault
                self.assertIn('STOP:', self.capture(False))
                self.assertFalse(self.dump.exists())

    def test_missing_or_damaged_files(self):
        self.capture()
        for name in ('SHA256SUMS', 'disk-sdf.json', 'gpt-sdb-backup.before', 'gpt-primary.before'):
            with self.subTest(name=name):
                path = self.dump / name
                data = path.read_bytes()
                path.unlink()
                self.plan(False)
                path.write_bytes(data[:-1])
                self.plan(False)
                path.write_bytes(data)
                self.assertFalse(self.preview.exists())

    def test_host_write_interrupted_before_manifest(self):
        original = Path.open

        def interrupted(path, mode='r', *args, **kwargs):
            if path.name == 'gpt-sdf-backup.before' and mode == 'xb':
                raise OSError(SERIAL)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', interrupted):
            self.capture(False)
        self.assertFalse((self.dump / 'SHA256SUMS').exists())
        self.plan(False)
        self.assertFalse(self.preview.exists())

    def test_symlink_even_with_same_bytes(self):
        self.capture()
        path = self.dump / 'gpt-sda-primary.before'
        path.unlink()
        path.symlink_to('gpt-primary.before')
        self.assertIn('unsafe', self.plan(False))
        self.assertFalse(self.preview.exists())

    def rehash(self):
        sums = ''.join(f'{hashlib.sha256((self.dump / n).read_bytes()).hexdigest()}  {n}\n' for n in sorted(DUMP_FILES))
        (self.dump / 'SHA256SUMS').write_text(sums)

    def test_rehashed_non_main_copy_still_needs_valid_gpt(self):
        self.capture()
        path = self.dump / 'gpt-sdf-backup.before'
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        self.rehash()
        self.assertIn('CRC', self.plan(False))
        self.assertFalse(self.preview.exists())

    def test_rehashed_valid_main_from_another_disk(self):
        self.capture()
        other = fixture(NAMES)
        (self.dump / 'gpt-primary.before').write_bytes(other.primary)
        (self.dump / 'gpt-backup.before').write_bytes(other.backup)
        self.rehash()
        self.assertIn('LUN 0', self.plan(False))
        self.assertFalse(self.preview.exists())

    def test_never_overwrites(self):
        self.capture()
        before = (self.dump / 'SHA256SUMS').read_bytes()
        self.capture(False)
        self.assertEqual((self.dump / 'SHA256SUMS').read_bytes(), before)
        self.plan()
        self.plan(False)

    def test_vendor_last_parti_marker(self):
        disk = self.adb.disks['sde']
        with self.assertRaisesRegex(ValueError, 'nonzero unused GPT entry'):
            gpt.GPT(disk.primary, disk.backup, disk.sector, disk.total)
        table = load_table(disk.primary, disk.backup, disk.sector, disk.total)
        self.assertIsInstance(table, gpt.GPT)
        self.assertEqual([e['name'] for e in table.entries], ['test_sde'])
        slot = table.table[len(table.entries) * 128:]
        self.assertEqual(slot[:16], bytes(16))
        self.assertEqual(slot[56:56 + 2 * len(LAST_PARTI)].decode('utf-16-le'), LAST_PARTI)
        self.capture()
        self.assertNotIn(LAST_PARTI, self.cli(SPLIT, 'show', '--dump', self.dump))
        self.assertIn('Preview only', self.plan())

    def test_other_unused_content_is_rejected(self):
        disk = self.adb.disks['sde']
        sector, total = disk.sector, disk.total
        marker_at = 2 * sector + len(disk.entries) * 128
        for kind in ('name', 'range', 'blank_name', 'partial_zero'):
            with self.subTest(kind=kind):
                primary, backup = bytearray(disk.primary), bytearray(disk.backup)
                for entry in (primary, marker_at), (backup, marker_at - 2 * sector):
                    region, at = entry
                    if kind == 'name':
                        region[at + 56:at + 56 + 20] = b'last_partx'.decode().encode('utf-16-le')
                    elif kind == 'range':
                        struct.pack_into('<Q', region, at + 40, total - 1)
                    elif kind == 'blank_name':
                        region[at + 56:at + 128] = bytes(72)
                    else:  # Still no type GUID: an unused slot that is merely not zero.
                        region[at + 128 + 16] = 1
                with self.assertRaisesRegex(ValueError, 'nonzero unused GPT entry'):
                    load_table(*refreshed(primary, backup, sector), sector, total)


if __name__ == '__main__':
    unittest.main()
