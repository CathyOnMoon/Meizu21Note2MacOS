#!/usr/bin/env python3
"""Offline m2468 SHNGROOT v1/v2 content check, never a write authorization.

The inputs are the fixed macOS build and OS profile in the sibling UniXNU tree.
An optional, already captured six-LUN snapshot is checked only AFTER the image.
Exit 0 covers content and any requested offline checks, not device readiness.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tomllib
from typing import NamedTuple

SCRIPTS = Path(__file__).resolve().parent
UNIXNU = SCRIPTS.parents[1] / 'UniXNU'
OS = 'macos-27.3-26C5035r'
PROFILE = UNIXNU / 'profiles' / 'os' / OS / 'profile.toml'
BUILD = UNIXNU / 'out' / 'm2468' / OS / 'm2468_macos' / 'userdata'
# Committed owner policies (scripts/policies/<OS>/<window>/manifest.header.bin): the 544-byte
# signed headers the kernel boot image carries. Header bytes 88..120 are the SHA-256 of the
# concatenated per-4096-byte-block hashes, i.e. of the "<window>.vroot" object of the image.
POLICIES = SCRIPTS / 'policies' / OS
WINDOWS = ('OS', 'SystemOS', 'App')
MIB, GIB = 1 << 20, 1 << 30
CHUNK = MIB
HEADER = struct.Struct('<8sIIQ')
ENTRY = struct.Struct('<32sQQII32s40s')
MANIFEST = 4096
POLICY_HEADER = 544

# UniXNU/scripts/seed-data-grow.py:34,59-65; drivers/RamBlock/PersistOverlay.h:46-47.
# One header block and one bit for each 4 KiB page of the LOGICAL Data disk (board.toml).
BLOCK = 4096
GUARD, LOG, DATA = 4 * MIB, GIB, 32 * GIB
PAGES = DATA // BLOCK
OVERHEAD = (1 + (PAGES + 8 * BLOCK - 1) // (8 * BLOCK)) * BLOCK


class Invalid(ValueError):
    """Only fixed diagnostics, never values from untrusted reports or snapshots."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


@contextmanager
def regular(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode), 'expected a regular file, not a link or device')
    with open(path, 'rb', opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())), 'input changed while opening')
        yield stream, before.st_size
        after = path.lstat()
        require(os.path.samestat(before, after) and before.st_size == after.st_size and
                before.st_mtime_ns == after.st_mtime_ns and before.st_ctime_ns == after.st_ctime_ns,
                'input changed during verification')


def profile_pins(profile):
    # profiles/os/macos-27.3-26C5035r/profile.toml:217-235. Require all three, even the optional cryptexes.
    rows = profile['userdata']['windows']
    root = profile['root']
    require(profile['os']['name'] == OS and [w['name'] for w in rows] == list(WINDOWS) and
            [w['component'] for w in rows] == ['OS', 'Cryptex1,SystemOS', 'Cryptex1,AppOS'] and
            root['os_volume_uuid'] == profile['payload']['adt']['root_match_volume_uuid'],
            'wrong macOS profile, window order or root match')
    return {name: root[name.lower() + '_image_sha256'] for name in WINDOWS}


def policy_tables():
    """SHA-256 of each window's block table as committed in the signed policy header.

    UniXNU/kits/VerifiedRoot/tools/manifest.py: header bytes 56..88 are the image SHA-256, 88..120
    the SHA-256 of hashes.bin (32 bytes per 4096-byte block). The header is a fixed, committed
    input: the image's ".vroot" objects are checked against it, never the other way round.
    """
    tables = {}
    for name in WINDOWS:
        with regular(POLICIES / name / 'manifest.header.bin') as (stream, length):
            header = stream.read(POLICY_HEADER)
        # manifest.py envelope: 8s magic, 4I (version, 160, 4096, flags), 2Q (image_bytes, block_count),
        # image SHA-256 at 56..88, table SHA-256 at 88..120; the file is 160 header + 384 signature.
        require(len(header) == POLICY_HEADER and header[:8] == b'VROOT01\x00' and
                struct.unpack_from('<4I', header, 8) == (1, 160, BLOCK, 0), f'{name}: bad policy header')
        tables[name] = (header[88:120].hex(), struct.unpack_from('<Q', header, 32)[0])
    return tables


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON field')
    return result


def invalid_constant(_):
    raise Invalid('invalid JSON number')


class Content(NamedTuple):
    size: int
    build_limit: int
    image_hash: str
    manifest_hash: str
    inner_hash: str
    windows: list[dict]
    objects: list[dict]


def verify(stream, file_bytes, report_bytes, pins, tables, require_tables=False):
    """One bounded, sequential pass. The report is not a source of paths, targets or trusted hashes.

    v1: three windows only (the 2026-12-31 image). v2 (UniXNU userdata.py with --object): the three
    windows plus exactly one "<window>.vroot" object per window, each the block table whose SHA-256
    the committed signed policy header names (NativeUfs reads it at start; vr_open checks the table
    against the header's table_hash before any block of the window is trusted).
    """
    report = json.loads(report_bytes.decode('utf-8'), object_pairs_hook=unique_fields, parse_constant=invalid_constant)
    require(isinstance(report, dict) and report.get('hardware_tested') is False and
            report.get('source') in ('local', 'remote'), 'expected the build report without hardware claims')
    rows = report.get('windows')
    require(isinstance(rows, list) and len(rows) == len(WINDOWS), 'expected three report windows')
    objects_rows = report.get('objects')
    require(isinstance(objects_rows, list) and len(objects_rows) in (0, len(WINDOWS)),
            'expected no objects or one .vroot object per window')
    has_objects = bool(objects_rows)
    if not has_objects and require_tables:
        raise Invalid('image without the .vroot block tables the storage wiring needs')

    # UniXNU/scripts/unixnu/userdata.py:168-181. The two manifest hashes cover different bytes.
    header = stream.read(MANIFEST)
    require(len(header) == MANIFEST, 'short manifest')
    magic, version, count, total = HEADER.unpack_from(header)
    require((magic, version, count) == (b'SHNGROOT', 2 if has_objects else 1, len(WINDOWS) + len(objects_rows)),
            'expected raw SHNGROOT with three windows and its objects')
    require(type(report.get('image_bytes')) is int and total == file_bytes == report['image_bytes'],
            'manifest, file and report lengths disagree')
    limit = report.get('userdata_bytes')
    require(type(limit) is int and total <= limit < 1 << 64 and limit % BLOCK == 0, 'invalid provisional build capacity')
    require(hashlib.sha256(header[:4064]).digest() == header[4064:], 'embedded manifest SHA-256 mismatch')
    whole = hashlib.sha256(header)
    outer = whole.hexdigest()
    require(report.get('manifest_sha256') == outer, 'report manifest SHA-256 mismatch')
    require(not any(header[HEADER.size + count * ENTRY.size:4064]), 'nonzero unused manifest bytes')
    # userdata.py's report line names the Android userdata partition. This board flashes unixnu.
    require(report.get('flash_command') == f'fastboot flash userdata {BUILD / "userdata-root.img"}',
            'unexpected flash_command field')
    entries = [ENTRY.unpack_from(header, HEADER.size + i * ENTRY.size) for i in range(count)]

    windows = []
    cursor = MIB
    for i, name in enumerate(WINDOWS):
        raw, offset, size, block, flags, digest, reserved = entries[i]
        require(raw == name.encode().ljust(32, b'\0') and not any(reserved), f'{name}: name, order or reserved bytes')
        require(block == 512 and flags == 1, f'{name}: expected read-only 512-byte blocks')
        require(offset == cursor and 0 < size <= total - offset and size % block == 0, f'{name}: invalid window extent')
        cursor += (size + MIB - 1) // MIB * MIB
        row = dict(name=name, offset=offset, size=size, sha256=digest.hex())
        require(row == rows[i] and type(rows[i]['offset']) is int and type(rows[i]['size']) is int,
                f'{name}: report window mismatch')
        require(row['sha256'] == pins[name], f'{name}: macOS profile SHA-256 mismatch')
        windows.append(row)

    objects = []
    for j, name in enumerate(WINDOWS if has_objects else ()):
        raw, offset, size, block, flags, digest, reserved = entries[len(WINDOWS) + j]
        label = f'{name}.vroot'
        require(raw == label.encode().ljust(32, b'\0') and not any(reserved), f'{label}: name, order or reserved bytes')
        require(block == BLOCK and flags == 3, f'{label}: expected 4096-byte data object blocks')
        require(offset == cursor and 0 < size <= total - offset and size % 32 == 0, f'{label}: invalid object extent')
        cursor += (size + MIB - 1) // MIB * MIB
        row = dict(name=label, offset=offset, size=size, sha256=digest.hex())
        require(row == objects_rows[j] and type(objects_rows[j]['offset']) is int and
                type(objects_rows[j]['size']) is int, f'{label}: report object mismatch')
        if tables is not None:
            table_sha, blocks = tables[name]
            # The table must be the one the signed header commits to, and describe this window.
            require(row['sha256'] == table_sha, f'{label}: differs from the signed policy table hash')
            require(size == 32 * blocks and blocks * BLOCK == windows[j]['size'],
                    f'{label}: block count does not match the {name} window')
        objects.append(row)
    require(cursor == total, 'noncanonical end of image')

    def consume(length, entry=None):
        part = hashlib.sha256() if entry else None
        while length:
            want = min(CHUNK, length)
            chunk = stream.read(want)
            require(len(chunk) == want, 'short image read')
            whole.update(chunk)
            if part is None:
                require(chunk.count(0) == want, 'nonzero image padding')
            else:
                part.update(chunk)
            length -= want
        if part is not None:
            kind = 'data object' if entry['name'].endswith('.vroot') else 'raw window'
            require(part.hexdigest() == entry['sha256'], f"{entry['name']}: {kind} SHA-256 mismatch")

    position = MANIFEST
    for entry in windows + objects:
        consume(entry['offset'] - position)
        consume(entry['size'], entry)
        position = entry['offset'] + entry['size']
    consume(total - position)
    require(not stream.read(1), 'trailing image data')
    require(whole.hexdigest() == report.get('image_sha256'), 'whole-image SHA-256 mismatch')
    return Content(total, limit, whole.hexdigest(), outer, header[4064:].hex(), windows, objects)


def check_files():
    with (regular(PROFILE) as (profile, _), regular(BUILD / 'userdata-root.json') as (report, length),
          regular(BUILD / 'userdata-root.img') as (image, size)):
        require(0 < length <= 64 * 1024, 'invalid report length')
        # The storage wiring reads "<window>.vroot" from the image: an image without the tables is refused.
        return verify(image, size, report.read(length), profile_pins(tomllib.load(profile)), policy_tables(), True)


def margins(capacity, image):
    raw = capacity - image
    available = raw - GUARD - LOG
    return raw, available, available - DATA - OVERHEAD


def show_capacity(label, capacity, image):
    raw, available, left = margins(capacity, image)
    print(f'{label}: after image {raw:+d} B; after guard + log {available:+d} B; '
          f'after persistent Data + overlay {left:+d} B ({left / GIB:+.4f} GiB)')


def snapshot(directory):
    # Import trusted local readers only when requested. Never put the input directory on sys.path.
    sys.path.insert(0, str(SCRIPTS))
    import gpt_backup

    require(not directory.is_symlink() and directory.is_dir(), 'expected a snapshot directory')
    names = {p.name for p in directory.iterdir()}
    require(not {'plan.json', 'plan.env'} & names and not any(n.endswith('.after') for n in names),
            'a preview is not a snapshot')
    if 'uefi-snapshot.json' in names:
        import gpt_uefi
        disk, table = gpt_uefi.load_dump(directory)
    else:
        # Do not accept a partial UEFI capture mixed into an otherwise valid ADB snapshot.
        require(names == {*gpt_backup.DUMP_FILES, 'SHA256SUMS'}, 'incomplete or mixed snapshot')
        disk, table = gpt_backup.validate(gpt_backup.load(directory, gpt_backup.DUMP_FILES))
    return target_geometry(disk, table, gpt_backup.gpt.LINUX_DATA)


def target_geometry(disk, table, linux_data):
    # The shared readers validate both GPTs, usable bounds, non-overlap and unique partition GUIDs.
    # ShengUfs/RootLayout.h uses 4 KiB READ(10) and <=128 entries. dual_sys/gpt.py aligns to MiB.
    require(type(disk['lun']) is int and disk['lun'] == 0 and table.sector == BLOCK and
            table.total <= 1 << 32 and table.h['count'] <= 128, 'unsupported LUN or UFS geometry')
    found = [e for e in table.entries if e['name'].strip().casefold() == 'unixnu']
    users = [e for e in table.entries if e['name'] == 'userdata']
    require(len(found) == len(users) == 1 and found[0]['name'] == 'unixnu',
            'need one existing independent unixnu on LUN 0')
    entry, user = found[0], users[0]
    pos = (entry['index'] - 1) * 128
    raw = table.table[pos:pos + 128]
    require(raw[:16] == linux_data and raw[56:] == 'unixnu'.encode('utf-16-le').ljust(72, b'\0') and
            entry['flags'] == 0, 'invalid unixnu name, Linux data type or attributes')
    start, end = entry['start'], entry['end']
    require(0 < start <= end < table.total and (start > user['end'] or end < user['start']) and
            start * BLOCK % MIB == (end + 1) * BLOCK % MIB == 0, 'invalid unixnu range or alignment')
    return start, end, (end - start + 1) * BLOCK


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--dump', type=Path, help='optional private six-LUN snapshot, never a preview')
    args = parser.parse_args(argv)
    print('TARGET NOT READY: no unixnu partition on the phone. This check never authorizes flashing.')
    try:
        content = check_files()
    except Invalid as exc:
        print(f'CONTENT FAIL: {exc}', file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        print('CONTENT FAIL: cannot read the fixed profile, raw image or build report', file=sys.stderr)
        return 1
    print(f'CONTENT PASS: {OS} SHNGROOT {"v2" if content.objects else "v1"}, {content.size} bytes, SHA-256 {content.image_hash}')
    print(f'Manifest SHA-256: [0,4064) {content.inner_hash}; [0,4096) {content.manifest_hash}')
    for row in content.windows:
        print(f"{row['name']}: offset {row['offset']:#x}, {row['size']} bytes, 512 B read-only, SHA-256 {row['sha256']}")
    for row in content.objects:
        print(f"{row['name']}: offset {row['offset']:#x}, {row['size']} bytes, 4096 B data object, SHA-256 = signed table hash")
    print(f'Provisional build limit: {content.build_limit} B ({content.build_limit / GIB:g} GiB), not target geometry.')
    print(f'Estimates: 4 MiB guard, 1 GiB log, 32 GiB Data + {OVERHEAD} B overlay header and bitmap.')
    for gib in (64, 256):
        show_capacity(f'Candidate {gib} GiB', gib * GIB, content.size)
    if args.dump is None:
        print('GEOMETRY UNVERIFIED: no snapshot of an existing independent LUN 0 unixnu.')
        return 0
    try:
        start, end, capacity = snapshot(args.dump)
        print(f'Snapshot only: LUN 0 unixnu, {BLOCK} B/LBA, LBA {start}..{end}, {capacity} B. Device unverified.')
        show_capacity('Snapshot', capacity, content.size)
        _, available, left = margins(capacity, content.size)
        require(available >= 0, 'insufficient room for root, guard and log')
        require(left >= 0, 'insufficient room for persistent Data and overlay')
    except Invalid as exc:
        print(f'GEOMETRY REJECTED: {exc}', file=sys.stderr)
        return 1
    except (ImportError, OSError, KeyError, TypeError, ValueError, IndexError, RecursionError, struct.error):
        print('GEOMETRY REJECTED: missing reader or invalid six-LUN snapshot', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
