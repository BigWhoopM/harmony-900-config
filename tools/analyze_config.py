#!/usr/bin/env python3
"""Analysis: UserConfiguration.xml command structure, header hypotheses, IrProto.bin.

Read-only. Output: findings on stdout + work/analysis_findings.json
"""
import re, json, struct, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(BASE, 'work', 'config_extracted')
x = open(os.path.join(EXT, 'userconfig', 'UserConfiguration.xml')).read()

findings = {}

# ------------------------------------------------------------------
# 1) Commands with Name/Protocol/Code + surrounding <Properties>
# ------------------------------------------------------------------
cmds = re.findall(r'<Command><Name>([^<]*)</Name><Data><Protocol>(\d+)</Protocol><Code>([^<]*)</Code>', x)
findings['n_cmds'] = len(cmds)

# Properties blocks before the <Commands> sections (per device)
props = re.findall(r'<Commands><Properties>(.*?)</Properties>', x)
print('=== <Commands><Properties> blocks (%d) ===' % len(props))
for p in props:
    d = dict(re.findall(r'<Property name="([^"]+)">([^<]*)</Property>', p))
    print(' ', d)
findings['command_props'] = [dict(re.findall(r'<Property name="([^"]+)">([^<]*)</Property>', p)) for p in props]

# ------------------------------------------------------------------
# 2) Header analysis: byte-by-byte comparison Proto0 vs Proto1
# ------------------------------------------------------------------
p0 = [c for c in cmds if c[1] == '0']
p1 = [c for c in cmds if c[1] == '1']
print('\n=== Header comparison ===')
print('Proto0 (%d):' % len(p0), p0[0][2])
print('Proto1 (%d):' % len(p1), p1[0][2])
b0 = bytes.fromhex(p0[0][2][2:])
b1 = bytes.fromhex(p1[0][2][2:])
print('Proto0 Bytes:', ' '.join('%02x' % b for b in b0))
print('Proto1 Bytes:', ' '.join('%02x' % b for b in b1))

# Hypothesis: bytes 2-3 = LE16 PressPreSilence?
print('\nHypothesis bytes2-3 = LE16:')
print('  Proto0: %d  (PressPreSilence of the 1st props group: %s)' % (
    struct.unpack('<H', b0[2:4])[0], findings['command_props'][0].get('PressPreSilence') if findings['command_props'] else '?'))
if len(findings['command_props']) > 1:
    print('  Proto1: %d  (PressPreSilence of the 2nd props group: %s)' % (
        struct.unpack('<H', b1[2:4])[0], findings['command_props'][1].get('PressPreSilence')))

# Are the headers CONSTANT within a protocol?
h0 = set(c[2][:16] for c in p0)
h1 = set(c[2][:16] for c in p1)
print('\nUnique 7-byte prefixes Proto0:', h0)
print('Unique 7-byte prefixes Proto1:', h1)

# Payload analysis: cmd/~cmd relationship
print('\n=== Payload check (cmd ^ 0xff == ?) ===')
bad = 0
for c in p0:
    b = bytes.fromhex(c[2][2:])
    payload = b[8:-1]   # after 8-byte header, before trailer
    if len(payload) == 4 and payload[2] != (payload[1] ^ 0xFF):
        bad += 1
        print('  Proto0 deviation:', c[0], payload.hex())
for c in p1:
    b = bytes.fromhex(c[2][2:])
    payload = b[8:-3]
    if len(payload) == 3 and payload[2] != (payload[1] ^ 0xFF):
        bad += 1
        print('  Proto1 deviation:', c[0], payload.hex())
print('  deviations cmd^ff:', bad)

# Trailer constancy
t0 = set(c[2][-2:] for c in p0)
t1 = set(c[2][-6:] for c in p1)
print('\nTrailer Proto0 (last byte):', t0)
print('Trailer Proto1 (last 3 bytes):', t1)

# ------------------------------------------------------------------
# 3) Parse IrProto.bin
# ------------------------------------------------------------------
print('\n=== IrProto.bin ===')
ip = open(os.path.join(EXT, 'userconfig', 'IrProto.bin'), 'rb').read()
print('Length:', len(ip))
print('Hex:', ip.hex())
h = struct.unpack('<I', ip[0:4])[0]
print('Hash LE32: 0x%08X (expected 0x1DEF313C)' % h)
print('Hash BE32: 0x%08X' % struct.unpack('>I', ip[0:4])[0])

# As LE16 words
w16 = struct.unpack('<%dH' % (len(ip) // 2), ip[:len(ip) // 2 * 2])
print('LE16 words:', ' '.join('%04x' % w for w in w16))

# Search for known timings (Samsung: 4500/560/1690 us; Pronto 38kHz=0x67=103)
targets_us = {4500: '4500us Header', 560: '560us Bit', 1690: '1690us 1-Space'}
for i in range(len(ip) - 1):
    v = struct.unpack('<H', ip[i:i+2])[0]
    if v in targets_us:
        print('  LE16 @%3d = %5d  (%s)' % (i, v, targets_us[v]))
    vb = struct.unpack('>H', ip[i:i+2])[0]
    if vb in targets_us:
        print('  BE16 @%3d = %5d  (%s)' % (i, vb, targets_us[vb]))
# Pronto carrier 103 (0x67)
for i in range(len(ip) - 1):
    v = struct.unpack('<H', ip[i:i+2])[0]
    if v == 103:
        print('  LE16 @%3d = 103 (0x67, Pronto 38kHz carrier?)' % i)

# ------------------------------------------------------------------
# 4) Device structure: Device/blocks overview
# ------------------------------------------------------------------
print('\n=== UserConfiguration.xml structure ===')
# Which <Commands> belongs to which device? Analyze sequence
for m in re.finditer(r'<Device><Id>(\d+)</Id><Type>(\w+)</Type><Manufacturer>([^<]*)</Manufacturer><Model>([^<]*)</Model>', x):
    print('Device @%6d: %s' % (m.start(), m.groups()))
for m in re.finditer(r'<Commands><Properties>', x):
    print('Commands @%6d' % m.start())
for m in re.finditer(r'<Activity>', x):
    print('Activity @%6d' % m.start())

# ------------------------------------------------------------------
with open(os.path.join(BASE, 'work', 'analysis_findings.json'), 'w') as f:
    json.dump(findings, f, indent=2)
print('\nsaved: work/analysis_findings.json')
