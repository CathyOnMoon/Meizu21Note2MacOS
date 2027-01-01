#!/usr/bin/env python3
"""In-memory tests for check-gpt-root.py. No build artifacts, device, snapshots or temporary files."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid

spec = importlib.util.spec_from_file_location('check_root', Path(__file__).with_name('check-gpt-root.py'))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

MIB, GIB = 1 << 20, 1 << 30
PRIVATE = 'IGNORED_PRIVATE_VALUE'
LINUX = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4').bytes_le


def seal(image, report):
    image[4064:4096] = hashlib.sha256(image[:4064]).digest()
    report['manifest_sha256'] = hashlib.sha256(image[:4096]).hexdigest()
    report['image_sha256'] = hashlib.sha256(image).hexdigest()


def fixture():
    image = bytearray(5 * MIB)
    struct.pack_into('<8sIIQ', image, 0, b'SHNGROOT', 1, 3, len(image))
    report = dict(image_bytes=len(image), userdata_bytes=124 * GIB, source='local', hardware_tested=False,
                  windows=[], objects=[], flash_command=f'fastboot flash userdata {check.BUILD / "userdata-root.img"}')
    pins = {}
    for i, (name, start, size) in enumerate((('OS', MIB, MIB + 512), ('SystemOS', 3 * MIB, 512), ('App', 4 * MIB, 1536))):
        data = bytes([i + 1]) * size
        image[start:start + size] = data
        digest = hashlib.sha256(data).digest()
        pins[name] = digest.hex()
        struct.pack_into('<32sQQII32s40s', image, 24 + i * 128, name.encode(), start, size, 512, 1, digest, bytes(40))
        report['windows'].append(dict(name=name, offset=start, size=size, sha256=digest.hex()))
    seal(image, report)
    return image, report, pins


class Sequential:
    """No seek, no unbounded reads, no raw file access."""
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n):
        if not 0 < n <= MIB:
            raise AssertionError('unbounded read')
        chunk = self.data[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.image, self.report, self.pins = fixture()

    def verify(self, raw=None, report=None):
        self.stream = Sequential(self.image if raw is None else raw)
        return check.verify(self.stream, len(self.image), json.dumps(self.report).encode() if report is None else report,
                            self.pins, None, False)

    def test_one_pass_and_no_target(self):
        result = self.verify()
        self.assertEqual(self.stream.pos, len(self.image))
        self.assertEqual(result.image_hash, self.report['image_sha256'])
        self.assertNotIn(PRIVATE, repr(result))
        output = io.StringIO()
        with (patch.object(check, 'check_files', return_value=result), patch.object(check, 'snapshot') as reader,
              redirect_stdout(output), redirect_stderr(output)):
            self.assertEqual(check.main([]), 0)
            reader.assert_not_called()
        text = output.getvalue()
        for label in ('CONTENT PASS', 'TARGET NOT READY', 'never authorizes', 'GEOMETRY UNVERIFIED',
                      '124 GiB', 'Candidate 64 GiB', 'Candidate 256 GiB'):
            self.assertIn(label, text)
        self.assertEqual(text.count('PASS'), 1)
        self.assertNotIn(PRIVATE, text)

    def test_profile_pins_and_order(self):
        rows = [dict(name='OS', component='OS'), dict(name='SystemOS', component='Cryptex1,SystemOS'),
                dict(name='App', component='Cryptex1,AppOS')]
        root = {k.lower() + '_image_sha256': v for k, v in self.pins.items()}
        root['os_volume_uuid'] = 'synthetic'
        profile = dict(os=dict(name='macos-27.3-26C5035r'), userdata=dict(windows=rows), root=root,
                       payload=dict(adt=dict(root_match_volume_uuid='synthetic')))
        self.assertEqual(check.profile_pins(profile), self.pins)
        rows.reverse()
        self.assertRaises(check.Invalid, check.profile_pins, profile)
        rows.reverse()
        root['os_volume_uuid'] = 'different'
        self.assertRaises(check.Invalid, check.profile_pins, profile)

    def test_resealed_header_violations(self):
        original = self.image[:4096]
        for fmt, pos, value, reason in (
                ('8s', 0, b'not raw', 'SHNGROOT'), ('I', 8, 2, 'SHNGROOT'), ('I', 12, 2, 'three windows'),
                ('Q', 16, len(self.image) + 1, 'lengths'), ('32s', 24, b'SystemOS', 'name'),
                ('32s', 152, b'OS', 'name'), ('32s', 280, b'App\0hidden', 'name'),
                ('Q', 56, 4096, 'extent'), ('Q', 184, 2 * MIB, 'extent'), ('Q', 312, 4 * MIB + 512, 'extent'),
                ('Q', 64, 0, 'extent'), ('Q', 192, 513, 'extent'), ('Q', 320, 1 << 63, 'extent'),
                ('I', 72, 4096, 'read-only'), ('I', 76, 0, 'read-only'), ('I', 76, 3, 'read-only'),
                ('B', 112, 1, 'reserved'), ('B', 408, 1, 'unused'), ('B', 4063, 1, 'unused')):
            with self.subTest(pos=pos, value=value), self.assertRaisesRegex(check.Invalid, reason):
                self.image[:4096] = original
                struct.pack_into('<' + fmt, self.image, pos, value)
                seal(self.image, self.report)
                self.verify()

    def test_lengths_and_canonical_tail(self):
        for raw, reason in ((b'', 'short manifest'), (self.image[:-1], 'short image'), (self.image + b'\0', 'trailing')):
            with self.assertRaisesRegex(check.Invalid, reason):
                self.verify(raw=raw)
        self.image.extend(bytes(MIB))
        struct.pack_into('<Q', self.image, 16, len(self.image))
        self.report['image_bytes'] = len(self.image)
        seal(self.image, self.report)
        self.assertRaisesRegex(check.Invalid, 'noncanonical', self.verify)

    def test_rehashed_padding_at_every_boundary(self):
        for pos in (4096, MIB - 1, 2 * MIB + 512, 4 * MIB - 1, len(self.image) - 1):
            with self.subTest(pos=pos), self.assertRaisesRegex(check.Invalid, 'padding'):
                self.image[pos] = 1
                seal(self.image, self.report)
                self.verify()
            self.image[pos] = 0

    def test_distinct_hash_scopes(self):
        self.image[4064] ^= 1
        self.report['manifest_sha256'] = hashlib.sha256(self.image[:4096]).hexdigest()
        self.assertRaisesRegex(check.Invalid, 'embedded manifest', self.verify)
        seal(self.image, self.report)
        self.report['manifest_sha256'] = self.image[4064:4096].hex()
        self.assertRaisesRegex(check.Invalid, 'report manifest', self.verify)
        seal(self.image, self.report)
        self.report['image_sha256'] = '0' * 64
        self.assertRaisesRegex(check.Invalid, 'whole-image', self.verify)

    def test_replaced_payload_even_with_rewritten_checksums(self):
        self.image[MIB] ^= 1
        seal(self.image, self.report)
        self.assertRaisesRegex(check.Invalid, 'raw window', self.verify)
        digest = hashlib.sha256(self.image[MIB:2 * MIB + 512]).digest()
        self.image[80:112] = digest
        self.report['windows'][0]['sha256'] = digest.hex()
        seal(self.image, self.report)
        self.assertRaisesRegex(check.Invalid, 'profile', self.verify)

    def test_report_shape_types_and_duplicate_keys(self):
        original = self.report
        for name, value in (('image_bytes', float(len(self.image))), ('userdata_bytes', 4096),
                            ('userdata_bytes', 20 * GIB + 1), ('objects', [{}]), ('hardware_tested', 0),
                            ('hardware_tested', True), ('windows', original['windows'][::-1]), ('windows', [])):
            with self.subTest(field=name), self.assertRaises(check.Invalid):
                self.report = dict(original, **{name: value})
                self.verify()
        for name, value in (('offset', float(MIB)), ('size', MIB), ('sha256', '0' * 64), ('name', PRIVATE)):
            with self.subTest(field=name), self.assertRaises(check.Invalid):
                self.report = deepcopy(original)
                self.report['windows'][0][name] = value
                self.verify()
        duplicate = json.dumps(original).replace('"offset":', '"offset": 0, "offset":', 1)
        self.assertRaisesRegex(check.Invalid, 'duplicate', self.verify, report=duplicate.encode())
        malformed = json.dumps(dict(original, unused=float('nan'))).encode()
        self.assertRaisesRegex(check.Invalid, 'JSON number', self.verify, report=malformed)

    def test_no_device_file_or_snapshot_after_content_failure(self):
        path = Mock()
        path.lstat.return_value.st_mode = 0o060000
        with patch('builtins.open') as opener, self.assertRaises(check.Invalid), check.regular(path):
            self.fail('opened a device')
        opener.assert_not_called()
        output = io.StringIO()
        with (patch.object(check, 'check_files', side_effect=OSError(PRIVATE)), patch.object(check, 'snapshot') as reader,
              redirect_stdout(output), redirect_stderr(output)):
            self.assertEqual(check.main(['--dump', 'synthetic']), 1)
            reader.assert_not_called()
        self.assertNotIn(PRIVATE, output.getvalue())
        self.assertNotIn('PASS', output.getvalue())

    def test_candidate_math(self):
        self.assertEqual(check.OVERHEAD, 257 * 4096)
        self.assertEqual(check.margins(20 * GIB, 17466130432), (4008706048, 2930769920, -31430021120))
        self.assertEqual(check.margins(64 * GIB, 17466130432), (51253346304, 50175410176, 15814619136))

    def test_snapshot_only_after_content_and_never_authorizes(self):
        content = self.verify()
        for cap, rc in ((20, 1), (64, 0), (None, 1)):
            output = io.StringIO()

            def snapshot(_):
                self.assertIn('CONTENT PASS', output.getvalue())
                if cap is None:
                    raise ValueError(PRIVATE)
                return 256, 255 + cap * GIB // 4096, cap * GIB

            with (patch.object(check, 'check_files', return_value=content), patch.object(check, 'snapshot', snapshot),
                  redirect_stdout(output), redirect_stderr(output)):
                self.assertEqual(check.main(['--dump', 'synthetic']), rc)
            self.assertNotIn(PRIVATE, output.getvalue())
            self.assertIn('TARGET NOT READY', output.getvalue())
            self.assertEqual(output.getvalue().count('PASS'), 1)


class GeometryTests(unittest.TestCase):
    """Synthetic view at the shared readers' validated GPT boundary, not a GPT capture."""
    def setUp(self):
        self.disk = dict(lun=0)
        self.entry = dict(name='unixnu', start=512, end=511 + 64 * GIB // 4096, index=2, flags=0)
        entries = [dict(name='userdata', start=256, end=511), self.entry]
        raw = bytearray(256)
        raw[128:144] = LINUX
        raw[184:196] = 'unixnu'.encode('utf-16-le')
        self.table = SimpleNamespace(sector=4096, total=1 << 26, h=dict(count=128), entries=entries, table=raw)

    def test_only_independent_linux_data_on_lun_zero(self):
        def geometry():
            return check.target_geometry(self.disk, self.table, LINUX)

        self.assertEqual(geometry(), (512, self.entry['end'], 64 * GIB))
        for obj, key, value in ((self.disk, 'lun', 1), (self.entry, 'name', 'userdata'), (self.entry, 'name', 'UNIXNU'),
                                (self.entry, 'start', 256), (self.entry, 'start', 513), (self.entry, 'end', 513),
                                (self.entry, 'flags', 1), (self.table.h, 'count', 256)):
            with self.subTest(field=key, value=value), patch.dict(obj, {key: value}), self.assertRaises(check.Invalid):
                geometry()
        with patch.object(self.table, 'sector', 512), self.assertRaises(check.Invalid):
            geometry()
        self.table.entries.append(dict(name='unixnu'))
        self.assertRaises(check.Invalid, geometry)
        self.table.entries.pop()
        self.table.table[128] ^= 1
        self.assertRaises(check.Invalid, geometry)
        self.table.entries.pop()
        self.assertRaises(check.Invalid, geometry)

    def test_snapshot_dispatch_no_preview_or_fallback(self):
        adb = Mock(gpt=SimpleNamespace(LINUX_DATA=LINUX), DUMP_FILES=('disk.json',))
        uefi = Mock()
        adb.validate.return_value = uefi.load_dump.return_value = (self.disk, self.table)
        directory = Mock()
        directory.is_dir.return_value = True
        directory.is_symlink.return_value = False
        with patch.dict(sys.modules, gpt_backup=adb, gpt_uefi=uefi), patch.object(sys, 'path', sys.path.copy()):
            files = [Path('disk.json'), Path('SHA256SUMS')]
            for extra in ('plan.json', 'gpt-primary.after', 'gpt-lu1-primary.before'):
                directory.iterdir.return_value = files + [Path(extra)]
                self.assertRaises(check.Invalid, check.snapshot, directory)
            adb.load.assert_not_called()
            directory.iterdir.return_value = files
            self.assertEqual(check.snapshot(directory)[2], 64 * GIB)
            adb.load.assert_called_once_with(directory, adb.DUMP_FILES)
            adb.validate.assert_called_once_with(adb.load.return_value)
            directory.iterdir.return_value = [Path('uefi-snapshot.json')]
            self.assertEqual(check.snapshot(directory)[2], 64 * GIB)
            uefi.load_dump.assert_called_once_with(directory)
            uefi.load_dump.side_effect = ValueError('damaged')
            self.assertRaises(ValueError, check.snapshot, directory)
            adb.load.assert_called_once()



def v2_fixture():
    """Three block-aligned windows (as the real images are) plus one "<window>.vroot" object per window,
    laid out exactly as userdata.py: a 4096-byte manifest, then from 1 MiB each extent zero-padded
    to the next MiB; the checker's sequential pass verifies the padding is zero."""
    image = bytearray(MIB)                  # manifest block + zero padding up to 1 MiB
    report = dict(image_bytes=0, userdata_bytes=64 * GIB, source='local', hardware_tested=False,
                  windows=[], objects=[], flash_command=f'fastboot flash userdata {check.BUILD / "userdata-root.img"}')
    pins, tables, layout = {}, {}, []
    cursor = MIB
    for i, (name, blocks) in enumerate((('OS', 3), ('SystemOS', 1), ('App', 1))):
        size = blocks * 4096
        data = bytes([i + 1]) * size
        image += data
        digest = hashlib.sha256(data).digest()
        pins[name] = digest.hex()
        report['windows'].append(dict(name=name, offset=cursor, size=size, sha256=digest.hex()))
        layout.append((name, cursor, size, digest))
        pad = (size + MIB - 1) // MIB * MIB - size
        image += bytes(pad)
        cursor += size + pad
    for j, (name, start, size, _) in enumerate(layout):
        table = bytes([0x10 + j]) * (32 * (size // 4096))
        image += table
        digest = hashlib.sha256(table).digest()
        tables[name] = (digest.hex(), size // 4096)
        report['objects'].append(dict(name=f'{name}.vroot', offset=cursor, size=len(table), sha256=digest.hex()))
        pad = (len(table) + MIB - 1) // MIB * MIB - len(table)
        image += bytes(pad)
        cursor += len(table) + pad
    total = cursor
    struct.pack_into('<8sIIQ', image, 0, b'SHNGROOT', 2, 6, total)
    for i, (name, start, size, digest) in enumerate(layout):
        struct.pack_into('<32sQQII32s40s', image, 24 + i * 128, name.encode(), start, size, 512, 1, digest, bytes(40))
    for j, row in enumerate(report['objects']):
        struct.pack_into('<32sQQII32s40s', image, 24 + (3 + j) * 128, row['name'].encode(), row['offset'], row['size'],
                         4096, 3, bytes.fromhex(row['sha256']), bytes(40))
    report['image_bytes'] = total
    assert len(image) == total, (len(image), total)
    seal(image, report)
    return image, report, pins, tables


class ObjectTests(unittest.TestCase):
    """v2: the block tables are data objects bound to the signed policy headers."""

    def setUp(self):
        self.image, self.report, self.pins, self.tables = v2_fixture()

    def verify(self, raw=None, report=None, tables='keep', require=True):
        self.stream = Sequential(self.image if raw is None else raw)
        return check.verify(self.stream, len(self.image), json.dumps(self.report).encode() if report is None else report,
                            self.pins, self.tables if tables == 'keep' else tables, require)

    def test_objects_bound_to_signed_tables(self):
        result = self.verify()
        self.assertEqual(self.stream.pos, len(self.image))
        self.assertEqual([o['name'] for o in result.objects], ['OS.vroot', 'SystemOS.vroot', 'App.vroot'])
        self.assertEqual([o['sha256'] for o in result.objects], [self.tables[n][0] for n in check.WINDOWS])

    def test_table_hash_must_equal_the_signed_header(self):
        # A table replaced by other bytes and re-sealed in the manifest still differs from the signed header.
        original = bytes(self.image)
        start, size = self.report['objects'][0]['offset'], self.report['objects'][0]['size']
        self.image[start:start + 16] = b'\xff' * 16
        digest = hashlib.sha256(self.image[start:start + size]).digest()
        struct.pack_into('<32s', self.image, 24 + 3 * 128 + 56, digest)   # ENTRY.sha256
        self.report['objects'][0]['sha256'] = digest.hex()
        seal(self.image, self.report)
        self.assertRaisesRegex(check.Invalid, 'signed policy table hash', self.verify)
        self.image = bytearray(original)

    def test_table_block_count_must_describe_the_window(self):
        wrong = {n: (self.tables[n][0], self.tables[n][1] + 1) for n in check.WINDOWS}
        self.assertRaisesRegex(check.Invalid, 'block count', self.verify, tables=wrong)

    def test_objects_are_required_when_asked(self):
        image, report, pins = fixture()
        self.assertRaisesRegex(check.Invalid, 'without the .vroot', check.verify, Sequential(image), len(image),
                               json.dumps(report).encode(), pins, self.tables, True)
        self.assertEqual(check.verify(Sequential(image), len(image), json.dumps(report).encode(), pins, None, False).objects, [])

    def test_object_flags_blocks_and_order(self):
        base = (24 + 3 * 128)
        for offset, fmt, value, message in ((base + 48, '<I', 512, 'data object blocks'), (base + 52, '<I', 1, 'data object blocks'),
                                            (base + 52, '<I', 2, 'data object blocks'), (base, '<32s', b'App.vroot'.ljust(32, b'\0'), 'name, order'),
                                            (base + 32, '<Q', base + MIB, 'object extent'), (base + 40, '<Q', 33, 'object extent')):
            with self.subTest(offset=offset, value=value):
                image = bytearray(self.image)
                struct.pack_into(fmt, image, offset, value)
                seal(image, self.report)
                self.assertRaisesRegex(check.Invalid, message, self.verify, raw=image)

    def test_object_bytes_are_hashed(self):
        image = bytearray(self.image)
        image[self.report['objects'][2]['offset'] + 5] ^= 1
        self.assertRaisesRegex(check.Invalid, 'data object SHA-256', self.verify, raw=image)

    def test_report_object_rows_must_match_the_manifest(self):
        self.report['objects'][1]['offset'] += MIB
        self.assertRaisesRegex(check.Invalid, 'report object mismatch', self.verify)


if __name__ == '__main__':
    unittest.main()
