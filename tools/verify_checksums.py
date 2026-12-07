#!/usr/bin/env python3
"""Checksummen-Verifikation für das Harmony-900-Konfigurationsformat.

Testet:
  1. ZIP-CRC32 aller Einträge (Standard)
  2. platformconfig/*.crc (1 Byte): Summe? XOR? CRC-8-Varianten?
  3. IrProto.bin Hash (LE32 0x1DEF313C): CRC32/XOR/Summe über Teilstücke?
  4. .version-Datei (Text)

Output: work/checksum_findings.json + stdout
"""
import os, json, zipfile, zlib, struct, itertools

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(BASE, 'work', 'config_extracted')
ZIP = os.path.join(BASE, 'work', 'config_copy.bin')

out = {}

# ------------------------------------------------------------------
# 1) ZIP-CRC32
# ------------------------------------------------------------------
print('=== 1) ZIP-CRC32 ===')
zf = zipfile.ZipFile(ZIP)
bad = zf.testzip()
print('testzip():', bad if bad else 'alle Einträge OK')
out['zip_ok'] = bad is None
crcs = {}
for info in zf.infolist():
    crcs[info.filename] = '%08x' % info.CRC
out['zip_crc32'] = crcs
print('Einträge:', len(crcs))

# ------------------------------------------------------------------
# 2) platformconfig .crc (1 Byte)
# ------------------------------------------------------------------
print('\n=== 2) platformconfig .crc ===')
pc = os.path.join(EXT, 'platformconfig')
def crc8_variants(data):
    """Variante: poly-8 mit/ohne init/xorout, MSB/LSB-first."""
    res = {}
    for poly in (0x07, 0x31, 0x8C, 0x9B, 0x1D, 0x39, 0x2F, 0xA7):
        for init in (0x00, 0xFF):
            # MSB-first
            c = init
            for b in data:
                c ^= b
                for _ in range(8):
                    c = ((c << 1) ^ poly) & 0xFF if c & 0x80 else (c << 1) & 0xFF
            res['msb_p%02x_i%02x' % (poly, init)] = c
            # LSB-first
            c = init
            for b in data:
                c ^= b
                for _ in range(8):
                    c = (c >> 1) ^ poly if c & 1 else c >> 1
                    c &= 0xFF
            res['lsb_p%02x_i%02x' % (poly, init)] = c
    return res

crc_findings = {}
for fn in sorted(os.listdir(pc)):
    if fn.endswith('.crc'):
        base = fn[:-4]
        target = os.path.join(pc, fn)
        src = os.path.join(pc, base)
        with open(target, 'rb') as f:
            expect = f.read()
        if not os.path.exists(src):
            print('  %s: Quelldatei %s fehlt!' % (fn, base))
            crc_findings[fn] = {'error': 'source missing'}
            continue
        with open(src, 'rb') as f:
            data = f.read()
        expect_b = expect[0] if len(expect) == 1 else None
        cands = {
            'sum&0xff': sum(data) & 0xFF,
            'sum>>8^sum&0xff': (sum(data) >> 8) ^ (sum(data) & 0xFF),
            'xor': __import__('functools').reduce(lambda a, b: a ^ b, data, 0),
            'crc32&0xff': zlib.crc32(data) & 0xFF,
            'crc32>>8&0xff': (zlib.crc32(data) >> 8) & 0xFF,
            'crc32>>16&0xff': (zlib.crc32(data) >> 16) & 0xFF,
            'crc32>>24&0xff': (zlib.crc32(data) >> 24) & 0xFF,
            'adler&0xff': zlib.adler32(data) & 0xFF,
            'len&0xff': len(data) & 0xFF,
            'first_byte': data[0],
            'last_byte': data[-1],
        }
        cands.update(crc8_variants(data))
        match = [k for k, v in cands.items() if v == expect_b]
        crc_findings[fn] = {'expect': expect.hex(), 'src_len': len(data),
                            'matches': match, 'candidates': {k: '%02x' % v for k, v in cands.items()}}
        print('  %s: expect=%s src=%dB matches=%s' % (fn, expect.hex(), len(data), match if match else 'KEINE'))

out['platform_crc'] = crc_findings

# ------------------------------------------------------------------
# 3) IrProto.bin Hash
# ------------------------------------------------------------------
print('\n=== 3) IrProto.bin Hash 0x1DEF313C ===')
ip = open(os.path.join(EXT, 'userconfig', 'IrProto.bin'), 'rb').read()
target = struct.unpack('<I', ip[0:4])[0]
target_be = struct.unpack('>I', ip[0:4])[0]
print('Hash (als LE32 gelesen): 0x%08X / (als Bytes: %s)' % (target, ip[:4].hex()))
cands = {}
for name, data in [
    ('crc32(ip[4:])', zlib.crc32(ip[4:])),
    ('crc32(ip[8:])', zlib.crc32(ip[8:])),
    ('crc32(ip)', zlib.crc32(ip)),
    ('crc32(ip[4:])&0xffffffff', zlib.crc32(ip[4:]) & 0xFFFFFFFF),
    ('adler(ip[4:])', zlib.adler32(ip[4:])),
    ('adler(ip[8:])', zlib.adler32(ip[8:])),
]:
    cands[name] = '0x%08X' % (data & 0xFFFFFFFF)
    if (data & 0xFFFFFFFF) == target or (data & 0xFFFFFFFF) == target_be:
        print('  MATCH:', name)
# XOR/Summe über alle Bytes
xor_all = 0
for b in ip: xor_all ^= b
sum_all = sum(ip) & 0xFFFFFFFF
cands['xor_all'] = '0x%08X' % xor_all
cands['sum_all'] = '0x%08X' % sum_all
print('  xor_all=0x%08X sum_all=0x%08X (Vergleich: 0x%08X)' % (xor_all, sum_all, target))
# CRC32 über Teilstücke (vielleicht Hash über die 2 Protokoll-Einträge getrennt)
out['irproto_hash'] = {'target_le': '0x%08X' % target, 'candidates': cands}

# ------------------------------------------------------------------
# 4) .version / .preinstall / .postinstall
# ------------------------------------------------------------------
print('\n=== 4) Meta-Dateien ===')
for fn in ('.version', '.preinstall', '.postinstall'):
    p = os.path.join(EXT, fn)
    with open(p, 'rb') as f:
        d = f.read()
    print('  %s (%dB): %r' % (fn, len(d), d[:60]))
out['meta'] = {fn: open(os.path.join(EXT, fn), 'rb').read().hex() for fn in ('.version',)}

# ------------------------------------------------------------------
# 5) SsIr.bin Struktur (8 Bytes) im Vergleich zu IrProto.bin-Einträgen
# ------------------------------------------------------------------
print('\n=== 5) SsIr.bin ===')
ss = open(os.path.join(EXT, 'userconfig', 'SsIr.bin'), 'rb').read()
print('  SsIr.bin:', ss.hex())
print('  IrProto.bin Anfang:', ip[:24].hex())
out['ssir'] = ss.hex()

with open(os.path.join(BASE, 'work', 'checksum_findings.json'), 'w') as f:
    json.dump(out, f, indent=2, default=str)
print('\ngespeichert: work/checksum_findings.json')