#!/usr/bin/env python3
"""
Read-only USBNET probe for the Logitech Harmony 900 (arch 15).

Protocol source: concordance/specs/protocol_z.txt + libconcord remote_z.cpp
  Packet:   [0x20 (MSN=CLIENT), cmd, 0x80=request / 0x01=response, params...]
  Params:   [numparams, (lenbyte, data)...]
  Lenbyte:  bits7-6 scale (00/80 -> x1, 40 -> x4, C0 -> x512), bits5-0 base
            size = scale * base   (e.g. 0xC2 = 512*2 = 1024)
  Integers: big-endian (GetWord / GetWord32 in libconcord).

STRICTLY READ-ONLY: uses only 0x61,0x67,0x6e,0x6f,0x47,0x48,0x49,0x89,0x87,0x62.
Never sends the update/write family (0x41-0x46), reset (0x1b) or learn commands.
"""
import socket, json, os, sys, time

HOST, PORT = '169.254.1.2', 3074
C_SYSTEM_INFO = 0x61
C_GUID        = 0x67
C_IFACE_LIST  = 0x62
C_REGION_IDS  = 0x6e
C_REGION_VER  = 0x6f
C_READ_REGION = 0x47
C_READ_DATA   = 0x48
C_READ_DONE   = 0x49
C_HOME_ID     = 0x89
C_NODE_ID     = 0x87

def decode_param_len(b):
    hi, base = b & 0xC0, b & 0x3F
    if hi == 0x40: return base * 4
    if hi == 0xC0: return base * 512
    return base

def be16(b): return (b[0] << 8) | b[1]
def be32(b): return int.from_bytes(b, 'big')

class USBNet:
    def __init__(self, host=HOST, port=PORT, timeout=15):
        self.timeout = timeout
        self.msn = 0x1F  # inkrementiert pro Paket wie libconcord (erstes Senden -> 0x20)
        self.connect()
    def connect(self):
        self.s = socket.create_connection((HOST, PORT), timeout=self.timeout)
        self.s.settimeout(self.timeout)
        self.buf = b''
        time.sleep(6.0)  # device needs a moment after (re)connect/wake; the
                         # first immediate command may get a bogus 9-byte frame
    def close(self):
        try: self.s.close()
        except Exception: pass
    def send(self, cmd, params=b''):
        # matches CRemoteZ_USBNET::Write: with params -> [msn,cmd,0x80]+params;
        # without -> 4-byte packet [msn,cmd,0x80,0x00] (numparams=0 byte REQUIRED).
        # MSN wird pro Paket hochgezählt, damit Antworten zwedeutig zuordenbar sind
        # (vorher: alle Msns 0x20 -> Stale-Frames wurden falsch zugeordnet = Desync).
        self.msn = (self.msn + 1) & 0xFF
        m = self.msn
        if params:
            self.s.sendall(bytes([m, cmd, 0x80]) + params)
        else:
            self.s.sendall(bytes([m, cmd, 0x80, 0x00]))
        return m
    def _complete(self):
        if len(self.buf) < 4: return False
        i = 4
        while i < len(self.buf):
            L = decode_param_len(self.buf[i]); i += 1
            if i + L > len(self.buf): return False
            i += L
        return True
    def recv(self):
        while not self._complete():
            chunk = self.s.recv(65536)
            if not chunk: raise ConnectionError('remote closed connection')
            self.buf += chunk
        i = 4
        while i < len(self.buf):
            L = decode_param_len(self.buf[i]); i += 1 + L
        data, self.buf = self.buf[:i], self.buf[i:]
        return data
    def raw_request(self, cmd, params=b'', attempts=6):
        """Send command; return the frame matching (msn, cmd) — any status byte.
        Unsolicited/stale frames (fremder msn oder cmd) werden verworfen ('drain').
        Status != 0x01 wird zurueckgegeben, nicht als Fehler gewertet."""
        last = None
        for attempt in range(attempts):
            try:
                m = self.send(cmd, params)
                deadline = time.time() + self.timeout
                while time.time() < deadline:
                    frame = self.recv()
                    if frame[0] == m and frame[1] == cmd:
                        return frame
                    print('  drain unsolicited frame (want msn=%02x cmd=%02x): %s'
                          % (m, cmd, frame.hex()[:32]))
                raise TimeoutError('no matching frame for 0x%02x (msn=%02x)' % (cmd, m))
            except (ConnectionError, OSError, TimeoutError) as e:
                print('  conn error on 0x%02x (attempt %d): %s' % (cmd, attempt + 1, e))
                self.close(); time.sleep(1.0)
                try:
                    self.connect()
                except OSError:
                    time.sleep(2.0); self.connect()
                continue
        raise RuntimeError('0x%02x: no valid response after %d attempts (last: %s)'
                           % (cmd, attempts, last.hex() if last else None))
    def request(self, cmd, params=b'', attempts=8):
        """Wie raw_request, aber Status 0x01 erzwungen; bei Status-Fehler
        (z.B. 0x0B BAD_REGION) sofort werfen — Retries bringen bei
        definitiven Statuscodes nichts."""
        frame = self.raw_request(cmd, params, attempts=attempts)
        if len(frame) >= 3 and frame[2] == 0x01:
            return frame
        raise RuntimeError('0x%02x: status 0x%02x (%s)'
                           % (cmd, frame[2] if len(frame) > 2 else -1, frame.hex()))

def parse(data):
    """-> (numparams_byte, [(lenbyte, payload), ...])"""
    n = data[3] if len(data) > 3 else None
    out, i = [], 4
    while i < len(data):
        lb = data[i]; L = decode_param_len(lb); i += 1
        out.append((lb, data[i:i+L])); i += L
    return n, out

def bparam(value):
    """paramblock with one plain-length param"""
    return bytes([1, len(value)]) + value

def xor_chk(data, seed=0x69):
    c = seed
    for b in data: c ^= b
    return c

def main():
    outdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'work', 'regions'))
    os.makedirs(outdir, exist_ok=True)
    net = USBNet()
    manifest = {}
    try:
        # --- system info ---
        n, ps = parse(net.request(C_SYSTEM_INFO))
        manifest['system_info'] = {
            'vid': '0x%04x' % be16(ps[0][1]), 'pid': '0x%04x' % be16(ps[1][1]),
            'arch': be16(ps[2][1]), 'fw': '%d.%d' % (be16(ps[3][1]), be16(ps[4][1])),
            'fw_type': ps[5][1][0], 'skin': be16(ps[6][1]), 'hw': '0x%04x' % be16(ps[7][1]),
        }
        print('System:', manifest['system_info'])

        # --- GUID ---
        n, ps = parse(net.request(C_GUID))
        manifest['guid_hex'] = ps[0][1].hex()
        print('GUID:', manifest['guid_hex'])

        # --- region ids (libconcord: rr = {1,1,1}) ---
        n, ps = parse(net.request(C_REGION_IDS, bparam(bytes([1]))))
        lb, region_list = ps[0]
        count = lb & 0x3F
        regions = [0] + list(region_list[:count])
        manifest['region_ids'] = regions
        print('Regions:', ', '.join('0x%02X' % r for r in regions), f'({count} listed + implied 0)')

        # --- home id / node id (cosmetic) ---
        try:
            n, ps = parse(net.request(C_HOME_ID))
            manifest['home_id'] = '0x%08x' % be32(ps[0][1])
            n, ps = parse(net.request(C_NODE_ID))
            manifest['node_id'] = ps[0][1][0]
            print('HomeID:', manifest['home_id'], 'NodeID:', manifest['node_id'])
        except Exception as e:
            print('home/node id failed:', e)

        # --- per-region: version, size, full dump ---
        manifest['regions'] = []
        mpath = os.path.join(outdir, 'manifest.json')
        for r in regions:
            entry = {'id': r}
            try:
                n, ps = parse(net.request(C_REGION_VER, bparam(bytes([r]))))
                v = ps[0][1]
                entry['version'] = '%d.%d' % (v[1], v[0])
            except Exception as e:
                entry['version'] = None
                entry['version_error'] = str(e)
                net.close(); net = USBNet()
            # size query (READ_REGION -> 4-byte BE size)
            size = None
            try:
                n, ps = parse(net.request(C_READ_REGION, bparam(bytes([r]))))
                size = be32(ps[0][1])
                entry['size'] = size
            except Exception as e:
                entry['size_error'] = str(e)
                manifest['regions'].append(entry)
                print('Region 0x%02X: size query FAILED: %s' % (r, e))
                net.close(); net = USBNet()
                continue
            print('Region 0x%02X: version=%s size=%d' % (r, entry.get('version'), size))
            # resume support: skip regions already fully dumped
            path0 = os.path.join(outdir, 'region_%02X.bin' % r)
            if size and os.path.exists(path0) and os.path.getsize(path0) == size:
                entry['dumped'] = size
                entry['path'] = path0
                entry['resumed'] = True
                with open(path0, 'rb') as f: dd = f.read()
                entry['xor_0x69'] = xor_chk(dd)
                entry['head_hex'] = dd[:16].hex()
                entry['looks_zip'] = dd[:2] == b'PK'
                entry['looks_xml'] = b'<?xml' in dd[:64] or b'<DATA' in dd[:64]
                manifest['regions'].append(entry)
                with open(mpath, 'w') as f: json.dump(manifest, f, indent=2)
                print('Region 0x%02X: resumed (%d B on disk), skipping read' % (r, size))
                continue
            # data loop (READ_REGION_DATA chunks; param3 = real length BE32)
            data = bytearray()
            try:
                while size and len(data) < size:
                    n, ps = parse(net.request(C_READ_DATA, bparam(bytes([r]))))
                    pkt_len = be32(ps[2][1])
                    if pkt_len == 0:
                        print('  WARN: zero-length chunk at offset', len(data)); break
                    if len(ps[1][1]) < pkt_len:
                        print('  WARN: short chunk (got %d, want %d)' % (len(ps[1][1]), pkt_len)); break
                    data += ps[1][1][:pkt_len]
                    if len(data) > size + 4096:
                        print('  WARN: overread stop at', len(data)); break
            except Exception as e:
                entry['data_error'] = str(e)
                print('  Region 0x%02X data error: %s' % (r, e))
                net.close(); net = USBNet()
            try:
                parse(net.request(C_READ_DONE, bparam(bytes([r]))))
            except Exception as e:
                print('  DONE ack failed for 0x%02X: %s (non-fatal)' % (r, e))
            entry['dumped'] = len(data)
            if data:
                path = os.path.join(outdir, 'region_%02X.bin' % r)
                with open(path, 'wb') as f: f.write(data)
                entry['path'] = path
                entry['xor_0x69'] = xor_chk(data)
                entry['head_hex'] = bytes(data[:16]).hex()
                entry['looks_zip'] = data[:2] == b'PK'
                entry['looks_xml'] = b'<?xml' in bytes(data[:64]) or b'<DATA' in bytes(data[:64])
            manifest['regions'].append(entry)
            with open(mpath, 'w') as f: json.dump(manifest, f, indent=2)  # incremental
    finally:
        net.close()
    mpath = os.path.join(outdir, 'manifest.json')
    with open(mpath, 'w') as f: json.dump(manifest, f, indent=2)
    print('Manifest:', mpath)

if __name__ == '__main__':
    main()
