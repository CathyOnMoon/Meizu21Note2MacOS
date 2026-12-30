#!/usr/bin/env python3
"""Inspect one module of a UniXNU firmware artifact offline: its FFS type, sections, the DEPEX
opcodes with the pushed GUIDs, and the well-known GUIDs that occur in its PE32 / TE image.

    python3 scripts/inspect-module.py <artifact dir> <module UI name substring> [--pe-strings]

Nothing here touches a device; it only reads the downloaded boot.img."""
import pathlib, re, struct, sys, zlib

LZMA_GUID = struct.pack('<IHH', 0xEE4E5898, 0x3914, 0x4259) + bytes.fromhex('9D6EDC7BD79403CF')
SEC = {'COMPRESSION': 0x01, 'GUID_DEFINED': 0x02, 'PE32': 0x10, 'PIC': 0x11, 'TE': 0x12, 'DXE_DEPEX': 0x13,
       'VERSION': 0x14, 'USER_INTERFACE': 0x15, 'COMPATIBILITY16': 0x16, 'FV_IMAGE': 0x17, 'FREEFORM_SUBTYPE_GUID': 0x18,
       'RAW': 0x19, 'PEI_DEPEX': 0x1B, 'SMM_DEPEX': 0x1C}
DEPEX = {0x00: 'BEFORE', 0x01: 'AFTER', 0x02: 'PUSH', 0x03: 'AND', 0x04: 'OR', 0x05: 'NOT', 0x06: 'TRUE', 0x07: 'FALSE', 0x08: 'END', 0x09: 'SOR'}
KNOWN = {
    '387477C2-69C7-11D2-8E39-00A0C969723B': 'SimpleTextIn/SimpleTextOut',
    'DD9E7534-7762-4698-8C14-F58517A625AA': 'SimpleTextInputEx',
    '09576E91-6D3F-11D2-8E39-00A0C969723B': 'DevicePath',
    'D7F58A0E-BED2-4B5A-BB43-8AB23DD0E2B0': 'KeypadDevicePath (BootDevices.h)',
    '964E5B21-6459-11D2-8E39-00A0C969723B': 'BlockIo',
    '964E5B22-6459-11D2-8E39-00A0C969723B': 'SimpleFileSystem',
    '9042A9DE-23DC-4A38-96FB-7ADED080516A': 'GraphicsOutput',
    '2F707EBB-4A1A-11D4-9A38-0090273FC14D': 'SimplePointer',
    'A19832B9-AC25-11D3-9A2D-0090273FC14D': 'SimpleNetwork',
    '5B1B31A1-9562-11D2-8E3F-00A0C969723B': 'LoadedImage',
    'BC62157E-3E33-4FEC-9920-2D3B36D750DF': 'LoadedImageDevicePath',
    '18A031AB-B443-4D1A-A5C0-0C09261E9F71': 'DriverBinding',
    '6A7A5CFF-E8D9-4F70-BADA-75AB3025CE14': 'ComponentName2',
    'EB9D2D31-2D88-11D3-9A16-0090273FC14D': 'Smbios',
    '0379BE4E-D706-437D-B037-EDB82FB772A4': 'DevicePathUtilities',
    '8B843E20-8132-4852-90CC-551A4E4A7F1C': 'DevicePathToText',
    '05C99A21-C70F-4AD2-8A5F-35DF3343F51E': 'DevicePathFromText',
    '27CFAC87-46CC-11D4-9A38-0090273FC14D': 'RealTimeClockArch',
    '27CFAC88-46CC-11D4-9A38-0090273FC14D': 'RealTimeClock',
    '26BACCB1-6F42-11D4-BCE7-0080C73C8881': 'CpuArch',
    '26BACCB2-6F42-11D4-BCE7-0080C73C8881': 'TimerArch',
    '26BACCB3-6F42-11D4-BCE7-0080C73C8881': 'BdsArch',
    '665E3FF6-46CC-11D4-9A38-0090273FC14D': 'WatchdogTimerArch',
    'B7DFB4E1-052F-449F-87BE-9818FC91B733': 'RuntimeArch',
    'FFE06BDD-6107-46A6-7BB2-5A9C7EC5275C': 'AcpiTable',
    'D3B36F2C-D551-11D4-9A46-0090273FC14D': 'DiskIo',
    '8B843E20-8132-4852-90CC-551A4E4A7F1C': 'DevicePathToText',
}


def guid_str(b):
    d1, d2, d3 = struct.unpack('<IHH', b[:8])
    return f'{d1:08X}-{d2:04X}-{d3:04X}-{b[8]:02X}{b[9]:02X}-' + ''.join(f'{x:02X}' for x in b[10:16])


def lzma_unpack(payload):
    import lzma
    props = payload[:5]
    csize = struct.unpack_from('<Q', payload, 5)[0]
    stream = payload[13:13 + csize] if csize else payload[13:]
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(props + b'\xFF' * 8 + stream)


FILES = []   # (name, type, body)


def walk_sections(data, out):
    pos = 0
    while pos + 4 <= len(data):
        size = int.from_bytes(data[pos:pos + 3], 'little')
        stype = data[pos + 3]
        hdr = 4
        if size == 0xFFFFFF:
            size = struct.unpack_from('<I', data, pos + 4)[0]
            hdr = 8
        if size < hdr or pos + size > len(data):
            break
        body = data[pos + hdr:pos + size]
        if stype == SEC['GUID_DEFINED']:
            guid = body[:16]
            offset = struct.unpack_from('<H', body, 16)[0]
            payload = body[offset - 4:]
            if guid == LZMA_GUID:
                walk_fv(lzma_unpack(payload))
            else:
                walk_sections(payload, out)
        elif stype == SEC['COMPRESSION']:
            ulen, ctype = struct.unpack_from('<IB', body, 0)
            if ctype == 0:
                walk_sections(body[5:5 + ulen], out)
        elif stype == SEC['FV_IMAGE']:
            walk_fv(body)
        else:
            out.append((stype, body))
        pos += (size + 3) & ~3


def walk_fv(fv):
    start = fv.find(b'_FVH') - 0x28
    fvlen = struct.unpack_from('<Q', fv, start + 0x20)[0]
    fv = fv[start:start + fvlen]
    attributes = struct.unpack_from('<I', fv, 0x2C)[0]
    polarity = 0xFF if attributes & 0x800 else 0
    pos = struct.unpack_from('<H', fv, 0x30)[0]
    ext = struct.unpack_from('<H', fv, 0x34)[0]
    if ext:
        pos = (ext + struct.unpack_from('<I', fv, ext + 16)[0] + 7) & ~7
    while pos + 24 <= len(fv) and fv[pos:pos + 16] != b'\xFF' * 16:
        ftype = fv[pos + 18]
        size = int.from_bytes(fv[pos + 20:pos + 23], 'little')
        state = fv[pos + 23] ^ polarity
        hsz = 24
        if size == 0xFFFFFF:
            size = struct.unpack_from('<Q', fv, pos + 24)[0]
            hsz = 32
        if size < hsz or pos + size > len(fv):
            break
        body = fv[pos + hsz:pos + size]
        if state & 0x07 == 0x07 and ftype not in (0xF0,):
            out = []
            if ftype in (0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D):
                walk_sections(body, out)
            ui = next((b.decode('utf-16-le', 'replace').rstrip('\0') for t, b in out if t == SEC['USER_INTERFACE']), None)
            FILES.append((ui or guid_str(fv[pos:pos + 16]), ftype, out))
        pos = (pos + size + 7) & ~7


def main():
    d, want = pathlib.Path(sys.argv[1]), sys.argv[2].lower()
    strings = '--pe-strings' in sys.argv
    boot = (d / 'boot.img').read_bytes()
    ksize, _, _ = struct.unpack_from('<II4xI', boot, 8)
    raw = zlib.decompressobj(31).decompress(boot[4096:4096 + ksize])
    walk_fv(raw[-0x300000:])
    for name, ftype, out in FILES:
        if want not in name.lower():
            continue
        print(f'== {name}  (FFS type 0x{ftype:02X})')
        for stype, body in out:
            label = next((k for k, v in SEC.items() if v == stype), hex(stype))
            line = f'   section {label:<18} {len(body):>7} bytes'
            if stype == SEC['DXE_DEPEX']:
                p = 0
                ops = []
                while p < len(body):
                    op = body[p]
                    p += 1
                    if op in (0x00, 0x01, 0x02):
                        g = guid_str(body[p:p + 16]); p += 16
                        ops.append(f'{DEPEX.get(op, hex(op))}({KNOWN.get(g, g)})')
                    else:
                        ops.append(DEPEX.get(op, hex(op)))
                        if op == 0x08:
                            break
                line += '   ' + ' '.join(ops)
            if stype in (SEC['PE32'], SEC['TE']):
                def pack(g):
                    return struct.pack('<IHH', int(g[:8], 16), int(g[9:13], 16), int(g[14:18], 16)) + bytes.fromhex(g[19:23] + g[24:36])
                found = sorted({KNOWN[g] for g in KNOWN if pack(g) in body})
                line += f'   known GUIDs: {found}'
                if stype == SEC['PE32']:
                    # .pdb name of the image (debug directory)
                    m = re.search(rb'[A-Za-z0-9_\-\.]+\.pdb', body)
                    if m:
                        line += f'   pdb={m.group(0).decode()}'
                if strings:
                    txt = re.findall(rb'[\x20-\x7e]{6,}', body)
                    for t in txt[:60]:
                        print('      |', t.decode()[:110])
            if stype == SEC['USER_INTERFACE']:
                continue
            print(line)


main()
