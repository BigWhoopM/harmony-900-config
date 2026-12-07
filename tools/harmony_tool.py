#!/usr/bin/env python3
"""harmony_tool.py — Offline-Tooling für Logitech Harmony 900 Konfigurationen.

Read-only gegen Backups; inject-device schreibt NUR eine neue Ausgabedatei.
Spezifikation: docs/FORMAT_SPEC.md

Subkommandos:
  inspect     <dump>                       Config-ZIP parsen → JSON (Geräte/Kommandos/Aktivitäten)
  extract-ir  <dump> [--command N] [--device ID] [--out FILE]
                                           Alle IR-Codes dekodieren (Protokoll/Payload/Addr/Cmd)
  encode-ir   --protocol N (--payload HEX | --addr H --cmd H | --pronto HEX)
              [--dump <dump>] [--out FILE]
                                           Harmony-Code aus IR-Parametern bauen (Präfix/Trailer
                                           werden aus Vorlage-Codes im --dump abgeleitet)
  inject-device <dump> --device-json F --out FILE.zip [--ezhex] [--ri-from REF]
                                           Testgerät in Kopie injizieren + ZIP neu packen + validieren
                                           (--ezhex: zusätzlich gerätetaugliches .EZHex schreiben)
  validate    <file>                       ZIP-CRC32 + IrProto-Hash-Kette + XML + Code-Struktur
                                           (.ezhex-Container werden automatisch entpackt)
  to-ezhex    <infile> [-o OUT] [--ri-from REF.EZHEX]
                                           ZIP/.bin → .EZHex (XML-Header + BINARYDATASIZE +
                                           XOR-CHECKSUM neu; RI-Werte aus --ri-from oder Defaults)
"""
import argparse, io, json, os, re, struct, sys, zipfile, zlib
import xml.etree.ElementTree as ET

PROG = os.path.basename(__file__)

# ---------------------------------------------------------------------------
# Checksummen (verifiziert, siehe FORMAT_SPEC.md §6)
# ---------------------------------------------------------------------------
def crc8_platform(data: bytes) -> int:
    """CRC-8 MSB-first, poly=0x21, init=0x00 — verifiziert: XmlUserRfSetting.xml→0xF3, help.db→0x4C."""
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x21) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c

def irproto_hash_ok(ip: bytes):
    """-> (stored, calc, ok). CRC32 LE32 über ip[8:] muss stored == calc sein."""
    if len(ip) < 8:
        return None, None, False
    stored = struct.unpack('<I', ip[0:4])[0]
    calc = zlib.crc32(ip[8:]) & 0xFFFFFFFF
    return stored, calc, stored == calc

# ---------------------------------------------------------------------------
# EZHex-Container (.EZHex = XML-Header + ZIP-Daten) — verifiziert 2026-12-07
# Header-Template: libconcord src/libconcord/xml_headers.h (config_header),
# 16 Platzhalter: 2× (PROTOCOL, SKIN, FLASH_MFG, FLASH_ID, HW_MAJOR, HW_MINOR,
# SOFTWARETYPE) + BINARYDATASIZE + CHECKSUM.
# CHECKSUM = XOR über alle ZIP-Bytes, Startwert 0x69 (NICHT über den Header!).
# BINARYDATASIZE = ZIP-Länge. Header-Ende = erstes PK\x03\x04.
# Verifikation: Template + dump_1.bin → byte-identisch zu dump_1.ezhex.
# ---------------------------------------------------------------------------
EZHEX_SEED = 0x69

CONFIG_HEADER_TEMPLATE = '<?xml version="1.0"?>\r\n<INFORMATION>\r\n    <USERMESSAGES>\r\n        <USERMESSAGE>\r\n            <VERSIONS>\r\n                <VERSION>\r\n                    <PROTOCOL>%d</PROTOCOL>\r\n                    <SKIN>%d</SKIN>\r\n                    <FLASH>0x%02X:0x%02X</FLASH>\r\n                    <BOARD>%d.%d.0</BOARD>\r\n                    <SOFTWARETYPE>%d</SOFTWARETYPE>\r\n                </VERSION>\r\n            </VERSIONS>\r\n            <TYPE>DoNothing</TYPE>\r\n            <ABORTPROCESSING>True</ABORTPROCESSING>\r\n        </USERMESSAGE>\r\n        <USERMESSAGE>\r\n            <VERSIONS>\r\n                <VERSION></VERSION>\r\n            </VERSIONS>\r\n            <TYPE>Warning</TYPE>\r\n            <TEXT>This configuration file is not compatible with your Harmony Remote.</TEXT>\r\n        </USERMESSAGE>\r\n        <USERMESSAGE>\r\n            <VERSIONS>\r\n                <VERSION></VERSION>\r\n            </VERSIONS>\r\n            <TYPE>Abort</TYPE>\r\n        </USERMESSAGE>\r\n    </USERMESSAGES>\r\n    <INTENDEDVERSION>\r\n        <PROTOCOL>%d</PROTOCOL>\r\n        <SKIN>%d</SKIN>\r\n        <FLASH>0x%02X:0x%02X</FLASH>\r\n        <BOARD>%d.%d.0</BOARD>\r\n        <SOFTWARETYPE>%d</SOFTWARETYPE>\r\n    </INTENDEDVERSION>\r\n    <TRANSFERTYPE>Winsock</TRANSFERTYPE>\r\n    <CONFIGURATION>\r\n        <CONFIGOPTION>\r\n            <KEY>InstructionNoHarmony</KEY>\r\n            <TITLE>No Harmony Detected</TITLE>\r\n            <IMAGE>0</IMAGE>\r\n            <VALUE>Plug the USB cable into your Harmony, or press any button on your Harmony to wake it up.</VALUE>\r\n        </CONFIGOPTION>\r\n    </CONFIGURATION>\r\n    <POSTOPTIONS>\r\n        <SERVER>members.harmonyremote.com</SERVER>\r\n        <PATH>EasyZapper/New/ProcUpdate/Receive_Zaps.asp</PATH>\r\n        <TIMEOUT>60000</TIMEOUT>\r\n        <HEADERS>\r\n            <HEADER>\r\n                <KEY>Cookie</KEY>\r\n                <VALUE>Monster</VALUE>\r\n            </HEADER>\r\n        </HEADERS>\r\n        <PARAMETERS>\r\n            <PARAMETER>\r\n                <KEY>UserId</KEY>\r\n                <VALUE>0</VALUE>\r\n            </PARAMETER>\r\n        </PARAMETERS>\r\n    </POSTOPTIONS>\r\n    <TIPPOSTOPTIONS>\r\n        <SERVER>members.harmonyremote.com</SERVER>\r\n        <TIMEOUT>60000</TIMEOUT>\r\n        <HEADERS>\r\n            <HEADER>\r\n                <KEY>Cookie</KEY>\r\n                <VALUE>Monster</VALUE>\r\n            </HEADER>\r\n        </HEADERS>\r\n    </TIPPOSTOPTIONS>\r\n    <TIMEPOSTOPTIONS>\r\n        <SERVER>members.harmonyremote.com</SERVER>\r\n        <PATH>EasyZapper/GetTime.asp</PATH>\r\n        <TIMEOUT>60000</TIMEOUT>\r\n    </TIMEPOSTOPTIONS>\r\n    <COMPLETEPOSTOPTIONS>\r\n        <SERVER>members.harmonyremote.com</SERVER>\r\n        <PATH>EasyZapper/New/ProcUpdate/Receive_Complete.asp</PATH>\r\n        <TIMEOUT>60000</TIMEOUT>\r\n        <HEADERS>\r\n            <HEADER>\r\n                <KEY>Cookie</KEY>\r\n                <VALUE>Monster</VALUE>\r\n            </HEADER>\r\n        </HEADERS>\r\n        <PARAMETERS>\r\n            <PARAMETER>\r\n                <KEY>UserId</KEY>\r\n                <VALUE>0</VALUE>\r\n            </PARAMETER>\r\n        </PARAMETERS>\r\n    </COMPLETEPOSTOPTIONS>\r\n    <BINARYDATASIZE>%d</BINARYDATASIZE>\r\n    <CHECKSUM>%d</CHECKSUM>\r\n</INFORMATION>\r\n'

RI_DEFAULTS = dict(protocol=15, skin=61, flash_mfg=0x01, flash_id=0x49,
                   hw_major=0, hw_minor=0, fw_type=0)

def ezhex_checksum(data: bytes) -> int:
    """XOR-Checksumme über ALLE Datenbytes (Startwert 0x69) — über das ZIP, nicht den Header."""
    c = EZHEX_SEED
    for b in data:
        c ^= b
    return c

def read_ezhex(path):
    """.ezhex parsen → (header_str, zip_bytes, ri_dict). Validiert Größe + Checksumme."""
    with open(path, 'rb') as f:
        data = f.read()
    i = data.find(b'PK\x03\x04')
    if i < 0:
        raise ValueError('Kein ZIP-Local-Header (PK) in %s' % path)
    header = data[:i].decode('utf-8')
    m = re.search(r'<BINARYDATASIZE>(\d+)</BINARYDATASIZE>', header)
    if m and int(m.group(1)) != len(data) - i:
        raise ValueError('BINARYDATASIZE %s != tatsächliche ZIP-Länge %d' % (m.group(1), len(data) - i))
    m = re.search(r'<CHECKSUM>(\d+)</CHECKSUM>', header)
    if m:
        calc = ezhex_checksum(data[i:])
        if int(m.group(1)) != calc:
            raise ValueError('CHECKSUM falsch: stored=%s calc=%d' % (m.group(1), calc))
    ri = {}
    for key, tag in (('protocol', 'PROTOCOL'), ('skin', 'SKIN'), ('fw_type', 'SOFTWARETYPE')):
        mm = re.search(r'<%s>(\d+)</%s>' % (tag, tag), header)
        if mm:
            ri[key] = int(mm.group(1))
    mm = re.search(r'<FLASH>0x([0-9A-Fa-f]+):0x([0-9A-Fa-f]+)</FLASH>', header)
    if mm:
        ri['flash_mfg'], ri['flash_id'] = int(mm.group(1), 16), int(mm.group(2), 16)
    mm = re.search(r'<BOARD>(\d+)\.(\d+)\.', header)
    if mm:
        ri['hw_major'], ri['hw_minor'] = int(mm.group(1)), int(mm.group(2))
    return header, data[i:], ri

def write_ezhex(zip_bytes: bytes, out_path: str, ri=None, ref_ezhex=None):
    """ZIP-Bytes → .EZHex-Datei: Header-Template füllen + BINARYDATASIZE + XOR-CHECKSUM."""
    r = dict(RI_DEFAULTS)
    if ref_ezhex:
        _, _, r_ref = read_ezhex(ref_ezhex)
        r.update(r_ref)
    if ri:
        r.update(ri)
    checksum = ezhex_checksum(zip_bytes)
    args = (r['protocol'], r['skin'], r['flash_mfg'], r['flash_id'],
            r['hw_major'], r['hw_minor'], r['fw_type'],
            r['protocol'], r['skin'], r['flash_mfg'], r['flash_id'],
            r['hw_major'], r['hw_minor'], r['fw_type'],
            len(zip_bytes), checksum)
    header = (CONFIG_HEADER_TEMPLATE % args).encode('utf-8')
    with open(out_path, 'wb') as f:
        f.write(header)
        f.write(zip_bytes)
    return out_path

# ---------------------------------------------------------------------------
# Config-Zugriff
# ---------------------------------------------------------------------------
class HarmonyConfig:
    """Lädt das Konfigurations-ZIP — oder einen .EZHex-Container (XML-Header
    wird verworfen, ZIP-Daten extrahiert; region_01.bin ist ein ETHANOL-Container
    und kein Config-ZIP!)."""

    def __init__(self, path):
        self.path = path
        self.ri = None
        with open(path, 'rb') as f:
            magic = f.read(5)
        if magic.startswith(b'<?xml'):
            _, zipb, self.ri = read_ezhex(path)
            self.zf = zipfile.ZipFile(io.BytesIO(zipb))
        else:
            self.zf = zipfile.ZipFile(path)
        bad = self.zf.testzip()
        if bad:
            raise ValueError('ZIP-CRC32-Fehler bei Eintrag %s' % bad)
        self.names = self.zf.namelist()
        self.user_xml = self.zf.read('userconfig/UserConfiguration.xml').decode('utf-8')
        self.actions_xml = self.zf.read('userconfig/ActionLists.xml').decode('utf-8')
        self.irproto = self.zf.read('userconfig/IrProto.bin')

    # --- Parsen ---------------------------------------------------------
    def commands(self):
        """Alle <Command>-Blöcke: name, protocol, code (hex str ohne 0x), device (Id).

        Kommandos sind im XML NESTED im jeweiligen <Device>-Block — der Device-Tag
        ist die einzige verlässliche Quelle, welches Kommando zu welchem Gerät gehört
        (Namen kollidieren über Geräte hinweg: PowerToggle bei TV und Soundbar).
        """
        out = []
        for dm in re.finditer(r'<Device>(.*?)</Device>', self.user_xml, re.S):
            blk = dm.group(1)
            idm = re.search(r'<Id>([^<]+)</Id>', blk)
            dev_id = idm.group(1) if idm else None
            for m in re.finditer(
                    r'<Command><Name>([^<]+)</Name><Data><Protocol>(-?\d+)</Protocol>'
                    r'<Code>0x([0-9A-Fa-f]+)</Code></Data></Command>', blk):
                out.append({'name': m.group(1), 'protocol': int(m.group(2)),
                            'code': m.group(3).upper(), 'device': dev_id,
                            'pos': m.start()})
        return out

    def devices(self):
        """Geräte: Id/Type/Manufacturer/Model/Label + Buttons."""
        devs = []
        for m in re.finditer(r'<Device>(.*?)</Device>', self.user_xml, re.S):
            blk = m.group(1)
            def g(tag):
                mm = re.search(r'<%s>([^<]*)</%s>' % (tag, tag), blk)
                return mm.group(1) if mm else None
            buttons = [{'label': b[0], 'position': int(b[1]), 'action_id': b[2]}
                       for b in re.findall(
                           r'<Button><Label>([^<]*)</Label><Position>(\d+)</Position>'
                           r'<ActionId>([^<]*)</ActionId></Button>', blk)]
            groups = re.findall(r'<ControlGroup name="([^"]*)">', blk)
            lm = re.search(r'<Presentation><Label>([^<]*)</Label>', blk)
            devs.append({'id': g('Id'), 'type': g('Type'), 'manufacturer': g('Manufacturer'),
                         'model': g('Model'), 'label': lm.group(1) if lm else None,
                         'control_groups': groups, 'buttons': buttons})
        return devs

    def activities(self):
        """Aktivitäten: Id/Type + LESEBARER Label + Rollen + Power-Sequenz + StartPage.

        Learnings (2026-12-07): Der menschliche Name steht nur in
        <Presentation><Label>, NICHT im <Type> (VirtualDvd & Co.) — eine Liste
        nach Typen allein lässt "Film schauen" & Co. komplett fehlen.
        """
        out = []
        for m in re.finditer(r'<Activity>(.*?)</Activity>', self.user_xml, re.S):
            blk = m.group(1)
            def g(tag, _b=blk):
                mm = re.search(r'<%s>([^<]*)</%s>' % (tag, tag), _b)
                return mm.group(1) if mm else None
            lm = re.search(r'<Label>([^<]*)</Label>', blk)
            pw = re.search(r'<Power>(.*?)</Power>', blk, re.S)
            sp = re.search(r'<Property name="ActivityStartPage">([^<]*)</Property>', blk)
            out.append({'id': g('Id'), 'type': g('Type'),
                        'label': lm.group(1) if lm else None,
                        'roles': [{'name': r[0], 'device_id': r[1]} for r in re.findall(
                            r'<Role><Name>([^<]*)</Name><DeviceId>([^<]*)</DeviceId>', blk)],
                        'power_on': re.findall(r'<On>([^<]*)</On>', pw.group(1)) if pw else [],
                        'power_off': re.findall(r'<Off>([^<]*)</Off>', pw.group(1)) if pw else [],
                        'start_page': sp.group(1) if sp else None})
        return out

    def action_lists(self):
        return re.findall(r'<ActionList name="([^"]+)">', self.actions_xml)

    def root_props(self):
        m = re.search(r'<Root><Properties>(.*?)</Properties>', self.user_xml, re.S)
        if not m:
            return {}
        return dict(re.findall(r'<Property name="([^"]+)">([^<]*)</Property>', m.group(1)))

    def protocol_cache_hash(self):
        stored, calc, ok = irproto_hash_ok(self.irproto)
        decl_uc = self.root_props().get('ProtocolCacheHash')
        m = re.search(r'<Protocols><Hash>([^<]*)</Hash></Protocols>', self.actions_xml)
        decl_al = m.group(1) if m else None
        return {'stored': '0x%08X' % stored if stored is not None else None,
                'calc': '0x%08X' % calc if calc is not None else None,
                'declared_userconfig': decl_uc, 'declared_actionlists': decl_al,
                'consistent': ok and decl_uc == '0x%08X' % stored and decl_al == '0x%08X' % stored}

# ---------------------------------------------------------------------------
# IR-Code-Codec
# ---------------------------------------------------------------------------
CODE_RE = re.compile(r'^[0-9A-Fa-f]+$')

def decode_code(code_hex, proto_props=None):
    """Harmony-Code-Bytes dekodieren → Struktur.

    Layout (FORMAT_SPEC §8): [proto][00][presil LE16][03][b5][b6][00][payload][trailer]
    Payload/Trailer-Länge protokollabhängig — hier generisch: Payload = Bytes ab Offset 8,
    Trailer = Rest. Für die bekannten Protokolle (0/1) werden Länge+Inhalt zusätzlich validiert.
    """
    if not CODE_RE.match(code_hex):
        raise ValueError('Code enthält keine Hex-Zeichen: %r' % code_hex[:20])
    b = bytes.fromhex(code_hex)
    # Raw-SsIr-Code (0xFFFFxx00, 4 Bytes): Index in SsIr.bin, kein Legacy-Header.
    # (Protocol-Tag im XML ist -1; byte0==0xFF markiert Rohdaten statt Protokollblock.)
    if len(b) == 4 and b[0] == 0xFF and b[1] == 0xFF and b[3] == 0x00:
        return {'proto': -1, 'raw': True, 'ssir_index': b[2], 'total_len': 4}
    # Kaseikyo: 6 bytes payload (48 bits), kein Header
    if len(b) == 6:
        d = {'proto': 2, 'total_len': 6}
        payload = b
        d['payload'] = payload
        vendor_lo = payload[0]
        vendor_hi = payload[1]
        vendor_parity = payload[2]
        addr_lo = payload[3]
        addr_hi = payload[4]
        cmd = payload[5]
        d['ir'] = {'kind': 'kaseikyo', 'payload_hex': payload.hex().upper(),
                   'vendor': '%02X%02X' % (vendor_hi, vendor_lo),
                   'addr': '%02X%02X' % (addr_hi, addr_lo),
                   'cmd': '%02X' % cmd}
        return d
    if len(b) < 9:
        raise ValueError('Code zu kurz (%d B)' % len(b))
    d = {'proto': b[0], 'byte1': b[1],
         'presilence': struct.unpack('<H', b[2:4])[0],
         'byte4': b[4], 'b5': b[5], 'b6': b[6], 'byte7': b[7],
         'total_len': len(b)}
    if b[1] != 0 or b[4] != 3 or b[7] != 0:
        d['warning'] = 'Header-Invarianten verletzt (byte1!=0 oder byte4!=3 oder byte7!=0)'
    payload = b[8:]
    d['payload'] = payload
    if d['proto'] == 0:      # Samsung: 4 B Payload [addr16 BE][cmd][~cmd], Trailer [00]
        if len(payload) == 5 and payload[-1] == 0x00:
            p = payload[:4]
            d['ir'] = {'kind': 'samsung32', 'payload_hex': p.hex().upper(),
                       'addr': '%02X%02X' % (p[0], p[1]), 'cmd': '%02X' % p[2],
                       'inv': '%02X' % p[3], 'inv_ok': p[3] == (p[2] ^ 0xFF),
                       'trailer': '00'}
        else:
            d['ir'] = {'kind': 'proto0-unbekannt', 'payload_hex': payload.hex().upper()}
    elif d['proto'] == 1:    # Generic: 3 B Payload [addr8][cmd][~cmd], Trailer [01 01 00]
        if len(payload) == 6 and payload[-3:] == bytes([1, 1, 0]):
            p = payload[:3]
            d['ir'] = {'kind': 'nec24', 'payload_hex': p.hex().upper(),
                       'addr': '%02X' % p[0], 'cmd': '%02X' % p[1],
                       'inv': '%02X' % p[2], 'inv_ok': p[2] == (p[1] ^ 0xFF),
                       'trailer': '010100'}
        else:
            d['ir'] = {'kind': 'proto1-unbekannt', 'payload_hex': payload.hex().upper()}
    elif d['proto'] == 2:    # Kaseikyo: 6 B Payload [vendor_lo][vendor_hi][vendor_parity][addr_lo][addr_hi][cmd]
        if len(payload) == 6:
            vendor_lo = payload[0]
            vendor_hi = payload[1]
            vendor_parity = payload[2]
            addr_lo = payload[3]
            addr_hi = payload[4]
            cmd = payload[5]
            d['ir'] = {'kind': 'kaseikyo', 'payload_hex': payload.hex().upper(),
                       'vendor': '%02X%02X' % (vendor_hi, vendor_lo),
                       'addr': '%02X%02X' % (addr_hi, addr_lo),
                       'cmd': '%02X' % cmd}
        else:
            d['ir'] = {'kind': 'proto2-unbekannt', 'payload_hex': payload.hex().upper()}
    else:
        d['ir'] = {'kind': 'proto%d-generic' % d['proto'], 'payload_hex': payload.hex().upper()}
    return d

def protocol_template(cfg: HarmonyConfig, proto: int):
    """Präfix (Bytes 0-7) + Trailer-Länge + Payload-Länge aus den Codes dieses Protokolls ableiten."""
    codes = [c for c in cfg.commands() if c['protocol'] == proto]
    if not codes:
        raise ValueError('Kein Code mit Protokoll %d im Dump' % proto)
    decoded = [decode_code(c['code']) for c in codes]
    prefixes = set(bytes.fromhex(c['code'])[:8].hex().upper() for c in codes)
    if len(prefixes) != 1:
        raise ValueError('Protokoll %d hat nicht-konstantes Präfix: %s' % (proto, prefixes))
    kinds = set(d['ir']['kind'] for d in decoded)
    # Trailer/Payload-Länge aus bekannten kinds
    trailer = {'samsung32': '00', 'nec24': '010100'}.get(list(kinds)[0] if len(kinds) == 1 else '', None)
    paylen = {'samsung32': 4, 'nec24': 3}.get(list(kinds)[0] if len(kinds) == 1 else '', None)
    # Kaseikyo (48-bit): VendorID(16) + Parity(4) + Address(12) + Command(8) + Parity(8)
    # Für Denon: Address = 52 54 32 00, Command varies
    if 'kaseikyo' in kinds or proto == 2:
        # Kaseikyo: 6 bytes payload (48 bits), kein Trailer
        trailer = ''
        paylen = 6
    if trailer is None or paylen is None:
        raise ValueError('Protokoll %d: unbekanntes Code-Format (%s) — nur Samsung(0)/Generic(1)/Kaseikyo(2) '
                         'template-gestützt; für fremde Protokolle Präfix/Trailer manuell setzen'
                         % (proto, kinds))
    return {'prefix': prefixes.pop(), 'payload_len': paylen, 'trailer': trailer,
            'kinds': kinds, 'n_codes': len(codes), 'experimental': False}

def build_code(proto: int, payload_hex: str, template: dict) -> str:
    """Code aus Präfix + [00] + Payload + Trailer bauen; strukturell validieren."""
    payload = bytes.fromhex(payload_hex)
    if len(payload) != template['payload_len']:
        raise ValueError('Payload-Länge %d != erwartet %d (Protokoll %s)'
                         % (len(payload), template['payload_len'], template['kinds']))
    # Inverse-Check wo definiert
    kind = list(template['kinds'])[0] if template['kinds'] and len(template['kinds']) == 1 else None
    if kind == 'samsung32' and payload[3] != (payload[2] ^ 0xFF):
        raise ValueError('Samsung: payload[3] (%02X) != ~payload[2] (%02X)'
                         % (payload[3], payload[2] ^ 0xFF))
    if kind == 'nec24' and payload[2] != (payload[1] ^ 0xFF):
        raise ValueError('NEC24: payload[2] (%02X) != ~payload[1] (%02X)'
                         % (payload[2], payload[1] ^ 0xFF))
    # Präfix ist bereits 8 Bytes [0..7] (inkl. byte7=00) — KEIN zusätzliches 00!
    code = bytes.fromhex(template['prefix']) + payload + bytes.fromhex(template['trailer'])
    return code.hex().upper()

# ---------------------------------------------------------------------------
# Pronto-Hex-Decoder (Samsung & NEC) — für Flipper-.ir-Konvertierung
# ---------------------------------------------------------------------------
PRONTO_UNIT_US = 0.241242  # Pronto-Zeiteinheit

def parse_pronto(hexstr):
    """Pronto-Hex (mit/ohne Leerzeichen, optional 0x) → (carrier_word, [burst_counts])."""
    h = re.sub(r'[\s,]', '', hexstr.strip())
    if h.lower().startswith('0x'):
        h = h[2:]
    if len(h) % 4:
        raise ValueError('Pronto-Hex-Länge nicht vielmultiple: %d' % len(h))
    words = [int(h[i:i+4], 16) for i in range(0, len(h), 4)]
    if len(words) < 4:
        raise ValueError('Pronto zu kurz')
    return words[0], words[2:]

def bursts_to_us(bursts):
    return [b * PRONTO_UNIT_US for b in bursts]

def _approx(a, b, tol=0.25):
    return abs(a - b) <= max(a, b) * tol

def decode_pronto(hexstr):
    """Pronto → {'kind': 'samsung32'/'nec24'/..., 'value'/...}.

    Samsung: Header 4500/4500, Bits 560/1690(1) bzw. 560/560(0), LSB-first.
    NEC:     Header 9000/4500, gleiche Bits, LSB-first (32 Bit: addr ~addr cmd ~cmd).
    """
    carrier, bursts = parse_pronto(hexstr)
    us = bursts_to_us(bursts)
    if len(us) < 2 + 64:
        raise ValueError('Pronto zu wenige Bursts (%d)' % len(us))
    mark, space = us[0], us[1]
    kind = None
    if _approx(mark, 4500) and _approx(space, 4500):
        kind = 'samsung32'
    elif _approx(mark, 9000) and _approx(space, 4500):
        kind = 'nec24'
    if kind is None:
        raise ValueError('Unbekannter Protokoll-Header: mark=%.0fµs space=%.0fµs '
                         '(erwartet Samsung 4500/4500 oder NEC 9000/4500)' % (mark, space))
    # Bits lesen: mark ~560, space ~1690 → 1, ~560 → 0; LSB-first; max 32 Bits
    value = 0
    i = 2
    for bit in range(32):
        if i + 1 >= len(us):
            raise ValueError('Pronto endet nach %d Bits' % bit)
        m, s = us[i], us[i + 1]
        if not _approx(m, 560, 0.3):
            raise ValueError('Bit %d: Mark %.0fµs != ~560µs' % (bit, m))
        if _approx(s, 1690, 0.3):
            v = 1
        elif _approx(s, 560, 0.3):
            v = 0
        else:
            raise ValueError('Bit %d: Space %.0fµs nicht decodierbar' % (bit, s))
        value |= v << bit
        i += 2
    res = {'kind': kind, 'value': '0x%08X' % value, 'carrier_word': '0x%04X' % carrier,
           'header_us': [round(mark), round(space)]}
    if kind == 'samsung32':
        # value: erster Sende-Bit = Bit 0. Harmony-Payload = On-Air-Bytes:
        payload = bytes(bitrev8((value >> (8 * k)) & 0xFF) for k in range(4))
        addr, cmd = samsung32_from_payload(payload)
        res.update({'payload_hex': payload.hex().upper(), 'addr': '%04X' % addr,
                    'cmd': '%02X' % cmd, 'inv': '%02X' % (cmd ^ 0xFF), 'inv_ok': True})
    else:  # nec24: value = [addr | ~addr<<8 | cmd<<16 | ~cmd<<24] (LSB-first-Sendeordnung)
        addr = value & 0xFF
        naddr = (value >> 8) & 0xFF
        cmd = (value >> 16) & 0xFF
        ncmd = (value >> 24) & 0xFF
        res.update({'nec_addr': '%02X' % addr, 'nec_inv_ok': naddr == (addr ^ 0xFF),
                    'nec_cmd': '%02X' % cmd, 'nec_cmd_inv_ok': ncmd == (cmd ^ 0xFF),
                    'payload_hex': bytes([addr, cmd, cmd ^ 0xFF]).hex().upper()})
    return res

# ---------------------------------------------------------------------------
# Samsung32-Konvertierung (Flipper/HA-Kanon ↔ Harmony-Payload)
# Verifiziert gegen den Dump: addr=0x07, cmd=0x02 (Power) → Payload E0E040BF
# = PowerToggle-Code im Backup. Quelle: home-assistant-libs/infrared-protocols
# (Samsung32Command): data = addr | addr<<8 | cmd<<16 | ~cmd<<24, LSB-first;
# Harmony-Payload = On-Air-Bytes = bitrev8(data-Bytes in LSB-first-Ordnung).
# ---------------------------------------------------------------------------
def bitrev8(b: int) -> int:
    return int(format(b & 0xFF, '08b')[::-1], 2)

def samsung32_payload(addr: int, cmd: int) -> bytes:
    """(addr, cmd) kanonisch → Harmony proto-0 Payload (4 B, On-Air-Reihenfolge)."""
    if addr <= 0xFF:
        a_lo = a_hi = addr & 0xFF      # Standard: Adressbyte doppelt
    else:
        a_lo = addr & 0xFF             # Extended: 16-Bit-Adresse
        a_hi = (addr >> 8) & 0xFF
    data = a_lo | (a_hi << 8) | ((cmd & 0xFF) << 16) | ((~cmd & 0xFF) << 24)
    return bytes(bitrev8((data >> (8 * k)) & 0xFF) for k in range(4))

def samsung32_from_payload(payload: bytes):
    """Harmony proto-0 Payload → (addr, cmd) — Reverse-Konvertierung."""
    if len(payload) != 4:
        raise ValueError('Samsung32-Payload muss 4 Bytes sein, ist %d' % len(payload))
    d = [bitrev8(b) for b in payload]   # d0=addr_lo, d1=addr_hi, d2=cmd, d3=~cmd
    if d[3] != (d[2] ^ 0xFF):
        raise ValueError('Samsung32: cmd/%x und ~cmd/%x inkonsistent' % (d[2], d[3]))
    addr = d[0] if d[0] == d[1] else (d[0] | d[1] << 8)
    return addr, d[2]

def parse_flipper_ir(path):
    """Flipper .ir parsen → Liste von Entries (parsed: protocol/address/command; raw: data)."""
    entries, cur = [], {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or ':' not in line:
                continue
            k, _, v = line.partition(':')
            k, v = k.strip(), v.strip()
            if k == 'name':
                if cur:
                    entries.append(cur)
                cur = {'name': v}
            elif k == 'type':
                cur['type'] = v
            elif k == 'protocol':
                cur['protocol'] = v
            elif k in ('address', 'command'):
                cur[k] = [int(x, 16) for x in v.split()]
            elif k == 'data':
                cur['data'] = [int(x) for x in v.replace(',', ' ').split()]
            elif k in ('frequency', 'duty_cycle'):
                cur[k] = v
    if cur:
        entries.append(cur)
    return entries

def _le32(field):
    """Flipper-Feld '07 00 00 00' → int (Little-Endian, 32-Bit)."""
    return int.from_bytes(bytes(field), 'little') if field else 0

def samsung32_decode_raw(us):
    """Samsung32 aus µs-Paaren (Flipper raw) dekodieren → ((addr, cmd), payload).

    us: positive Werte = Mark, negative = Space ODER gerade Indizes = Mark /
    ungerade Indizes = Space. Header 4500/4500; Bit: Mark 560, Space 1690→1
    bzw. 560→0; LSB-first; 32 Bits.
    """
    signed = any(v < 0 for v in us)
    if signed:
        marks = [v for v in us if v > 0]
        spaces = [-v for v in us if v < 0]
    else:
        marks = us[0::2]
        spaces = us[1::2]
    if len(marks) < 2 or not _approx(marks[0], 4500) or not _approx(spaces[0], 4500):
        raise ValueError('kein Samsung32-Header (mark=%.0f space=%.0f µs)' % (marks[0], spaces[0]))
    value = 0
    for bit in range(32):
        i = bit + 1
        if i >= len(marks) or not _approx(marks[i], 560, 0.35):
            raise ValueError('Bit %d: Mark %.0f µs != ~560' % (bit, marks[i]))
        if _approx(spaces[i], 1690, 0.35):
            v = 1
        elif _approx(spaces[i], 560, 0.35):
            v = 0
        else:
            raise ValueError('Bit %d: Space %.0f µs nicht decodierbar' % (bit, spaces[i]))
        value |= v << bit
    data = value  # erster Sende-Bit = Bit 0
    payload = bytes(bitrev8((data >> (8 * k)) & 0xFF) for k in range(4))
    return samsung32_from_payload(payload), payload

# ---------------------------------------------------------------------------
# Subkommandos
# ---------------------------------------------------------------------------
def cmd_inspect(args):
    cfg = HarmonyConfig(args.dump)
    out = {'file': args.dump, 'entries': len(cfg.names),
           'root_props': cfg.root_props(), 'protocol_hash_chain': cfg.protocol_cache_hash(),
           'devices': cfg.devices(), 'n_commands': len(cfg.commands()),
           'n_action_lists': len(cfg.action_lists()), 'activities': cfg.activities()}
    # Kommando-Übersicht (kurz)
    out['commands'] = [{'name': c['name'], 'proto': c['protocol'], 'code': c['code']}
                       for c in cfg.commands()]
    s = json.dumps(out, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, 'w') as f:
            f.write(s)
        print('geschreiben: %s (%d Bytes)' % (args.out, len(s)))
    else:
        print(s)

def cmd_extract_ir(args):
    cfg = HarmonyConfig(args.dump)
    rows = []
    for c in cfg.commands():
        if args.command and c['name'] != args.command:
            continue
        if args.device and c.get('device') != args.device:
            continue
        try:
            d = decode_code(c['code'])
            rows.append({'command': c['name'], 'protocol': c['protocol'],
                         'code': '0x' + c['code'], **{k: v for k, v in d.items()
                                                      if k in ('presilence', 'ir', 'total_len', 'warning',
                                                               'raw', 'ssir_index')}})
        except ValueError as e:
            rows.append({'command': c['name'], 'protocol': c['protocol'],
                         'code': '0x' + c['code'], 'error': str(e)})
    s = json.dumps(rows, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, 'w') as f:
            f.write(s)
        print('geschreiben: %s (%d Codes)' % (args.out, len(rows)))
    else:
        print(s)

def cmd_encode_ir(args):
    # Payload bestimmen
    if args.payload:
        payload_hex = args.payload.replace(' ', '')
    elif args.pronto:
        dec = decode_pronto(args.pronto)
        payload_hex = dec['payload_hex']
        print('Pronto dekodiert: %s → Payload %s (addr=%s cmd=%s inv_ok=%s)'
              % (dec['kind'], payload_hex, dec.get('addr') or dec.get('nec_addr'),
                 dec.get('cmd') or dec.get('nec_cmd'),
                 dec.get('inv_ok', dec.get('nec_inv_ok'))))
    elif args.addr is not None and args.cmd is not None:
        addr = int(args.addr, 16)
        c = int(args.cmd, 16)
        if args.protocol == 0:
            payload_hex = '%04X%02X%02X' % (addr, c, c ^ 0xFF)
        else:
            payload_hex = '%02X%02X%02X' % (addr & 0xFF, c, c ^ 0xFF)
    else:
        raise SystemExit('encode-ir: --payload, --pronto oder --addr/--cmd angeben')

    if args.dump:
        cfg = HarmonyConfig(args.dump)
        tpl = protocol_template(cfg, args.protocol)
        print('Vorlage Protokoll %d: Präfix=%s Payload=%dB Trailer=%s (%d Codes, kinds=%s%s)'
              % (args.protocol, tpl['prefix'], tpl['payload_len'], tpl['trailer'],
                 tpl['n_codes'], tpl['kinds'], ', EXPERIMENTELL' if tpl['experimental'] else ''))
        code = build_code(args.protocol, payload_hex, tpl)
    else:
        # Ohne Dump: bekannte Protokolle hardcoded (Samsung/Generic)
        if args.protocol == 0:
            tpl = {'prefix': '0000E80303000100', 'payload_len': 4, 'trailer': '00',
                   'kinds': {'samsung32'}, 'n_codes': 0, 'experimental': False}
        elif args.protocol == 1:
            tpl = {'prefix': '0100F40103010000', 'payload_len': 3, 'trailer': '010100',
                   'kinds': {'nec24'}, 'n_codes': 0, 'experimental': False}
        else:
            raise SystemExit('Protokoll %d ohne --dump nicht known — Vorlage nötig' % args.protocol)
        code = build_code(args.protocol, payload_hex, tpl)
    # Gegenprobe: existiert der Code schon im Dump?
    note = ''
    if args.dump:
        cfg2 = HarmonyConfig(args.dump)
        existing = [c for c in cfg2.commands() if c['code'] == code]
        note = ' (ACHTUNG: identischer Code existiert bereits: %s)' % [c['name'] for c in existing] if existing else ''
    print('Code (Protokoll %d): 0x%s%s' % (args.protocol, code, note))
    if args.out:
        with open(args.out, 'w') as f:
            f.write('0x%s\n' % code)
        print('geschrieben: %s' % args.out)

def cmd_validate(args):
    report = {'file': args.file, 'checks': []}
    def check(name, ok, detail=''):
        report['checks'].append({'check': name, 'ok': bool(ok), 'detail': detail})
        print('  [%s] %s %s' % ('OK' if ok else 'FAIL', name, detail))
    try:
        cfg = HarmonyConfig(args.file)
    except Exception as e:
        print('  [FAIL] ZIP öffnen: %s' % e)
        return 1
    check('ZIP CRC32 (alle Einträge)', True, '%d Einträge' % len(cfg.names))
    chain = cfg.protocol_cache_hash()
    check('IrProto-Hash-Kette', chain['consistent'], json.dumps(chain))
    # XML wellformed?
    for name, xml in (('UserConfiguration.xml', cfg.user_xml), ('ActionLists.xml', cfg.actions_xml)):
        try:
            ET.fromstring(xml)
            check('XML wellformed: %s' % name, True)
        except ET.ParseError as e:
            check('XML wellformed: %s' % name, False, str(e))
    # Codes
    # Raw-SsIr-Codes (Protocol -1, 0xFFFFxx00): Index muss in SsIr.bin existieren.
    ssir_count = None
    try:
        blob = cfg.zf.read('userconfig/SsIr.bin')
        if len(blob) >= 8 and blob[:6] == bytes.fromhex('010105000001'):
            ssir_count = struct.unpack_from('<H', blob, 6)[0]
    except KeyError:
        pass
    bad = []
    n_raw = 0
    for c in cfg.commands():
        try:
            d = decode_code(c['code'])
            if d.get('raw'):
                n_raw += 1
                if ssir_count is None or d['ssir_index'] >= ssir_count:
                    bad.append((c['name'],
                                'raw index %d fehlt (SsIr-Count %s)' % (d['ssir_index'], ssir_count)))
                continue
            if d['ir'].get('inv_ok') is False:
                bad.append((c['name'], 'inv_ok=false'))
            if d.get('warning'):
                bad.append((c['name'], d['warning']))
        except ValueError as e:
            bad.append((c['name'], str(e)))
    n_all = len(cfg.commands())
    label = 'IR-Codes (%d' % n_all + (', davon %d raw SsIr' % n_raw if n_raw else '') + ')'
    check(label, not bad, str(bad[:5]) if bad else 'alle strukturell valide')
    ok = all(c['ok'] for c in report['checks'])
    print('GESAMT:', 'PASS' if ok else 'FAIL')
    if args.out:
        with open(args.out, 'w') as f:
            json.dump(report, f, indent=2)
    return 0 if ok else 1

def cmd_inject_device(args):
    """Neues Testgerät in eine KOPIE injizieren. Output = neue ZIP-Datei."""
    with open(args.device_json) as f:
        spec = json.load(f)
    cfg = HarmonyConfig(args.dump)

    dev_id = str(spec.get('id') or 90000000 + (zlib.crc32(spec['name'].encode()) % 1000000))
    mfr = spec.get('manufacturer', 'TestMfr')
    model = spec.get('model', 'TestModel')
    dtype = spec.get('type', 'Television')
    label = spec.get('label', spec['name'])
    commands = spec['commands']  # [{name, protocol, code}] — Codes via encode-ir erzeugt

    # Vorlagen pro Protokoll aus dem Dump (für Buttons/ActionLists)
    # Konvention im Dump: EIN Protokoll pro Gerät (1 Commands-Sektion = 1 Protokoll),
    # ActionId/ActionList-Suffix immer _Hold, Modifier immer Hold.
    protos = sorted(set(c['protocol'] for c in commands))
    if len(protos) > 1:
        raise SystemExit('inject-device: mehrere Protokolle %s — Konvention im Dump ist '
                         'ein Protokoll pro Gerät; bitte pro Gerät injizieren' % protos)
    # Für Kaseikyo (proto 2) haben wir kein Template im Dump — hardcoded
    if protos[0] == 2:
        # Kaseikyo: 6 bytes payload, kein Trailer, Präfix ist protokollabhängig
        # Wir verwenden ein generisches Präfix für Kaseikyo
        tpl = {'prefix': '0200E80303000100', 'payload_len': 6, 'trailer': '',
               'kinds': {'kaseikyo'}, 'n_codes': 0, 'experimental': True}
    else:
        tpls = {p: protocol_template(cfg, p) for p in protos}
        tpl = tpls[protos[0]]

    # --- Device-Block ---
    btn_xml = []
    for i, c in enumerate(commands):
        btn_xml.append('<Button><Label>%s</Label><Position>%d</Position>'
                       '<ActionId>%s_%s_Hold</ActionId></Button>'
                       % (c['name'], i, dev_id, c['name']))
    device_xml = ('<Device><Id>%s</Id><Type>%s</Type><Manufacturer>%s</Manufacturer>'
                  '<Model>%s</Model><Presentation><Label>%s</Label>'
                  '<ControlGroup name="Misc">%s</ControlGroup></Presentation>'
                  % (dev_id, dtype, mfr, model, label, ''.join(btn_xml)))

    # --- Commands-Gruppe (Properties aus Vorlage-Gruppe ableiten) ---
    # PressPreSilence aus Code-Bytes 2-3 des ersten Commands dieses Protokolls
    cmd_xml = []
    presil = {}
    for c in commands:
        b = bytes.fromhex(c['code'])
        # Für Kaseikyo: Code ist nur 6 bytes payload, kein Präfix
        if c['protocol'] == 2:
            presil[c['protocol']] = 0  # Default für Kaseikyo
        else:
            presil[c['protocol']] = struct.unpack('<H', b[2:4])[0]
    props_xml = ('<Property name="PressPreSilence">%d</Property>'
                 '<Property name="PressInterKey">0</Property>'
                 '<Property name="HoldPreSilence">50</Property>'
                 '<Property name="HoldInterKey">100</Property>' % presil[protos[0]])
    for c in commands:
        cmd_xml.append('<Command><Name>%s</Name><Data><Protocol>%d</Protocol>'
                       '<Code>0x%s</Code></Data></Command>' % (c['name'], c['protocol'], c['code']))
    commands_xml = '<Commands><Properties>%s</Properties>%s</Commands>' % (props_xml, ''.join(cmd_xml))

    # --- ActionLists (Konvention: Name <dev>_<cmd>_Hold, Modifier Hold) ---
    al_xml = []
    for c in commands:
        al_xml.append('<ActionList name="%s_%s_Hold"><Action><Target>Device</Target>'
                      '<Operation><Name>SendCommand</Name>'
                      '<Parameter name="DeviceId">%s</Parameter>'
                      '<Parameter name="Command">%s</Parameter>'
                      '<Parameter name="Modifier">Hold</Parameter>'
                      '</Operation></Action></ActionList>'
                      % (dev_id, c['name'], dev_id, c['name']))

    # --- Insertion (String-Surgery) ---
    # Schema im Dump: <Device>…<Presentation>…<States>?…<Commands>…</Commands></Device>
    # (Commands NESTED im Device-Block!). Neues Device+Commands als EINHEIT nach dem
    # letzten </Device>, vor dem ersten <Activity>. States werden weggelassen (optional;
    # das Testgerät hat keine PowerOff/PowerOn-Kommandos für DiscreteActions).
    user_xml = cfg.user_xml
    anchor = user_xml.rfind('</Device>')
    assert anchor > 0, '</Device>-Anker nicht gefunden'
    insert_at = anchor + len('</Device>')
    user_xml = user_xml[:insert_at] + device_xml + commands_xml + '</Device>' + user_xml[insert_at:]

    actions_xml = cfg.actions_xml
    anchor = actions_xml.rfind('</ActionList>')
    assert anchor > 0, '</ActionList>-Anker nicht gefunden'
    insert_at = anchor + len('</ActionList>')
    actions_xml = actions_xml[:insert_at] + ''.join(al_xml) + actions_xml[insert_at:]

    # --- ZIP neu packen (alle Einträge kopieren, 2 XMLs ersetzen) ---
    out_path = args.out
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in cfg.zf.infolist():
            data = cfg.zf.read(item.filename)
            if item.filename == 'userconfig/UserConfiguration.xml':
                data = user_xml.encode('utf-8')
            elif item.filename == 'userconfig/ActionLists.xml':
                data = actions_xml.encode('utf-8')
            zout.writestr(item, data)

    # --- Validierung der Ausgabe ---
    print('Injiziert: Gerät %s (%s %s) mit %d Kommandos → %s'
          % (dev_id, mfr, model, len(commands), out_path))
    cfg2 = HarmonyConfig(out_path)
    want = set((c['name'], c['code'].upper()) for c in commands)
    new_cmds = [c for c in cfg2.commands() if (c['name'], c['code'].upper()) in want]
    print('Verifikation: %d Kommandos im neuen ZIP, ActionLists: %d (vorher %d)'
          % (len(new_cmds), len(cfg2.action_lists()), len(cfg.action_lists())))
    chain = cfg2.protocol_cache_hash()
    print('Hash-Kette intakt:', chain['consistent'])
    for c in new_cmds:
        d = decode_code(c['code'])
        print('  %s: proto=%d %s inv_ok=%s' % (c['name'], c['protocol'],
              d['ir'].get('payload_hex'), d['ir'].get('inv_ok')))
    try:
        ET.fromstring(cfg2.user_xml); ET.fromstring(cfg2.actions_xml)
        print('XML wellformed: OK')
    except ET.ParseError as e:
        print('XML-FEHLER:', e)
        return 1
    if getattr(args, 'ezhex', False):
        ez_path = out_path + '.EZHex'
        with open(out_path, 'rb') as f:
            zip_bytes = f.read()
        write_ezhex(zip_bytes, ez_path, ref_ezhex=getattr(args, 'ri_from', None))
        hdr, zb2, _ = read_ezhex(ez_path)
        print('.EZHex geschrieben: %s (Header %d B, ZIP %d B, Read-back %s)'
              % (ez_path, len(hdr), len(zb2), 'OK' if zb2 == zip_bytes else 'FEHLER'))
    return 0

def cmd_to_ezhex(args):
    """ZIP/.bin/.ezhex → .EZHex: Header-Template + BINARYDATASIZE + XOR-CHECKSUM neu bauen."""
    with open(args.infile, 'rb') as f:
        data = f.read()
    if data.startswith(b'PK'):
        zip_bytes, ri = data, None
    elif data.startswith(b'<?xml'):
        _, zip_bytes, ri = read_ezhex(args.infile)
    else:
        raise SystemExit('to-ezhex: weder ZIP noch .EZHex (Magic fehlt): %s' % args.infile)
    out = args.out or (os.path.splitext(args.infile)[0] + '.EZHex')
    write_ezhex(zip_bytes, out, ri=ri, ref_ezhex=args.ri_from)
    hdr, zb2, _ = read_ezhex(out)
    ok = zb2 == zip_bytes
    print('geschrieben: %s (Header %d B + ZIP %d B, RI=%s)' % (out, len(hdr), len(zb2), ri or RI_DEFAULTS))
    print('Read-back-Verifikation: %s' % ('OK (Größe+Checksumme)' if ok else 'FEHLER'))
    return 0 if ok else 1

def cmd_convert_flipper(args):
    """Flipper .ir → Harmony-Codes (Samsung32 parsed/raw; NEC parsed → proto-1-struktur)."""
    entries = parse_flipper_ir(args.file)
    cfg = HarmonyConfig(args.dump) if args.dump else None
    tpl = None
    if cfg:
        tpl = protocol_template(cfg, args.protocol)
    existing = {}
    if cfg:
        for c in cfg.commands():
            existing[c['code']] = c['name']
    rows = []
    for e in entries:
        if args.button and e['name'] != args.button:
            continue
        typ = e.get('type')
        proto = e.get('protocol', '')
        payload = None
        try:
            if typ == 'parsed' and proto == 'Samsung32':
                addr = _le32(e.get('address')) & 0xFFFF
                cmd = _le32(e.get('command')) & 0xFF
                payload = samsung32_payload(addr, cmd)
                note = 'parsed Samsung32 addr=%04X cmd=%02X' % (addr, cmd)
            elif typ == 'raw':
                (addr, cmd), payload = samsung32_decode_raw(e['data'])
                note = 'raw Samsung32 addr=%04X cmd=%02X' % (addr, cmd)
            elif typ == 'parsed' and proto == 'NEC':
                addr = _le32(e.get('address')) & 0xFF
                cmd = _le32(e.get('command')) & 0xFF
                payload = bytes([addr, cmd, cmd ^ 0xFF])
                note = ('parsed NEC addr=%02X cmd=%02X (proto-1-strukturell, '
                        'nicht am Dump verifiziert)') % (addr, cmd)
            else:
                note = 'übersprungen (type=%s protocol=%s)' % (typ, proto)
        except ValueError as ex:
            note = 'FEHLER: %s' % ex
        row = {'button': e['name'], 'note': note}
        if payload is not None:
            row['payload'] = payload.hex().upper()
            if tpl is not None:
                code = build_code(args.protocol, payload.hex(), tpl)
                row['code'] = '0x' + code
                row['match_dump'] = existing.get(code)
        rows.append(row)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    if args.out:
        with open(args.out, 'w') as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        print('geschrieben: %s' % args.out, file=sys.stderr)

# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(prog=PROG, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('inspect', help='Config-ZIP parsen → JSON')
    p.add_argument('dump')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser('extract-ir', help='IR-Codes dekodieren')
    p.add_argument('dump')
    p.add_argument('--command')
    p.add_argument('--device')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_extract_ir)

    p = sub.add_parser('encode-ir', help='Harmony-Code aus IR-Parametern bauen')
    p.add_argument('--protocol', type=int, required=True)
    p.add_argument('--payload', help='Payload-Hex (z. B. E0E040BF)')
    p.add_argument('--addr', help='Adresse (Hex)')
    p.add_argument('--cmd', help='Kommando (Hex)')
    p.add_argument('--pronto', help='Pronto-Hex (Flipper .ir Raw-Zeile)')
    p.add_argument('--dump', help='Vorlage: Präfix/Trailer aus diesem Dump ableiten')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_encode_ir)

    p = sub.add_parser('inject-device', help='Testgerät in Kopie injizieren')
    p.add_argument('dump')
    p.add_argument('--device-json', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--ezhex', action='store_true',
                   help='Zusätzlich <out>.EZHex schreiben (geräte-taugliches Format)')
    p.add_argument('--ri-from', help='RI-Werte für .EZHex aus dieser .ezhex übernehmen')
    p.set_defaults(fn=cmd_inject_device)

    p = sub.add_parser('validate', help='Struktur+Checksummen validieren')
    p.add_argument('file')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser('to-ezhex', help='ZIP/.bin → .EZHex (Header+Checksummen neu)')
    p.add_argument('infile')
    p.add_argument('-o', '--out')
    p.add_argument('--ri-from', help='RI-Werte (protocol/skin/flash/board/fw_type) aus dieser .ezhex übernehmen')
    p.set_defaults(fn=cmd_to_ezhex)

    p = sub.add_parser('convert-flipper', help='Flipper .ir → Harmony-Codes')
    p.add_argument('file')
    p.add_argument('--button', help='nur dieses Button-Label konvertieren')
    p.add_argument('--protocol', type=int, default=0,
                   help='Ziel-Protokoll (0=Samsung, 1=Generic/NEC-struktur; Default 0)')
    p.add_argument('--dump', help='Vorlage ableiten + Abgleich gegen existierende Codes')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_convert_flipper)

    args = ap.parse_args()
    sys.exit(args.fn(args) or 0)

if __name__ == '__main__':
    main()