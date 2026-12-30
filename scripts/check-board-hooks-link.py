#!/usr/bin/env python3
"""Prove on the host that the board-hooks archive leaves the kernel without chained-fixup imports.

XnuPrelink refuses a kernel whose LC_DYLD_CHAINED_FIXUPS lists imports (kc_image.py: "Chained fixup
imports are not supported"). The kernel declares the board hooks weak_import, and ld64 keeps such a
reference as an import when it binds to a WEAK definition; a strong definition resolves it. This
script compiles the BoardHooks.c text of scripts/build-board-hooks.py, links it into an arm64e
kernel-style image (-static -kernel, chained fixups) together with a referencer that declares every
hook weak_import and takes its address, and reads imports_count of the result.

    python3 scripts/check-board-hooks-link.py

Needs the Command Line Tools (xcrun clang, ld). Exit status 0 when all of this holds:
  1. the referencer alone does not link: ld64 names every hook as undefined (the referencer is real);
  2. a weak definition bound to a weak_import reference comes out as an import on this linker
     (two toy objects; otherwise the next check would prove nothing here);
  3. referencer + BoardHooks.o links, has chained fixups and imports_count == 0.
Nothing here touches a device.
"""
import pathlib
import re
import struct
import subprocess
import sys
import tempfile

SCRIPT = pathlib.Path(__file__).resolve().parent / 'build-board-hooks.py'
LC_DYLD_CHAINED_FIXUPS = 0x80000034
ARCH = 'arm64e'
KERNEL_LINK = ['-nostdlib', '-fapple-kext', '-Wl,-static', '-Wl,-kernel', '-Wl,-add_split_seg_info', '-Wl,-e,__start']
CFLAGS = ['-arch', ARCH, '-ffreestanding', '-fno-common', '-Wall', '-Werror', '-O2']


def imports_count(image):
    """imports_count of LC_DYLD_CHAINED_FIXUPS, or None when the image has no chained fixups."""
    data = pathlib.Path(image).read_bytes()
    if struct.unpack_from('<I', data, 0)[0] != 0xFEEDFACF or struct.unpack_from('<I', data, 4)[0] != 0x0100000C:
        raise SystemExit(f'{image} is not a 64-bit Mach-O')
    position, count = 32, struct.unpack_from('<I', data, 16)[0]
    for _ in range(count):
        command, size = struct.unpack_from('<II', data, position)
        if command == LC_DYLD_CHAINED_FIXUPS:
            offset = struct.unpack_from('<I', data, position + 8)[0]
            return struct.unpack_from('<7I', data, offset)[4]
        position += size
    return None


def clang(*args):
    return subprocess.run(['xcrun', 'clang', *args], capture_output=True, text=True)


def link(work, name, objects):
    """Link a kernel-style image; return (ok, imports or ld's text)."""
    out = work / name
    result = clang('-arch', ARCH, *KERNEL_LINK, '-o', str(out), *objects)
    if result.returncode:
        return False, result.stderr
    return True, imports_count(out)


def main():
    text = SCRIPT.read_text()
    source = re.search(r"SOURCE = r'''(.*?)'''", text, re.S).group(1)
    hooks_block = re.search(r'HOOKS = \[(.*?)\]', text, re.S).group(1)
    hooks = re.findall(r"'([A-Za-z0-9_]+)'", hooks_block)
    functions = set(re.findall(r'^[A-Za-z_][A-Za-z0-9_ *]*?\b([A-Za-z0-9_]+)\([^;{]*\)\s*\{', source, re.M)) & set(hooks)
    objects = [name for name in hooks if name not in functions]
    missing = [name for name in hooks if not re.search(rf'\b{name}\b', source)]
    if missing:
        raise SystemExit('BoardHooks.c does not define: ' + ', '.join(missing))

    # The referencer: every hook weak_import, address taken (ArmCpu.cpp's pattern), functions called.
    lines = ['/* referencer of scripts/check-board-hooks-link.py */']
    for name in hooks:
        if name in functions:
            lines.append(f'__attribute__((weak_import)) extern int {name}(void);')
        else:
            lines.append(f'__attribute__((weak_import)) extern volatile long {name};')
    lines.append('int probe(void) { int r = 0;')
    for name in hooks:
        lines.append(f'  if (&{name}) r += (int)({name}());' if name in functions else f'  if (&{name}) r += (int){name};')
    lines += ['  (void)r;', '  return r;', '}', 'int _start(void) { return probe(); }']

    # The control: a weak_import reference bound to a weak definition must become an import here.
    toy = ['__attribute__((weak_import)) extern int toy_hook(void);',
           'int _start(void) { return &toy_hook ? toy_hook() : 0; }']
    toy_weak = ['__attribute__((weak)) int toy_hook(void) { return 0; }']
    toy_strong = ['int toy_hook(void) { return 0; }']

    with tempfile.TemporaryDirectory(prefix='board-hooks-') as scratch:
        work = pathlib.Path(scratch)
        for name, content in (('BoardHooks.c', source), ('ref.c', '\n'.join(lines) + '\n'), ('toy.c', '\n'.join(toy) + '\n'),
                              ('toy-weak.c', '\n'.join(toy_weak) + '\n'), ('toy-strong.c', '\n'.join(toy_strong) + '\n')):
            (work / name).write_text(content)
            result = clang(*CFLAGS, '-c', str(work / name), '-o', str(work / name.replace('.c', '.o')))
            if result.returncode:
                raise SystemExit(f'{name} does not compile:\n{result.stderr[-2000:]}')

        ok, report = link(work, 'kernel-ref-only', [str(work / 'ref.o')])
        if ok:
            raise SystemExit('the referencer alone must not link: it references every hook weak_import')
        unnamed = [name for name in hooks if f'"{name}"' not in report and f'_{name}"' not in report]
        if unnamed:
            raise SystemExit('the referencer alone must fail to link naming every hook; unnamed: ' + ', '.join(unnamed)
                             + '\n' + report[-1500:])

        ok, report = link(work, 'kernel-toy-weak', [str(work / 'toy.o'), str(work / 'toy-weak.o')])
        if not ok:
            raise SystemExit(f'the toy control does not link:\n{report[-2000:]}')
        if not report:
            raise SystemExit(f'the host linker turns no weak definition into an import (ld: '
                             f'{clang("-Wl,-v").stderr.splitlines()[0] if clang("-Wl,-v").stderr else "?"}); '
                             'imports_count 0 below would prove nothing')
        print(f'control: weak definition bound to a weak_import reference -> imports_count {report}')

        ok, report = link(work, 'kernel-toy-strong', [str(work / 'toy.o'), str(work / 'toy-strong.o')])
        if not ok or report != 0:
            raise SystemExit(f'the strong toy control must link with imports_count 0: {report}')
        print('control: strong definition -> imports_count 0')

        ok, report = link(work, 'kernel-board-hooks', [str(work / 'ref.o'), str(work / 'BoardHooks.o')])
        if not ok:
            raise SystemExit(f'the referencer does not link with BoardHooks.o:\n{report[-2000:]}')
        if report is None:
            raise SystemExit('the linked image has no LC_DYLD_CHAINED_FIXUPS; the linker flags no longer produce chained fixups')
        if report:
            raise SystemExit(f'the board hooks leave {report} chained-fixup import(s): define every hook strongly')
    print(f'PASS: {len(hooks)} board hooks ({len(functions)} functions, {len(objects)} objects) link into a kernel-style '
          f'{ARCH} image with imports_count 0')
    return 0


if __name__ == '__main__':
    sys.exit(main())
