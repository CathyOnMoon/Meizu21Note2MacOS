#!/usr/bin/env python3
"""Offline check of a UniXNU firmware-tier artifact directory for the m2468 port (Python 3.8+, stdlib only).

Verifies SHA256SUMS, parses the Android boot image, splits gzip(BootShim + FD), walks the
firmware volumes of the FD (including the LZMA-compressed FVMAIN) and lists every module
with its UI name plus the DXE apriori order, so a change to DXE.inc / APRIORI.inc can be
confirmed in the artifact before it is flashed. Nothing here touches a device.

    scripts/check-images.py <artifact dir> [--absent Name,Name] [--present Name,Name] [--json out]

Exit status 0 when SHA256SUMS verifies and the --absent / --present expectations hold.
"""
import argparse, hashlib, json, lzma, pathlib, struct, sys, zlib

LZMA_GUID = struct.pack('<IHH', 0xEE4E5898, 0x3914, 0x4259) + bytes.fromhex('9D6EDC7BD79403CF')
# edk2's `APRIORI DXE` / `APRIORI PEI` both write gAprioriGuid; the PI spec's separate DXE apriori GUID is kept as well.
APRIORI_GUIDS = {struct.pack('<IHH', 0xFC510EE7, 0xFFDC, 0x11D4) + bytes.fromhex('BD410080C73C8881'),
                struct.pack('<IHH', 0x5CEE5D31, 0x8D1A, 0x4D3A) + bytes.fromhex('9C6F14C81C636843')}
FD_SIZE = 0x300000
FILE_TYPES = {0x01: 'RAW', 0x02: 'FREEFORM', 0x03: 'SEC', 0x04: 'PEI_CORE', 0x05: 'DXE_CORE', 0x06: 'PEIM',
              0x07: 'DRIVER', 0x08: 'PEIM_DRIVER', 0x09: 'APPLICATION', 0x0A: 'SMM', 0x0B: 'FV_IMAGE',
              0x0C: 'SMM_DXE', 0x0D: 'SMM_CORE', 0xF0: 'PAD'}
FILE_TYPES_WITH_SECTIONS = (0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D)
SECTION = {'COMPRESSION': 0x01, 'GUID_DEFINED': 0x02, 'PE32': 0x10, 'TE': 0x12, 'DXE_DEPEX': 0x13,
           'VERSION': 0x14, 'USER_INTERFACE': 0x15, 'FV_IMAGE': 0x17}

ITEMS = []      # flat stream of ('file', guid, type) / ('ui', name) / ('pe32', size) / ('apriori', guids)
NOTES = []


def guid_str(b):
    d1, d2, d3 = struct.unpack('<IHH', b[:8])
    return f'{d1:08X}-{d2:04X}-{d3:04X}-{b[8]:02X}{b[9]:02X}-' + ''.join(f'{x:02X}' for x in b[10:16])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def lzma_unpack(payload):
    """EFI LZMA GUIDED section payload: 5 props bytes, 8 compressed-size bytes, LZMA1 stream."""
    props = payload[:5]
    csize = struct.unpack_from('<Q', payload, 5)[0]
    stream = payload[13:13 + csize] if csize else payload[13:]
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(props + b'\xFF' * 8 + stream)


def parse_sections(data):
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
        if stype == SECTION['USER_INTERFACE']:
            ITEMS.append(('ui', body.decode('utf-16-le', 'replace').rstrip('\0')))
        elif stype == SECTION['PE32']:
            ITEMS.append(('pe32', len(body)))
        elif stype == SECTION['FV_IMAGE']:
            parse_fv(body)
        elif stype == SECTION['COMPRESSION']:
            ulen, ctype = struct.unpack_from('<IB', body, 0)
            if ctype == 0:
                parse_sections(body[5:5 + ulen])
            else:
                NOTES.append(f'compression type {ctype} not opened')
        elif stype == SECTION['GUID_DEFINED']:
            guid = body[:16]
            offset, attributes = struct.unpack_from('<HH', body, 16)
            payload = body[offset - 4:]                  # DataOffset counts from the section header, body starts 4 bytes in
            if guid == LZMA_GUID:
                plain = lzma_unpack(payload)
                NOTES.append(f'lzma {len(payload) - 13} -> {len(plain)} bytes')
                parse_fv(plain)
            elif attributes & 0x01:
                NOTES.append(f'guided section {guid_str(guid)} needs processing')
            else:
                parse_sections(payload)
        pos += (size + 3) & ~3


def parse_fv_files(fv):
    attributes = struct.unpack_from('<I', fv, 0x2C)[0]
    polarity = 0xFF if attributes & 0x800 else 0
    pos = struct.unpack_from('<H', fv, 0x30)[0]
    ext = struct.unpack_from('<H', fv, 0x34)[0]          # extended header (FV name) sits between the header and the first file
    if ext:
        pos = (ext + struct.unpack_from('<I', fv, ext + 16)[0] + 7) & ~7
    while pos + 24 <= len(fv) and fv[pos:pos + 16] != b'\xFF' * 16:
        name = fv[pos:pos + 16]
        ftype = fv[pos + 18]                                     # Name(16) IntegrityCheck(2) Type Attributes Size[3] State
        size = int.from_bytes(fv[pos + 20:pos + 23], 'little')
        state = fv[pos + 23] ^ polarity
        hsz = 24
        if size == 0xFFFFFF:
            size = struct.unpack_from('<Q', fv, pos + 24)[0]
            hsz = 32
        if size < hsz or pos + size > len(fv):
            break
        body = fv[pos + hsz:pos + size]
        # EFI_FFS_FILE_STATE bits (construction, header valid, data valid) are inverted when the erase polarity is 1;
        # `state` above is already polarity-adjusted, so all three bits must read 1.
        if state & 0x07 == 0x07 and ftype != 0xF0:
            ITEMS.append(('file', guid_str(name), FILE_TYPES.get(ftype, hex(ftype)), bytes(name)))
            if name in APRIORI_GUIDS:
                ITEMS.append(('apriori', bytes(body)))
            if ftype in FILE_TYPES_WITH_SECTIONS:
                parse_sections(body)
        pos = (pos + size + 7) & ~7


def parse_fv(data):
    pos = data.find(b'_FVH')
    while pos != -1:
        start = pos - 0x28
        fvlen = struct.unpack_from('<Q', data, start + 0x20)[0] if start >= 0 else 0
        hlen = struct.unpack_from('<H', data, start + 0x30)[0] if start >= 0 else 0
        if fvlen and 0x38 <= hlen <= fvlen and start + fvlen <= len(data):
            parse_fv_files(data[start:start + fvlen])
            pos = data.find(b'_FVH', start + fvlen)
        else:
            pos = data.find(b'_FVH', pos + 1)


def analyze(directory):
    d = pathlib.Path(directory)
    report = {'dir': str(d), 'sha256_ok': True}
    for line in (d / 'SHA256SUMS').read_text().splitlines():
        if line.strip():
            want, name = line.split(None, 1)
            name = name.lstrip('*').strip()
            f = d / name
            got = sha256_file(f) if f.is_file() else None
            report.setdefault('files', {})[name] = {'size': f.stat().st_size if f.is_file() else None, 'sha256': got, 'ok': got == want}
            report['sha256_ok'] &= got == want

    boot = (d / 'boot.img').read_bytes()
    version = boot[40]
    if version >= 3:   # v3/v4: kernel_size, ramdisk_size, os_version, header_size, reserved[4], header_version, cmdline
        ksize, rsize, hsize = struct.unpack_from('<II4xI', boot, 8)
        second, page = None, 4096          # no page-size field; UniXNU writes DEFAULTS pagesize 4096
    else:              # v0-v2: kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size, ..., page_size @36, header_size @1608
        ksize, rsize, second = struct.unpack_from('<I4xII', boot, 8)
        page = struct.unpack_from('<I', boot, 36)[0]
        hsize = struct.unpack_from('<I', boot, 1608)[0]
    kernel_off = (hsize + page - 1) // page * page
    ramdisk_off = (kernel_off + ksize + page - 1) // page * page
    report['boot'] = {'size': len(boot), 'magic': boot[:8].decode('latin1'), 'header_version': version,
                      'kernel_size': ksize, 'ramdisk_size': rsize, 'second_size': second, 'page_size': page, 'header_size': hsize,
                      'kernel_offset': kernel_off, 'ramdisk': boot[ramdisk_off:ramdisk_off + rsize].decode('latin1')}
    raw = zlib.decompressobj(31).decompress(boot[kernel_off:kernel_off + ksize])
    fd_off = len(raw) - FD_SIZE
    if fd_off < 0 or raw[fd_off + 0x28:fd_off + 0x2C] != b'_FVH':
        fd_off = next((o for o in range(0, 0x4000, 8) if raw[o + 0x28:o + 0x2C] == b'_FVH'), -1)
    fd = raw[fd_off:]
    report['kernel'] = {'decompressed': len(raw), 'shim_bytes': fd_off}
    report['fd'] = {'size': len(fd), 'sha256': hashlib.sha256(fd).hexdigest()}
    if (d / 'SILICIUM_UEFI.fd').is_file():
        report['fd']['matches_artifact'] = sha256_file(d / 'SILICIUM_UEFI.fd') == report['fd']['sha256']

    ITEMS.clear()
    NOTES.clear()
    parse_fv(fd)
    modules, current, apriori = [], None, None
    for it in ITEMS:
        if it[0] == 'file':
            current = {'guid': it[1], 'raw': it[3], 'type': it[2], 'name': None, 'pe32': 0}
            modules.append(current)
        elif current is not None and it[0] == 'ui' and current['name'] is None:
            current['name'] = it[1]
        elif current is not None and it[0] == 'pe32':
            current['pe32'] += it[1]
        elif it[0] == 'apriori':
            apriori = it[1]
    # The apriori list is aligned to the offset at which most of its 16-byte entries are file GUIDs of the volume.
    known = {m['raw']: m['name'] or m['guid'] for m in modules}
    apriori_names = None
    if apriori is not None:
        best_shift, best = 0, -1
        for shift in range(16):
            entries = [apriori[shift + 16 * i:shift + 16 * i + 16] for i in range((len(apriori) - shift) // 16)]
            hits = sum(e in known for e in entries)
            if hits > best:
                best_shift, best = shift, hits
        entries = [apriori[best_shift + 16 * i:best_shift + 16 * i + 16] for i in range((len(apriori) - best_shift) // 16)]
        apriori_names = [known.get(e, guid_str(e)) for e in entries]
    names = [m['name'] or m['guid'] for m in modules]
    report.update(module_count=len(modules), modules=names,
                  drivers={m['name']: m['pe32'] for m in modules if m['type'] in ('DRIVER', 'DXE_CORE', 'APPLICATION', 'SEC') and m['name']})
    if apriori_names is not None:
        report['apriori_dxe'] = apriori_names
    report['notes'] = list(NOTES)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--absent', default='', help='UI names that must not be in the volume')
    ap.add_argument('--present', default='', help='UI names that must be in the volume')
    ap.add_argument('--json')
    a = ap.parse_args()
    report = analyze(a.dir)
    absent = [s for s in a.absent.split(',') if s]
    present = [s for s in a.present.split(',') if s]
    report['absent_ok'] = all(s not in report['modules'] for s in absent)
    report['present_ok'] = all(s in report['modules'] for s in present)
    checks = [report['sha256_ok'], report['absent_ok'], report['present_ok']]
    if 'apriori_dxe' in report:
        # Only absence is asserted here: most drivers are dispatched normally and never appear in the apriori list.
        report['apriori_absent_ok'] = all(s not in report['apriori_dxe'] for s in absent)
        checks.append(report['apriori_absent_ok'])
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0 if all(checks) else 1


if __name__ == '__main__':
    sys.exit(main())
