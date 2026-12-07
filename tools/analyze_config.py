#!/usr/bin/env python3
"""Analyse: UserConfiguration.xml Command-Struktur, Header-Hypothesen, IrProto.bin.

Read-only. Ausgabe: findings auf stdout + work/analysis_findings.json
"""
import re, json, struct, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(BASE, 'work', 'config_extracted')
x = open(os.path.join(EXT, 'userconfig', 'UserConfiguration.xml')).read()

findings = {}

# ------------------------------------------------------------------
# 1) Commands mit Name/Protocol/Code + umgebende <Properties>
# ------------------------------------------------------------------
cmds = re.findall(r'<Command><Name>([^<]*)</Name><Data><Protocol>(\d+)</Protocol><Code>([^<]*)</Code>', x)
findings['n_cmds'] = len(cmds)

# Properties-Blöcke vor den <Commands>-Sektionen (pro Gerät)
props = re.findall(r'<Commands><Properties>(.*?)</Properties>', x)
print('=== <Commands><Properties> Blöcke (%d) ===' % len(props))
for p in props:
    d = dict(re.findall(r'<Property name="([^"]+)">([^<]*)</Property>', p))
    print(' ', d)
findings['command_props'] = [dict(re.findall(r'<Property name="([^"]+)">([^<]*)</Property>', p)) for p in props]

# ------------------------------------------------------------------
# 2) Header-Analyse: Byte-für-Byte-Vergleich Proto0 vs Proto1
# ------------------------------------------------------------------
p0 = [c for c in cmds if c[1] == '0']
p1 = [c for c in cmds if c[1] == '1']
print('\n=== Header-Vergleich ===')
print('Proto0 (%d):' % len(p0), p0[0][2])
print('Proto1 (%d):' % len(p1), p1[0][2])
b0 = bytes.fromhex(p0[0][2][2:])
b1 = bytes.fromhex(p1[0][2][2:])
print('Proto0 Bytes:', ' '.join('%02x' % b for b in b0))
print('Proto1 Bytes:', ' '.join('%02x' % b for b in b1))

# Hypothese: Bytes 2-3 = LE16 PressPreSilence?
print('\nHypothese Bytes2-3 = LE16:')
print('  Proto0: %d  (PressPreSilence der 1. Props-Gruppe: %s)' % (
    struct.unpack('<H', b0[2:4])[0], findings['command_props'][0].get('PressPreSilence') if findings['command_props'] else '?'))
if len(findings['command_props']) > 1:
    print('  Proto1: %d  (PressPreSilence der 2. Props-Gruppe: %s)' % (
        struct.unpack('<H', b1[2:4])[0], findings['command_props'][1].get('PressPreSilence')))

# Sind die Header innerhalb eines Protokols KONSTANT?
h0 = set(c[2][:16] for c in p0)
h1 = set(c[2][:16] for c in p1)
print('\nEindeutige 7-Byte-Präfixe Proto0:', h0)
print('Eindeutige 7-Byte-Präfixe Proto1:', h1)

# Payload-Analyse: cmd/~cmd-Beziehung
print('\n=== Payload-Check (cmd ^ 0xff == ?) ===')
bad = 0
for c in p0:
    b = bytes.fromhex(c[2][2:])
    payload = b[8:-1]   # nach 8-Byte-Header, vor Trailer
    if len(payload) == 4 and payload[2] != (payload[1] ^ 0xFF):
        bad += 1
        print('  Proto0 Abweichung:', c[0], payload.hex())
for c in p1:
    b = bytes.fromhex(c[2][2:])
    payload = b[8:-3]
    if len(payload) == 3 and payload[2] != (payload[1] ^ 0xFF):
        bad += 1
        print('  Proto1 Abweichung:', c[0], payload.hex())
print('  Abweichungen cmd^ff:', bad)

# Trailer-Konstanz
t0 = set(c[2][-2:] for c in p0)
t1 = set(c[2][-6:] for c in p1)
print('\nTrailer Proto0 (letztes Byte):', t0)
print('Trailer Proto1 (letztes 3 Byte):', t1)

# ------------------------------------------------------------------
# 3) IrProto.bin parsen
# ------------------------------------------------------------------
print('\n=== IrProto.bin ===')
ip = open(os.path.join(EXT, 'userconfig', 'IrProto.bin'), 'rb').read()
print('Laenge:', len(ip))
print('Hex:', ip.hex())
h = struct.unpack('<I', ip[0:4])[0]
print('Hash LE32: 0x%08X (erwartet 0x1DEF313C)' % h)
print('Hash BE32: 0x%08X' % struct.unpack('>I', ip[0:4])[0])

# Als LE16-Woerter
w16 = struct.unpack('<%dH' % (len(ip) // 2), ip[:len(ip) // 2 * 2])
print('LE16-Woerter:', ' '.join('%04x' % w for w in w16))

# Suche nach bekannten Timings (Samsung: 4500/560/1690 us; Pronto 38kHz=0x67=103)
targets_us = {4500: '4500us Header', 560: '560us Bit', 1690: '1690us 1-Space'}
for i in range(len(ip) - 1):
    v = struct.unpack('<H', ip[i:i+2])[0]
    if v in targets_us:
        print('  LE16 @%3d = %5d  (%s)' % (i, v, targets_us[v]))
    vb = struct.unpack('>H', ip[i:i+2])[0]
    if vb in targets_us:
        print('  BE16 @%3d = %5d  (%s)' % (i, vb, targets_us[vb]))
# Pronto-Carrier 103 (0x67)
for i in range(len(ip) - 1):
    v = struct.unpack('<H', ip[i:i+2])[0]
    if v == 103:
        print('  LE16 @%3d = 103 (0x67, Pronto 38kHz-Carrier?)' % i)

# ------------------------------------------------------------------
# 4) Geraete-Struktur: Device/Bloecke ueberblick
# ------------------------------------------------------------------
print('\n=== UserConfiguration.xml Struktur ===')
# Welches <Commands>-Gehoert zu welchem Device? Sequence analysieren
for m in re.finditer(r'<Device><Id>(\d+)</Id><Type>(\w+)</Type><Manufacturer>([^<]*)</Manufacturer><Model>([^<]*)</Model>', x):
    print('Device @%6d: %s' % (m.start(), m.groups()))
for m in re.finditer(r'<Commands><Properties>', x):
    print('Commands @%6d' % m.start())
for m in re.finditer(r'<Activity>', x):
    print('Activity @%6d' % m.start())

# ------------------------------------------------------------------
with open(os.path.join(BASE, 'work', 'analysis_findings.json'), 'w') as f:
    json.dump(findings, f, indent=2)
print('\ngespeichert: work/analysis_findings.json')