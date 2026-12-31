#!/usr/bin/env python3
"""Offline test of the userdata split: a synthetic LUN 0 like the phone's (4096-byte sectors, userdata last), planned
with scripts/gpt-split.py and written with the same order as scripts/gpt-write.sh. No phone, no adb, a few seconds.

    python3 scripts/test-gpt-split.py

Checks: the plan changes exactly two entries (userdata's last LBA and one empty entry named unixnu), both headers
carry fresh CRCs, every other entry and the protective MBR are byte-identical, the recovery script parses, and the
backup-first write order applied to a disk image gives tables that UniXNU's gpt.py reads back as valid - as does the
restore. A disk whose primary write did not happen must be reported as disagreeing copies.
"""
import hashlib
import json
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib

DEVICE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVICE.parent / 'UniXNU' / 'scripts' / 'dual_sys'))
import gpt  # noqa: E402

SECTOR = 4096
COUNT = 128
BLOCKS = max(16384, COUNT * 128) // SECTOR
NAMES = ['ssd', 'persist', 'misc', 'keystore', 'frp', 'private', 'param', 'rstinfo', 'reserved', 'camera', 'display',
         'erf_a', 'erf_b', 'logo_a', 'logo_b', 'proinfo', 'ftest', 'super', 'vbmeta_system_a', 'vbmeta_system_b',
         'metadata', 'rawdump']


def crc32(data):
    return zlib.crc32(data) & 0xffffffff


def build_disk(total, guid):
    """A GPT disk image: 22 small partitions, userdata from after them to the last usable LBA."""
    align = 1024 * 1024 // SECTOR
    table = bytearray(COUNT * 128)
    start = BLOCKS + 2 + 2
    entries = []
    for i, name in enumerate(NAMES):
        end = start + align - 1
        entries.append((i + 1, name, start, end))
        start = end + 1
    last = total - 1 - BLOCKS - 1
    entries.append((len(NAMES) + 1, 'userdata', start, last))
    for index, name, first, end in entries:
        entry = bytearray(128)
        entry[:16] = uuid.UUID('ebd0a0a2-b9e5-4433-87c0-68b6b72699c7').bytes_le
        entry[16:32] = uuid.uuid5(guid, name).bytes_le
        struct.pack_into('<QQQ', entry, 32, first, end, 0)
        entry[56:56 + 2 * len(name)] = name.encode('utf-16-le')
        table[(index - 1) * 128:index * 128] = entry
    header = bytearray(SECTOR)
    struct.pack_into('<8sIIIIQQQQ16sQIII', header, 0, b'EFI PART', 0x10000, 92, 0, 0, 1, total - 1, BLOCKS + 2, last,
                     guid.bytes_le, 2, COUNT, 128, crc32(bytes(table)))
    struct.pack_into('<I', header, 16, crc32(bytes(header[:92])))
    backup_header = bytearray(header)
    struct.pack_into('<QQ', backup_header, 24, total - 1, 1)          # this header sits at the last LBA, the other at LBA 1
    struct.pack_into('<Q', backup_header, 72, total - 1 - BLOCKS)    # and its entries array just below it
    struct.pack_into('<I', backup_header, 16, 0)
    struct.pack_into('<I', backup_header, 16, crc32(bytes(backup_header[:92])))
    mbr = bytearray(SECTOR)
    mbr[450] = 0xee
    struct.pack_into('<I', mbr, 454, 1)
    struct.pack_into('<I', mbr, 458, min(total - 1, 0xffffffff))
    mbr[510:512] = b'\x55\xaa'
    disk = bytearray(total * SECTOR)
    disk[0:SECTOR] = mbr
    disk[SECTOR:2 * SECTOR] = header
    disk[2 * SECTOR:(2 + BLOCKS) * SECTOR] = table
    disk[(total - 1 - BLOCKS) * SECTOR:(total - 1) * SECTOR] = table
    disk[(total - 1) * SECTOR:total * SECTOR] = backup_header
    return bytes(disk), entries


def read_gpt_image(image):
    return gpt.read_gpt(lambda lba, count: image[lba * SECTOR:(lba + count) * SECTOR], SECTOR, len(image) // SECTOR)


def main():
    total = 2_000_000
    guid = uuid.uuid4()
    image, entries = build_disk(total, guid)
    before = read_gpt_image(image)
    assert [e['name'] for e in before.entries] == NAMES + ['userdata'], 'fixture'
    work = pathlib.Path(tempfile.mkdtemp(prefix='gpt-split-test-'))
    try:
        dump = work / 'dump'
        dump.mkdir()
        (dump / 'disk.json').write_text(json.dumps(dict(node='/dev/block/sda', lun=0, sector=SECTOR, total_bytes=total * SECTOR,
                                                        serial='TESTSERIAL', kernel='test')) + '\n')
        (dump / 'gpt-primary.before').write_bytes(before.primary)
        (dump / 'gpt-backup.before').write_bytes(before.backup)
        out = work / 'plan'
        run = subprocess.run([sys.executable, str(DEVICE / 'scripts' / 'gpt-split.py'), 'plan', '--dump', str(dump),
                              '--size-gib', '1', '--out', str(out)], capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        print(run.stdout.strip().splitlines()[0])
        record = json.loads((out / 'plan.json').read_text())
        primary_after = (out / 'gpt-primary.after').read_bytes()
        backup_after = (out / 'gpt-backup.after').read_bytes()
        after = gpt.GPT(primary_after, backup_after, SECTOR, total)
        # exactly two entries changed: userdata (end) and one new entry
        old = {e['name']: e for e in before.entries}
        new = {e['name']: e for e in after.entries}
        assert set(new) == set(old) | {'unixnu'}, 'only unixnu is added'
        for name in old:
            if name == 'userdata':
                assert new[name]['start'] == old[name]['start'] and new[name]['end'] < old[name]['end'], 'userdata keeps its start'
                assert new[name]['guid'] == old[name]['guid'] and new[name]['flags'] == old[name]['flags'], 'userdata identity kept'
            else:
                assert new[name] == old[name], f'{name} unchanged'
        align = (1 << 20) // SECTOR
        assert new['unixnu']['end'] == (old['userdata']['end'] + 1) // align * align - 1 <= old['userdata']['end'], \
            'unixnu takes the tail of userdata, its end rounded down to 1 MiB'
        assert old['userdata']['end'] - new['unixnu']['end'] < align, 'the gap at the end is under 1 MiB'
        assert new['unixnu']['start'] == new['userdata']['end'] + 1, 'no gap between them'
        assert new['unixnu']['end'] - new['unixnu']['start'] + 1 == (1 << 30) // SECTOR, 'size exact'
        assert (new['userdata']['end'] + 1) * SECTOR % (1 << 20) == 0, 'boundary on 1 MiB'
        changed = [i for i in range(COUNT) if before.table[i * 128:(i + 1) * 128] != after.table[i * 128:(i + 1) * 128]]
        assert len(changed) == 2, f'two entries differ: {changed}'
        assert primary_after[510:512] == b'\x55\xaa' and primary_after[:SECTOR] == before.primary[:SECTOR], 'protective MBR kept'
        # the recovery bundle
        env = dict(line.rstrip('\n').split('=', 1) for line in (out / 'plan.env').read_text().splitlines())
        assert env['CONFIRM'].strip("'") == 'TESTSERIAL unixnu 1073741824', env['CONFIRM']
        assert int(env['BACKUP_LBA']) == total - 1 - BLOCKS and int(env['PRIMARY_BLOCKS']) == 2 + BLOCKS
        for line in (out / 'SHA256SUMS').read_text().splitlines():
            digest, name = line.split('  ', 1)
            assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest, name
        subprocess.run(['sh', '-n', str(out / 'gpt-write.sh')], check=True)
        # the write order of gpt-write.sh on the image: backup first, read back, primary, read back
        written = bytearray(image)
        backup_lba = total - 1 - BLOCKS
        written[backup_lba * SECTOR:] = backup_after
        try:
            read_gpt_image(bytes(written))
            raise AssertionError('a disk with two different copies must be rejected')
        except ValueError as exc:
            assert 'disagree' in str(exc), exc
        written[0:(2 + BLOCKS) * SECTOR] = primary_after
        final = read_gpt_image(bytes(written))
        assert final.primary == primary_after and final.backup == backup_after, 'written tables read back'
        assert {e['name'] for e in final.entries} == set(new) and len(final.entries) == len(new)
        # restore order: backup (before) first, then primary (before)
        written[backup_lba * SECTOR:] = before.backup
        written[0:(2 + BLOCKS) * SECTOR] = before.primary
        assert bytes(written) == image, 'restore gives the original bytes'
        print('PASS: plan, bundle and write order verified on a synthetic disk '
              f'({total * SECTOR / 2**30:.2f} GiB, {COUNT} entries, userdata {old["userdata"]["end"] * SECTOR / 2**30:.2f} GiB -> '
              f'{(new["userdata"]["end"] - new["userdata"]["start"] + 1) * SECTOR / 2**30:.2f} GiB, unixnu 1 GiB)')
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
