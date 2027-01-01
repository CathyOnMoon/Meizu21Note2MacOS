#!/usr/bin/env python3
"""Import a local m2468 UEFI GPT recording or private file of MZ1 QR texts.

    python3 -I scripts/gpt_uefi.py --video VIDEO --out DIR
    python3 -I scripts/gpt_uefi.py --frames FILE --out DIR

Keep the input and the new directory private, outside git. CRCs and hashes detect
corruption, not device identity. No device access, Linux aliases or hardware serial.
"""
import argparse
import base64
import binascii
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import uuid
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gpt_backup  # noqa: E402
from gpt_backup import gpt  # noqa: E402

CHUNK = 384
MAX_FRAMES = 160
MAX_RAW = 512 * 1024
MAX_TEXT = 41 + 4 * (CHUNK // 3)
FRAME = re.compile(rb'MZ1:([0-9A-F]{8}):([0-9A-F]{8}):([0-9A-F]{4}):([0-9A-F]{4}):'
                   rb'([0-9A-F]{8}):([A-Za-z0-9+/]+={0,2})')
HEADER = struct.pack('<8sII', b'MZGPT01\x00', 6, 0)
RECORD = struct.Struct('<IIQII16s')
# uefi-m2468/Silicon/Qualcomm/QcomPkg/QcomPkg.dec:33-38, gEfiUfsLU0Guid .. gEfiUfsLU5Guid.
LU_GUIDS = tuple(uuid.UUID(value).bytes_le for value in (
    '860845c1-be09-4355-8bc1-30d64ff8e63a', '8d90d477-39a3-4a38-ab9e-586ff69ed051',
    'edf85868-87ec-4f77-9cda-5f10df2fe601', '1ae69024-8aeb-4df8-bc98-0032dbdf5024',
    'd33f1985-f107-4a85-be38-68dc7ad32cea', '4ba1d05f-088e-483f-a97e-b19b9ccf59b0',
))
# docs/evidence/e6-stage3-layout-2026-12-31.txt:14-29. Check the groupings against
# the UEFI LUs, not a Linux disk letter, partition index or presumed LBA order.
ANCHORS = (('userdata', 'metadata', 'rawdump'), ('xbl_a',), ('xbl_b',), ('cdt',),
           ('boot_a', 'boot_b', 'recovery_a', 'recovery_b'), ('modemst1', 'modemst2'))
# Only public E6 LU0 names and the offline preview name can be echoed. An unknown
# GPT name could itself contain a private identifier, even if it is printable ASCII.
DISPLAY_NAMES = frozenset('ssd persist misc keystore frp private param rstinfo reserved camera display erf_a erf_b '
                          'logo_a logo_b proinfo ftest super vbmeta_system_a vbmeta_system_b metadata rawdump '
                          'userdata unixnu'.split())
SNAPSHOT = 'uefi-snapshot.json'
MAIN_NODE = 'UFS-LU0'
PAIRS = tuple((f'gpt-lu{i}-primary.before', f'gpt-lu{i}-backup.before') for i in range(6))
DUMP_FILES = (SNAPSHOT,) + tuple(name for pair in PAIRS for name in pair)


class ImportFailure(ValueError):
    """Only fixed diagnostics and validated counters may reach the console."""


def check(condition, message):
    if not condition:
        raise ImportFailure(message)


def _expand(data, size):
    raw = bytearray()
    offset = 0
    while offset < len(data):
        token = data[offset]
        offset += 1
        n = (token & 127) + 1
        check(len(raw) + n <= size, 'expanded data exceeds the declared size')
        if token & 128:
            raw.extend(bytes(n))
        else:
            check(offset + n <= len(data), 'truncated literal run')
            raw.extend(data[offset:offset + n])
            offset += n
    check(len(raw) == size, 'incomplete expanded container')
    return bytes(raw)


def decode_frames(lines):
    """Consume every QR observation, including any conflicts after a complete set."""
    parts = {}
    identity = None
    for line in lines:
        if line.endswith(b'\n'):
            line = line[:-1].removesuffix(b'\r')
        check(len(line) <= MAX_TEXT, 'oversized QR text')
        match = FRAME.fullmatch(line)
        check(match, 'invalid MZ1 frame syntax')
        crc, size, index, count, part_crc = (int(x, 16) for x in match.groups()[:5])
        check(index < count <= MAX_FRAMES and 0 < size <= MAX_RAW, 'invalid frame bounds')
        if identity is None:
            identity = (crc, size, count)
        check(identity == (crc, size, count), 'mixed MZ1 captures')
        encoded = match[6]
        try:
            part = base64.b64decode(encoded, validate=True)
        except binascii.Error:
            raise ImportFailure('invalid Base64') from None
        check(base64.b64encode(part) == encoded, 'non-canonical Base64')
        check(0 < len(part) <= CHUNK and (index == count - 1 or len(part) == CHUNK), 'invalid fragment size')
        check(zlib.crc32(part) == part_crc, 'fragment CRC mismatch')
        check(parts.setdefault(index, part) == part, 'conflicting duplicate frame')
    check(identity is not None, 'no MZ1 frames found')
    crc, size, count = identity
    check(len(parts) == count, f'missing MZ1 frames: received {len(parts)} of {count}')
    # Literal runs can straddle two QR fragments.
    raw = _expand(b''.join(parts[i] for i in range(count)), size)
    check(zlib.crc32(raw) == crc, 'container CRC mismatch')
    return raw


def _snapshot(raw):
    """One validation path for capture and reload. Do not publish partial results."""
    check(len(raw) <= MAX_RAW and raw.startswith(HEADER), 'invalid UEFI container header')
    offset = len(HEADER)
    files, disks, tables = {}, [], []
    for i, expected in enumerate(LU_GUIDS):
        check(offset + RECORD.size <= len(raw), 'truncated UEFI record')
        lun, sector, total, p_len, b_len, vendor = RECORD.unpack_from(raw, offset)
        offset += RECORD.size
        check(lun == i and vendor == expected, 'wrong UEFI LUN order or vendor mapping')
        end = offset + p_len + b_len
        check(sector in (512, 4096) and total > 0 and end <= len(raw), 'invalid UEFI geometry or region length')
        primary, backup = raw[offset:offset + p_len], raw[offset + p_len:end]
        offset = end
        try:
            table = gpt_backup.load_table(primary, backup, sector, total)
        except (ValueError, struct.error):
            raise ImportFailure(f'LUN {i}: GPT structure, copies or CRC invalid') from None
        tables.append(table)
        main_name, backup_name = PAIRS[i]
        files[main_name], files[backup_name] = primary, backup
        disks.append(dict(node=f'UFS-LU{i}', lun=i, sector=sector, total_lba=total, total_bytes=total * sector,
                          primary_len=p_len, backup_len=b_len, vendor_guid=str(uuid.UUID(bytes_le=vendor))))
    check(offset == len(raw), 'trailing UEFI container data')
    locations = {}
    for lun, table in enumerate(tables):
        for e in table.entries:
            locations.setdefault(e['name'].casefold(), []).append((lun, e['name']))
    for lun, names in enumerate(ANCHORS):
        for name in names:
            check(locations.get(name) == [(lun, name)], f'E6 partition missing, duplicated or misplaced: {name}')
    check(locations.get('unixnu', []) in ([], [(0, 'unixnu')]), 'misplaced or ambiguous unixnu partition')
    metadata = dict(source='uefi', format='MZGPT01', container_bytes=len(raw), container_crc32=zlib.crc32(raw),
                    container_sha256=hashlib.sha256(raw).hexdigest(), luns=disks)
    files[SNAPSHOT] = gpt_backup.json_bytes(metadata)
    return files, disks[0], tables[0]


def _private(info):
    return info.st_uid == os.geteuid() and not info.st_mode & 0o077


def _private_file(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and _private(info)


def load_dump(directory):
    """Reconstruct the container from the twelve regions, never from JSON paths or claims."""
    root = Path(directory).expanduser()
    try:
        info = root.lstat()
        check(stat.S_ISDIR(info.st_mode) and _private(info), 'expected a private UEFI snapshot directory')
        check(set(os.listdir(root)) == {*DUMP_FILES, 'SHA256SUMS'}, 'incomplete or mixed UEFI snapshot')
        for name in (*DUMP_FILES, 'SHA256SUMS'):
            info = (root / name).lstat()
            check(_private_file(info) and info.st_size <= MAX_RAW, 'unsafe or oversized UEFI snapshot file')
        files = gpt_backup.load(root, DUMP_FILES)
    except OSError:
        raise ImportFailure('cannot read the private UEFI snapshot') from None

    raw = bytearray(HEADER)
    for lun, (p_name, b_name) in enumerate(PAIRS):
        primary, backup = files[p_name], files[b_name]
        # UniXNU's contiguous regions differ by the protective MBR sector. The
        # primary EFI_PARTITION_TABLE_HEADER.AlternateLBA is the last LBA, not a count.
        sector = len(primary) - len(backup)
        check(sector in (512, 4096) and len(primary) >= 2 * sector, 'invalid stored region sizes')
        total = struct.unpack_from('<Q', primary, sector + 32)[0] + 1
        check(total < 1 << 64 and len(raw) + RECORD.size + len(primary) + len(backup) <= MAX_RAW,
              'invalid stored container size or geometry')
        raw.extend(RECORD.pack(lun, sector, total, len(primary), len(backup), LU_GUIDS[lun]))
        raw.extend(primary)
        raw.extend(backup)
    expected, disk, table = _snapshot(bytes(raw))
    # Byte-exact metadata also rejects duplicate JSON keys, type coercion and extra identities.
    check(expected[SNAPSHOT] == files[SNAPSHOT], 'UEFI metadata or original container digest mismatch')
    entries = [dict(index=e['index'], name=e['name'], first_lba=e['start'], last_lba=e['end'],
                    bytes=(e['end'] - e['start'] + 1) * table.sector, guid=e['guid'], attributes=e['flags'])
               for e in table.entries]
    return dict(disk, source='uefi', entries=entries), table


def _lines(stream):
    # At most one full QR text, CRLF and one extra byte to detect overflow.
    return iter(lambda: stream.readline(MAX_TEXT + 3), b'')


def _observations(path, video):
    path = Path(path).expanduser()
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode), 'input must be a local regular file, not a link')
    if not video:
        with open(path, 'rb', opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            opened = os.fstat(stream.fileno())
            check(os.path.samestat(info, opened) and _private_file(opened), 'use a private frames file (mode 600)')
            yield from _lines(stream)
        return

    # A dedicated inherited pipe, not stdout. Neither compiler nor decoder diagnostics
    # are trusted to omit filenames or payloads. A failed scan invalidates even a full set.
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, 'rb') as stream:
        try:
            process = subprocess.Popen(
                ['/usr/bin/xcrun', '--sdk', 'macosx', 'swift', str(HERE / 'gpt-qr.swift'),
                 str(path.resolve(strict=True)), str(write_fd)], cwd=HERE, pass_fds=(write_fd,),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            os.close(write_fd)
        with process:
            try:
                yield from _lines(stream)
                check(process.wait() == 0, 'local video scan failed; check the recording and Xcode')
            finally:
                if process.poll() is None:
                    process.kill()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unknown arguments, possibly including QR text.
        self.print_usage(sys.stderr)
        self.exit(2, 'STOP: specify one input file and a new output directory\n')


def main():
    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--video', help='original local video (macOS 26+ with Xcode 26+)')
    source.add_argument('--frames', help='private file, one ASCII QR text per line')
    parser.add_argument('--out', required=True, help='new private snapshot directory outside git')
    args = parser.parse_args()
    try:
        video = args.video is not None
        with closing(_observations(args.video if video else args.frames, video)) as observations:
            raw = decode_frames(observations)
        files, _, _ = _snapshot(raw)
        check(not Path(args.out).expanduser().resolve().is_relative_to('/dev'), 'expected a local output directory')
        gpt_backup.save(args.out, files)
    except ImportFailure as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print('STOP: cannot read the input or create a new private snapshot outside git', file=sys.stderr)
        return 1
    print('Verified both UEFI GPT copies on all six LUNs. Keep the snapshot private on this Mac.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
