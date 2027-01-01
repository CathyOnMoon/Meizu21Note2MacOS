#!/usr/bin/env python3
"""Mac-only, synthetic six-LU test of the diagnostic BDS, Mu QR encoder and private video importer.

    python3 -I -B scripts/test-gpt-probe.py --lab /private/lab

Needs the same sources as build-gpt-probe.py, Xcode and ffmpeg. No ADB, real media or firmware execution.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / 'firmware/gpt-probe'
sys.path.insert(0, str(HERE))
import gpt_uefi  # noqa: E402


def check(ok, message):
    if not ok:
        raise ValueError(message)


def hardware_ids(fw):
    description = (fw / 'Silicon/Qualcomm/QcomPkg/QcomPkg.dec').read_text()
    ids = []
    for i in range(8):
        line, = re.findall(rf'(?m)^\s*gEfiUfsLU{i}Guid\s*=\s*(.+)$', description)
        ids.append(struct.pack('<IHH8B', *(int(x, 16) for x in re.findall('0x[0-9A-Fa-f]+', line))))
    check(tuple(ids[:6]) == gpt_uefi.LU_GUIDS, 'firmware and decoder LU identities disagree')
    return b''.join(ids)


def boot_layout(disk, fault):
    # Match E1 capacities and the ABL type from uefipil.cfg. Invalid semantic fixtures retain valid CRCs.
    entries = bytearray(disk.table)
    slots = {e['name']: (e['index'] - 1) * 128 for e in disk.entries}
    abl = slots['abl_a']
    if fault != 'view-type':
        entries[abl:abl + 16] = uuid.UUID('bd6928a1-4ce0-a038-4f3a-1495e3eddffb').bytes_le
    for name in ('featenabler_a', 'featenabler_b'):
        index = slots[name]
        start, = struct.unpack_from('<Q', entries, index + 32)
        struct.pack_into('<Q', entries, index + 40, start + 131072 // disk.sector - 1)
    if fault == 'view-hidden':
        struct.pack_into('<Q', entries, abl + 48, 2)
    elif fault == 'view-size':
        end, = struct.unpack_from('<Q', entries, abl + 40)
        struct.pack_into('<Q', entries, abl + 40, end - 1)
    elif fault == 'view-name':
        entries[abl + 56] = ord('x')
    elif fault == 'view-duplicate':
        entries[56:128] = entries[abl + 56:abl + 128]
    primary, backup = bytearray(disk.primary), bytearray(disk.backup)
    primary[2 * disk.sector:2 * disk.sector + len(entries)] = entries
    backup[:len(entries)] = entries
    for region, offset in ((primary, disk.sector), (backup, len(backup) - disk.sector)):
        struct.pack_into('<I', region, offset + 88, zlib.crc32(entries))
        struct.pack_into('<I', region, offset + 16, 0)
        struct.pack_into('<I', region, offset + 16, zlib.crc32(region[offset:offset + 92]))
    return gpt_uefi.gpt.GPT(bytes(primary), bytes(backup), disk.sector, disk.total)


def fixture(lab, fault=None):
    helpers = runpy.run_path(str(HERE / 'test-gpt-uefi.py'))
    disks = []
    for i, (names, count) in enumerate(zip(helpers['NAMES'], (23, 5, 5, 3, 78, 5), strict=True)):
        if i == 4:
            names = names + ['abl_b', 'featenabler_a', 'abl_a', 'featenabler_b']
        labels = names + [f'synthetic_{i}_{n}' for n in range(len(names), count)]
        disk = helpers['fixture'](labels, sector=4096)
        disks.append(boot_layout(disk, fault) if i == 4 else disk)
    data = bytearray(hardware_ids(lab / 'uefi-m2468'))
    for lun, disk in enumerate(disks):
        data.extend(struct.pack('<IQII16s', disk.sector, disk.total, len(disk.primary), len(disk.backup),
                                gpt_uefi.LU_GUIDS[lun]))
        data.extend(disk.primary)
        data.extend(disk.backup)
    return bytes(data), disks


def run(lab, tmp):
    graph = lab / 'uefi-m2468/Common/Mu/MsGraphicsPkg'
    qr = tmp / 'QrEncoderLib'
    runpy.run_path(str(HERE / 'build-gpt-probe.py'))['stage_qr'](lab / 'uefi-m2468', qr)
    mde = lab / 'mu_basecore/MdePkg/Include'
    mock = tmp / 'mock'
    subprocess.run(['/usr/bin/clang', '-std=c11', '-D_DARWIN_C_SOURCE', '-fshort-wchar', '-DMDEPKG_NDEBUG',
                    '-g', '-O1', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    '-I', graph / 'Include', '-I', mde, '-I', mde / 'AArch64', ROOT / 'Mock.c', ROOT / 'Capture.c',
                    qr / 'QrEncoderLib.c', qr / 'QrEncoderTables.c', '-lz', '-o', mock], check=True)
    source, disks = fixture(lab)
    env = dict(os.environ, UBSAN_OPTIONS='halt_on_error=1')
    # The mock supplies no write functions. It aborts if any read is outside the exact GPT ranges.
    bad = {'missing': 2, 'unknown': 2, 'duplicate': 3, 'extra': 3, 'virtual': 3, 'misaligned': 3,
           'changed': 4, 'io': 12, 'media': 12, 'header': 13, 'backup': 15, 'mbr': 15}
    for fault, error in bad.items():
        result = subprocess.run([mock, fault], input=source, capture_output=True, timeout=8, env=env)
        check(result.returncode == error and b'frames=0' in result.stderr and not result.stdout,
              f'{fault}: did not fail closed (exit {result.returncode})')
    print(f'PASS: {len(bad)} faults stopped without a QR frame', flush=True)
    view_errors = {'view-lu': 20, 'view-header': 22, 'view-changed': 23, 'view-hidden': 24, 'view-size': 24,
                   'view-duplicate': 24, 'view-type': 25, 'view-name': 25, 'view-partial': 26}
    for fault, error in view_errors.items():
        bad_disk, _ = fixture(lab, fault)
        result = subprocess.run([mock, fault], input=bad_disk, capture_output=True, timeout=8, env=env)
        check(result.returncode == error and b'frames=0' in result.stderr and not result.stdout,
              f'{fault}: bad view accepted or wrong stop (exit {result.returncode})')
    print(f'PASS: {len(view_errors)} early partition discovery failures stopped safely', flush=True)

    pixels = tmp / 'panels.gray'
    with pixels.open('xb') as output:
        result = subprocess.run([mock, 'video'], input=source, stdout=output, timeout=60, env=env, check=True)
    count, remainder = divmod(pixels.stat().st_size, 1120 * 1120)
    check(1 <= count <= gpt_uefi.MAX_FRAMES and not remainder, 'bad bitmap sequence')
    video = tmp / 'synthetic.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-n', '-f', 'rawvideo', '-pixel_format', 'gray',
                    '-video_size', '1120x1120', '-framerate', '2', '-i', pixels, '-vf',
                    'pad=1264:2780:72:830,scale=632:1390:flags=lanczos,hflip,vflip,fps=6',
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '17', video], check=True, timeout=60)
    out = tmp / 'import'
    subprocess.run([sys.executable, '-I', '-B', HERE / 'gpt_uefi.py', '--video', video, '--out', out],
                   check=True, timeout=150)
    gpt_uefi.load_dump(out)
    for disk, (p, b) in zip(disks, gpt_uefi.PAIRS, strict=True):
        check((out / p).read_bytes() == disk.primary and (out / b).read_bytes() == disk.backup,
              'import differs from input')
    print(f'PASS: {count} Mu QR frames through rotated, scaled H.264; 12/12 GPT regions byte-identical')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lab', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='probe-test-') as work:
        run(args.lab.resolve(strict=True), Path(work))
