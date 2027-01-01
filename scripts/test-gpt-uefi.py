#!/usr/bin/env python3
"""Offline MZ1, six-LU and preview tests. Synthetic regions only; no device or camera.

    python3 -I -B scripts/test-gpt-uefi.py -v
"""
import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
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
import gpt_backup  # noqa: E402
import gpt_uefi as uefi  # noqa: E402

SPLIT = runpy.run_path(str(HERE / 'gpt-split.py'))
SYNTH = runpy.run_path(str(HERE / 'test-gpt-split.py'))
fixture = SYNTH['fixture']
NAMES = (SYNTH['NAMES'], ['xbl_a', 'xbl_config_a'], ['xbl_b', 'xbl_config_b'], ['cdt', 'ddr'],
         ['boot_a', 'recovery_a', 'boot_b', 'recovery_b'], ['modemst1', 'modemst2', 'fsg', 'fsc'])
PRIVATE = 'SYNTHETIC_PRIVATE_ID'


def tables():
    return [fixture(names, sector=512 if i == 2 else 4096) for i, names in enumerate(NAMES)]


def container(tables):
    raw = bytearray(struct.pack('<8sII', b'MZGPT01\0', 6, 0))
    for i, table in enumerate(tables):
        raw.extend(struct.pack('<IIQII16s', i, table.sector, table.total, len(table.primary), len(table.backup),
                               uefi.LU_GUIDS[i]))
        raw.extend(table.primary)
        raw.extend(table.backup)
    return bytes(raw)


def frames(raw, packed=None):
    """Test encoder, not a QR image generator. Return lines as bytes without LF."""
    if packed is None:
        packed = bytearray()
        for run in re.findall(rb'\x00{1,128}|[^\x00]{1,128}', raw):
            packed.append((0 if run[0] else 128) + len(run) - 1)
            if run[0]:
                packed.extend(run)
    parts = [packed[i:i + 384] for i in range(0, len(packed), 384)]
    return [b'MZ1:%08X:%08X:%04X:%04X:%08X:%s' % (zlib.crc32(raw), len(raw), i, len(parts),
                                                    zlib.crc32(part), base64.b64encode(part))
            for i, part in enumerate(parts)]


def replace(line, index, value):
    fields = line.split(b':')
    fields[index] = value
    return b':'.join(fields)


class FrameTests(unittest.TestCase):
    def test_split_literal_and_limits(self):
        for raw, packed in [(bytes(383) + bytes(range(128)) + bytes(128),
                             b'\x80' * 383 + b'\x7f' + bytes(range(128)) + b'\xff'),
                            (bytes(385), b'\x80' * 385), (bytes(384 * 160), b'\x80' * (384 * 160)),
                            (bytes(512 * 1024), b'\xff' * 4096)]:
            lines = frames(raw, packed)
            self.assertTrue(uefi.decode_frames(lines[::-1] + lines) == raw)

    def test_bounds_truncation_and_crcs(self):
        valid = frames(bytes(1))[0]
        too_many = 384 * 160 + 1
        bad = [[], frames(bytes(1), b'\x00'), frames(bytes(1), b'\x81'), frames(bytes(2), b'\x80'),
               frames(bytes(1), b'\x80\x80'), frames(bytes(512 * 1024 + 1)), frames(bytes(too_many), b'\x80' * too_many)]
        for key, value in [(0, b'MZ2'), (1, b'00000000'), (2, b'00000000'), (2, b'0000001'), (3, b'0001'),
                           (3, b'000a'), (4, b'0000'), (4, b'00A1'), (5, b'00000000'), (6, b'gA'),
                           (6, b'gB=='), (6, b'gA==='), (6, b'gA== '), (6, b''), (6, b'\xff')]:
            bad.append([replace(valid, key, value)])
        for i, lines in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(ValueError):
                uefi.decode_frames(lines)

    def test_reject_late_mixed_conflicts_and_short_nonfinal_chunk(self):
        lines = frames(bytes(385), b'\x80' * 385)
        other = frames(bytes(385), b'\x80' * 384 + b'\x81')[-1]  # valid fragment CRC, same sequence
        short = replace(lines[-1], 3, b'0000')
        for bad in (lines[:-1], [short, lines[-1]], lines + [other], lines + frames(b'other'),
                    lines + [replace(lines[0], 2, b'00000182')], lines + [replace(lines[0], 4, b'0003')],
                    lines + [b''], lines + [lines[0] + b'A']):
            with self.subTest(), self.assertRaises(ValueError):
                uefi.decode_frames(bad)


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='uefi-gpt-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.dump, self.preview = self.root / PRIVATE, self.root / 'dump', self.root / 'preview'
        self.src.touch(mode=0o600)
        self.disks = tables()

    def cli(self, script, *args, success=True, spawn=None):
        output = io.StringIO()
        with (patch.object(sys, 'argv', ['test', *map(str, args)]),
              patch.object(subprocess, 'Popen', side_effect=spawn or AssertionError('unexpected child process')),
              redirect_stdout(output), redirect_stderr(output)):
            rc = script()
        text = output.getvalue()
        self.assertFalse(any(x in text for x in (PRIVATE, 'MZ1:', 'Traceback')))
        self.assertFalse(re.search(r'(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', text))
        self.assertEqual(rc, 0 if success else 1)
        return text

    def capture(self, raw=None, success=True):
        lines = frames(container(self.disks) if raw is None else raw)
        self.src.write_bytes(b'\r\n'.join(lines[::-1] + [lines[0]]))
        return self.cli(uefi.main, '--frames', self.src, '--out', self.dump, success=success)

    def plan(self, success=True):
        return self.cli(SPLIT['main'], 'plan', '--dump', self.dump, '--out', self.preview, '--size-gib', '1',
                        success=success)

    def rehash(self):
        files = {n: (self.dump / n).read_bytes() for n in uefi.DUMP_FILES}
        (self.dump / 'SHA256SUMS').write_bytes(gpt_backup.checksums(files))

    def test_round_trip_and_redacted_preview(self):
        self.disks[0] = fixture([PRIVATE, *NAMES[0]])
        self.capture()
        self.assertEqual(len(uefi.DUMP_FILES), 13)
        self.assertEqual({p.name for p in self.dump.iterdir()}, {*uefi.DUMP_FILES, 'SHA256SUMS'})
        for i, (p, b) in enumerate(uefi.PAIRS):
            self.assertTrue((self.dump / p).read_bytes() == self.disks[i].primary)
            self.assertTrue((self.dump / b).read_bytes() == self.disks[i].backup)
        for loader in (uefi.load_dump, SPLIT['load_dump']):
            disk, table = loader(self.dump)
            self.assertEqual((disk['node'], disk['lun'], disk['source']), ('UFS-LU0', 0, 'uefi'))
            self.assertTrue(isinstance(table, gpt_backup.gpt.GPT) and table.primary == self.disks[0].primary)
            self.assertTrue({'serial', 'sys_device', 'userdata_node'}.isdisjoint(disk))
        info = json.loads((self.dump / 'uefi-snapshot.json').read_bytes())
        self.assertEqual(info['luns'][2]['sector'], 512)
        self.assertEqual(info['container_crc32'], zlib.crc32(container(self.disks)))
        self.assertIn('UFS-LU0', self.cli(SPLIT['main'], 'show', '--dump', self.dump))
        self.assertIn('Preview only', self.plan())
        shown = self.cli(SPLIT['main'], 'show', '--plan', self.preview)
        self.assertIn('UFS-LU0', shown)
        self.assertIn('unixnu', shown)
        self.assertEqual({p.name for p in self.preview.iterdir()}, {*SPLIT['PREVIEW_FILES'], 'SHA256SUMS'})
        for path in (self.dump, self.preview):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
            for p in path.iterdir():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
            for line in (path / 'SHA256SUMS').read_text().splitlines():
                digest, name = line.split('  ')
                self.assertTrue(hashlib.sha256((path / name).read_bytes()).hexdigest() == digest)
        self.capture(success=False)
        self.plan(False)

    def test_preview_accepts_only_the_main_uefi_label(self):
        self.disks[0] = fixture(NAMES[0], sector=512, total=4_000_000)
        self.capture()
        self.plan()
        self.assertIn('sector 512', self.cli(SPLIT['main'], 'show', '--plan', self.preview))
        path = self.preview / 'plan.json'
        plan = json.loads(path.read_bytes())
        for label, lun in [('UFS-LU1', 0), ('UFS-LU0', 1), ('UFS-LU0', False), (PRIVATE, 0)]:
            for stage in ('before', 'after'):
                plan[stage]['disk'] = dict(node=label, lun=lun)
            path.write_bytes(gpt_backup.json_bytes(plan))
            files = {n: (self.preview / n).read_bytes() for n in SPLIT['PREVIEW_FILES']}
            (self.preview / 'SHA256SUMS').write_bytes(gpt_backup.checksums(files))
            self.cli(SPLIT['main'], 'show', '--plan', self.preview, success=False)

    def test_bad_container_never_publishes(self):
        raw = container(self.disks)
        for i, data in enumerate((raw[:15], raw[:30], raw[:-1], raw + b'\0', raw[:7] + b'\\x00' + raw[8:])):
            with self.subTest(i=i):
                self.capture(data, False)
                self.assertFalse(self.dump.exists())
        for pos, value in [(7, b'!'), (8, b'\x05'), (12, b'\x01'), (16, b'\x01'), (20, struct.pack('<I', 2048)),
                           (24, struct.pack('<Q', self.disks[0].total - 1)), (32, b'\xff' * 4), (36, bytes(4)),
                           (40, uefi.LU_GUIDS[1]), (40, uuid.UUID(bytes_le=uefi.LU_GUIDS[0]).bytes),
                           (56 + 510, b'!'), (len(raw) - 4096, b'!')]:
            with self.subTest(offset=pos):
                self.capture(raw[:pos] + value + raw[pos + len(value):], False)
                self.assertFalse(self.dump.exists())

    def test_e6_and_unixnu_across_all_luns(self):
        for lun, required in enumerate(uefi.ANCHORS):
            for name in required:
                disks = self.disks.copy()
                disks[lun] = fixture([x for x in NAMES[lun] if x != name] + ['other'])
                with self.subTest(lun=lun, name=name):
                    self.capture(container(disks), False)
        for lun, extra in [(4, ['userdata']), (5, ['xbl_b']), (0, ['metadata']), (3, ['unixnu']), (2, ['UnIxNu']),
                           (0, ['unixnu', 'unixnu']), (0, ['unixnu', 'UNIXNU']), (0, ['UnixNu'])]:
            disks = self.disks.copy()
            disks[lun] = fixture(NAMES[lun] + extra)
            with self.subTest(lun=lun):
                self.capture(container(disks), False)
        self.assertFalse(self.dump.exists())
        self.disks[0] = fixture(NAMES[0] + ['unixnu'])
        self.capture()
        self.assertIn('already exists', self.plan(False))
        self.assertFalse(self.preview.exists())

    def test_rehashed_foreign_or_damaged_last_lu(self):
        self.capture()
        p, b = (self.dump / n for n in uefi.PAIRS[5])
        for extra, reason in [(['UNIXNU'], 'unixnu'), (['metadata'], 'E6'), ([], 'digest')]:
            foreign = fixture(NAMES[5] + extra)
            p.write_bytes(foreign.primary)
            b.write_bytes(foreign.backup)
            self.rehash()
            self.assertIn(reason, self.plan(False))
        b.write_bytes(bytes([foreign.backup[0] ^ 1]) + foreign.backup[1:])
        self.rehash()
        self.assertIn('CRC', self.plan(False))
        self.assertFalse(self.preview.exists())

    def test_rehashed_metadata_and_mixed_sources(self):
        self.capture()
        marker = self.dump / uefi.SNAPSHOT
        good = marker.read_bytes()
        for bad in (good.replace(b'"lun": 0', b'"lun": false'), good.replace(b'"uefi"', b'"adb"'),
                    good.replace(b'"sector": 512', b'"sector": 4096'), good.replace(b'"vendor_guid"', b'"other"'),
                    good.replace(b'{', b'{"source":"uefi",', 1), PRIVATE.encode()):
            marker.write_bytes(bad)
            self.rehash()
            self.plan(False)
        marker.write_bytes(good)
        self.rehash()
        (self.dump / 'disk.json').touch(mode=0o600)
        self.plan(False)
        marker.unlink()
        self.plan(False)
        self.assertFalse(self.preview.exists())

    def test_missing_manifest_and_unsafe_files(self):
        self.capture()
        manifest = self.dump / 'SHA256SUMS'
        manifest.write_bytes(b'')
        self.plan(False)
        self.rehash()
        region = self.dump / uefi.PAIRS[0][0]
        region.chmod(0o644)
        self.plan(False)
        region.chmod(0o600)
        parked = self.root / 'copy'
        region.rename(parked)
        region.symlink_to(parked)
        self.plan(False)
        self.assertFalse(self.preview.exists())

    def test_input_privacy_overflow_and_interrupt(self):
        self.src.chmod(0o644)
        self.capture(success=False)
        self.src.chmod(0o600)
        link = self.root / 'link'
        link.symlink_to(self.src)
        self.cli(uefi.main, '--frames', link, '--out', self.dump, success=False)
        with self.src.open('ab') as stream:
            stream.write(b'\n' + b'X' * 1000000)
        self.cli(uefi.main, '--frames', self.src, '--out', self.dump, success=False)
        self.assertFalse(self.dump.exists())
        original = Path.open

        def interrupted(path, mode='r', *args, **kwargs):
            if path.name == uefi.PAIRS[5][1] and mode == 'xb':
                raise OSError(PRIVATE)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', interrupted):
            self.capture(success=False)
        self.assertFalse((self.dump / 'SHA256SUMS').exists())
        self.plan(False)

    def test_private_pipe_requires_clean_scanner_exit(self):
        # Stand in for Vision with a private synthetic stream, not a real recording.
        self.src.write_bytes(b'\n'.join(frames(container(self.disks))) + b'\n')
        popen = subprocess.Popen

        def fake_scanner(args, **kw):
            self.assertEqual(args[:5], ['/usr/bin/xcrun', '--sdk', 'macosx', 'swift', str(HERE / 'gpt-qr.swift')])
            fd = int(args[-1])
            self.assertTrue(fd > 2 and stat.S_ISFIFO(os.fstat(fd).st_mode))
            self.assertEqual(kw['pass_fds'], (fd,))
            self.assertTrue(all(kw[key] == subprocess.DEVNULL for key in ('stdin', 'stdout', 'stderr')))
            code = ('import os,sys; data=open(sys.argv[1], "rb").read(); '
                    'os.write(int(sys.argv[2]), data); sys.exit(int(sys.argv[3]))')
            return popen([sys.executable, '-I', '-B', '-c', code, *args[-2:], str(status)], **kw)

        for status in (1, 0):
            self.cli(uefi.main, '--video', self.src, '--out', self.dump, success=status == 0, spawn=fake_scanner)
            self.assertEqual(self.dump.exists(), status == 0)


if __name__ == '__main__':
    unittest.main()
