#!/usr/bin/env python3
"""Build a standalone GPT reader in an isolated m2468 lab. No device communication.

    python3 -I scripts/build-gpt-probe.py --lab /private/lab

The lab contains disposable pinned UniXNU, uefi-m2468, mu_basecore and sm8550 checkouts.
The normal board, its FV and the kernel build output are never patched or reused as outputs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

DEVICE = Path(__file__).resolve().parents[1]
SOURCE = DEVICE / 'firmware/gpt-probe'
BOARD = Path('Platforms/Meizu/m2468Pkg')
PROBE = 'M2468GptProbe'
# No automatic GPT repair, filesystem, removable disk, USB mass storage, boot menu or XNU launch.
EXCLUDE = {'DiskIoDxe', 'PartitionDxe', 'Fat', 'EnglishDxe', 'SdccDxe', 'UsbMsdDxe', 'UsbMassStorageDxe',
           'DarwinBoot', 'UniXNU', 'UniXNUDxe', 'UniXNURamDiskDxe', 'BdsDxe', 'MassStorage', 'BootManagerMenuApp',
           'UFPLoader', 'UfsWakeDxe', 'PmicDxe', 'PmicDxeLa', 'SpmiResetDxe'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def replace(text, old, new):
    require(text.count(old) == 1, 'unexpected template: ' + old)
    return text.replace(old, new)


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True, stderr=subprocess.PIPE).strip()


def pinned(path, revision):
    require(path.is_dir() and not path.is_symlink() and (path / '.git').is_dir(), f'need isolated {path.name}')
    require(git(path, 'rev-parse', 'HEAD') == revision, f'{path.name}: wrong source revision')
    require(not git(path, 'diff', '--name-only', '--ignore-submodules=dirty', 'HEAD'), f'{path.name}: modified source')


def driver_list(text, variant):
    lines, modules = [], []
    for line in text.splitlines():
        match = re.match(r'\s*INF\s+(\S+\.inf)\s*(?:#.*)?$', line)
        if match:
            name = Path(match[1]).stem
            modules.append(name)
            if name in EXCLUDE:
                continue
            # E10: vendor drivers need the original firmware partitions before BDS runs.
            if name == 'FeatureEnablerDxe':
                lines.append(f'  INF m2468Pkg/{variant}/{PROBE}.inf')
        lines.append(line)
    for required in ('BdsDxe', 'UFSDxe', 'FeatureEnablerDxe', 'PILDxe'):
        require(modules.count(required) == 1, 'unexpected driver list: ' + required)
    require(modules.index('UFSDxe') < modules.index('FeatureEnablerDxe') < modules.index('PILDxe'),
            'unexpected vendor driver order')
    return '\n'.join(lines) + '\n'


def stage_qr(fw, dest):
    """Use the same private Mu library copy for the FV and for the sanitized host build."""
    source = fw / 'Common/Mu/MsGraphicsPkg/Library/QrEncoderLib'
    dest.mkdir()
    for name in ('QrEncoderLib.inf', 'QrEncoderTables.c', 'QrEncoderTables.h'):
        shutil.copyfile(source / name, dest / name)
    # mu_plus b8d46c7 AddCodeWordBits: an unsigned mask for the 4..16 bit fields, and
    # only the bounds-checked assignment. Do not change the shared or regular board build.
    text = (source / 'QrEncoderLib.c').read_text()
    text = replace(text, 'mask = (-1 << Count);', 'mask = (~(UINTN)0 << Count);')
    text = replace(text, '\n    gCodeWords[pvCwIndex] |= (UINT8)temp;\n', '\n')
    (dest / 'QrEncoderLib.c').write_text(text)


def stage(fw, job, variant):
    """Derive additional DSC/FDF files; leave the production DSC, FDF and driver lists alone."""
    board = fw / BOARD
    pkg = board / variant
    pkg.mkdir()
    relative = f'm2468Pkg/{variant}'
    for name in ('Probe.c', 'Capture.c', 'Capture.h', 'BootViews.c', 'BootViews.h', PROBE + '.inf'):
        shutil.copyfile(SOURCE / name, pkg / name)
    for name in ('APRIORI.inc', 'DXE.inc'):
        text = (board / 'Include' / name).read_text()
        (pkg / name).write_text(driver_list(text, variant))

    config = board / 'Library/ConfigurationMapLib'
    shutil.copyfile(config / 'ConfigurationMapLib.inf', pkg / 'ConfigurationMapLib.inf')
    text = (config / 'ConfigurationMapLib.c').read_text()
    text = replace(text, '{"EnableLogFsSyncInRetail", 0x1}', '{"EnableLogFsSyncInRetail", 0x0}')
    (pkg / 'ConfigurationMapLib.c').write_text(text)
    fdf = (board / 'm2468.fdf').read_text()
    for name in ('APRIORI.inc', 'DXE.inc'):
        fdf = replace(fdf, f'!include Include/{name}', f'!include {relative}/{name}')
    fdf = replace(fdf, '!include Include/RAW.inc', '!include m2468Pkg/Include/RAW.inc')
    fdf = replace(fdf, '!include QcomPkg/Extra.fdf.inc', '# No external boot menu or mass storage applications.')
    start, end = fdf.index('  # UniXNU: boot menu'), fdf.index('  # ACPI')
    require(start < end, 'bad firmware layout')
    (pkg / 'Probe.fdf').write_text(fdf[:start] + fdf[end:])

    dsc = (board / 'm2468.dsc').read_text()
    dsc = replace(dsc, 'Build/m2468Pkg', f'Build/{variant}')
    dsc = replace(dsc, 'm2468Pkg/m2468.fdf', f'{relative}/Probe.fdf')
    dsc = replace(dsc, 'm2468Pkg/Library/ConfigurationMapLib/ConfigurationMapLib.inf',
                  f'{relative}/ConfigurationMapLib.inf')
    # The QR library is noisy at INFO level, which would corrupt the panel while recording.
    dsc = replace(dsc, 'PcdDebugPrintErrorLevel|0x80001846', 'PcdDebugPrintErrorLevel|0x80000000')
    dsc = dsc[:dsc.index('[Components]')]
    stage_qr(fw, pkg / 'QrEncoderLib')
    dsc += f'  QrEncoderLib|{relative}/QrEncoderLib/QrEncoderLib.inf\n'
    dsc += '  FdtLib|MdePkg/Library/BaseFdtLib/BaseFdtLib.inf\n'
    dsc += f'\n[Components]\n  {relative}/{PROBE}.inf\n'
    (pkg / 'Probe.dsc').write_text(dsc)

    device = job / 'device'
    device.mkdir()
    for name in ('configs', 'patches', 'dts', 'package'):
        shutil.copytree(DEVICE / name, device / name)
    (device / 'scripts').mkdir()
    for name in ('fetch-m2468-fdtblob.py', 'build-board-hooks.py'):
        shutil.copyfile(DEVICE / 'scripts' / name, device / 'scripts' / name)
    shutil.copyfile(DEVICE / 'feeds.toml', device / 'feeds.toml')
    board_text = (DEVICE / 'board.toml').read_text()
    board_text = replace(board_text, f'dsc = "{BOARD}/m2468.dsc"', f'dsc = "{BOARD}/{variant}/Probe.dsc"')
    board_text = replace(board_text, 'fd = "Build/m2468Pkg/', f'fd = "Build/{variant}/')
    (device / 'board.toml').write_text(board_text)
    return device


def build(lab):
    lab = lab.resolve(strict=True)
    require(lab != DEVICE.parent and not (lab / '.git').exists(), 'use a separate lab, never the main workspace')
    fw, unixnu, edk2, soc = (lab / x for x in ('uefi-m2468', 'UniXNU', 'mu_basecore', 'sm8550'))
    pins = tomllib.loads((DEVICE / 'configs/companion-pins.toml').read_text())['companion']
    pinned(fw, pins['uefi']['commit'])
    pinned(unixnu, pins['unixnu']['commit'])
    pinned(edk2, git(fw, 'rev-parse', 'HEAD:Mu_Basecore'))
    pinned(soc, tomllib.loads((DEVICE / 'feeds.toml').read_text())['source'][0]['commit'])
    spec = tomllib.loads((DEVICE / 'board.toml').read_text())['firmware']
    for name in spec['submodules']:
        require((fw / name / '.git').exists() and git(fw / name, 'rev-parse', 'HEAD') ==
                git(fw, 'rev-parse', 'HEAD:' + name) and not git(fw / name, 'diff', '--name-only', 'HEAD'),
                'unverified submodule: ' + name)
    blob = spec['fdt_blob']
    require(hashlib.sha256((fw / blob['path']).read_bytes()).hexdigest() == blob['sha256'], 'wrong DTB')
    job = Path(tempfile.mkdtemp(prefix='probe-', dir=lab))
    print('Diagnostic build:', job, flush=True)
    variant = 'GptProbe' + job.name.removeprefix('probe-')
    device = stage(fw, job, variant)
    images = job / 'images'
    images.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith('UNIXNU_')}
    env.update(PYTHONDONTWRITEBYTECODE='1', GIT_TERMINAL_PROMPT='0')
    options = ['-D', device, '--out', job / 'out', '--uefi', fw, '--edk2', edk2,
               '--local-module', f'soc:sm8550={soc}', '--local-module', f'refer:edk2={edk2}']

    def run(step, *args):
        print(step, flush=True)
        with (job / (step + '.log')).open('xb') as log:
            result = subprocess.run(args, cwd=lab, env=env, stdout=log, stderr=subprocess.STDOUT)
        require(result.returncode == 0, f'{step} failed ({result.returncode}); see {step}.log and build logs')

    for step, args in [('defconfig', ['m2468_macos_defconfig']), ('status', []), ('tree', []),
                       ('build', ['firmware', '--target', 'DEBUG'])]:
        run(step, sys.executable, unixnu / 'unixnu', step, *args, *options)
    fd = fw / 'Build' / variant / 'DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd'
    require(fd.stat().st_size == 0x300000, 'unexpected FD size')
    run('bootimg', sys.executable, unixnu / 'unixnu', 'bootimg', *options, '--target', 'DEBUG',
        '--fd', fd, '--ramdisk', fw / 'Resources/ramdisk', '-o', images / 'boot.img')
    shutil.copyfile(fd, images / fd.name)
    files = [images / 'boot.img', images / fd.name]
    (images / 'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n' for f in files))
    run('inspect', sys.executable, '-I', DEVICE / 'scripts/check-images.py', images, '--absent', ','.join(sorted(EXCLUDE)),
        '--present', PROBE + ',UFSDxe,SimpleFbDxe')
    report = json.loads((job / 'inspect.log').read_text())
    require(report['fd']['matches_artifact'] and report['boot']['header_version'] == 4 and
            report['boot']['ramdisk_size'] == 5 and report['boot']['size'] <= 96 * 2**20, 'invalid boot envelope')
    order = report['apriori_dxe']
    expected = ['UFSDxe', PROBE, 'FeatureEnablerDxe', 'PILProxyDxe', 'PILDxe']
    require([name for name in order if name in expected] == expected and
            all(report['modules'].count(name) == 1 for name in expected), 'invalid UFS / views / PIL dispatch order')
    module = fd.parents[1] / 'AARCH64' / 'm2468Pkg' / variant / PROBE / 'OUTPUT'
    libraries = (module / 'static_library_files.lst').read_text().splitlines()
    qr, = [Path(name.strip().strip('"')) for name in libraries if 'QrEncoderLib.lib' in name]
    require(qr.is_file() and qr.resolve().is_relative_to(module.parents[1].resolve()), 'wrong QR library input')
    symbols = (module / f'{PROBE}.map').read_text()
    require('ProbeEntry' in symbols and 'ReadGpt' in symbols and not any(s in symbols for s in
            ('PartitionRestoreGptTable', 'SetVariable', 'DiskIoWriteDisk', 'PartitionWriteBlocks')),
            'unexpected diagnostic link map')
    print('Host checked:', report['module_count'], 'modules;', report['boot']['size'], 'bytes;',
          report['files']['boot.img']['sha256'])
    print('Not device tested. No image was sent to a phone.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--lab', type=Path, required=True)
    try:
        build(parser.parse_args().lab)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f'STOP: {error}')
