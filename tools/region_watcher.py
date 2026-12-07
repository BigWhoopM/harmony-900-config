#!/usr/bin/env python3
"""Region watcher: waits for device recovery and then dumps all missing regions.

Strategy:
  - Probe every PROBE_EVERY s: sysinfo + version 01 (lightweight).
  - As soon as version 01 OK: try READ_REGION 02 (size) as a canary.
  - If size OK: dump all regions (00-07) with resume support
    (skips complete region_XX.bin).
  - Limit: MAX_MINUTES, then exit.

READ-ONLY: only 0x61/0x6f/0x47/0x48/0x49. Never write/update/reset.
"""
import sys, os, time, json, struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from usbnet_probe import (USBNet, parse, bparam, C_SYSTEM_INFO, C_REGION_VER, C_READ_REGION,
                          C_READ_DATA, C_READ_DONE, be32)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, 'work', 'regions')
os.makedirs(OUT, exist_ok=True)
LOG = os.path.join(OUT, 'watcher.log')

PROBE_EVERY = 180      # s between recovery probes
MAX_MINUTES = 60       # hard upper limit
REGIONS = [0, 1, 2, 3, 4, 5, 6, 7]

def log(msg):
    line = time.strftime('%H:%M:%S ') + msg
    print(line, flush=True)
    with open(LOG, 'a') as f:
        f.write(line + '\n')

def probe(net):
    """Returns True when region service answers (version 01 + size 02)."""
    try:
        r = net.request(C_REGION_VER, bparam(bytes([1])), attempts=2)
        log('version 01 OK: %s' % r.hex())
    except Exception as e:
        log('version 01 FAIL: %s' % str(e)[:80])
        return False
    return True

def dump_region(net, reg, size, version):
    """Full region dump with resume; returns manifest entry."""
    entry = {'id': reg, 'version': version, 'size': size}
    path = os.path.join(OUT, 'region_%02X.bin' % reg)
    if os.path.exists(path) and os.path.getsize(path) == size:
        with open(path, 'rb') as f:
            dd = f.read()
        entry.update({'dumped': size, 'path': path, 'resumed': True,
                      'head_hex': dd[:16].hex(), 'looks_zip': dd[:2] == b'PK'})
        log('Region %02X: already complete (%d B), skipped' % (reg, size))
        return entry
    data = bytearray()
    try:
        while len(data) < size:
            n, ps = parse(net.request(C_READ_DATA, bparam(bytes([reg])), attempts=4))
            pkt_len = be32(ps[2][1])
            if pkt_len == 0:
                log('  WARN: zero-chunk at %d' % len(data)); break
            if len(ps[1][1]) < pkt_len:
                log('  WARN: short chunk %d < %d' % (len(ps[1][1]), pkt_len)); break
            data += ps[1][1][:pkt_len]
            if len(data) > size + 4096:
                log('  WARN: overread stop'); break
            if len(data) % (64 * 1024) < 1200:
                log('  Region %02X: %d/%d B' % (reg, len(data), size))
    except Exception as e:
        entry['data_error'] = str(e)
        log('  Region %02X data error: %s' % (reg, str(e)[:80]))
    try:
        parse(net.request(C_READ_DONE, bparam(bytes([reg])), attempts=2))
    except Exception as e:
        log('  DONE ack failed: %s' % str(e)[:60])
    entry['dumped'] = len(data)
    if data:
        with open(path, 'wb') as f:
            f.write(data)
        with open(path + '.hex', 'w') as f:
            f.write(data.hex())
        entry.update({'path': path, 'head_hex': bytes(data[:16]).hex(),
                      'looks_zip': data[:2] == b'PK'})
        log('Region %02X: WROTE %d B -> %s' % (reg, len(data), path))
    return entry

def main():
    log('=== Region watcher starting (probe every %ds, limit %d min) ===' % (PROBE_EVERY, MAX_MINUTES))
    t_start = time.time()
    net = None
    while time.time() - t_start < MAX_MINUTES * 60:
        # --- Recovery probe ---
        try:
            if net is None:
                net = USBNet(timeout=8)
            r = net.request(C_SYSTEM_INFO, attempts=2)
            log('sysinfo OK (device alive)')
            if probe(net):
                break
        except Exception as e:
            log('Probe error: %s, reconnect' % str(e)[:80])
            try:
                if net: net.close()
            except Exception:
                pass
            net = None
            try:
                net = USBNet(timeout=8)
            except Exception as e2:
                log('  reconnect failed: %s' % str(e2)[:60])
        time.sleep(PROBE_EVERY)

    if net is None or time.time() - t_start >= MAX_MINUTES * 60:
        log('=== Watcher end: device did not recover / time expired ===')
        return

    # --- Recovered: dump regions ---
    log('=== DEVICE ANSWERING, starting region dump ===')
    manifest = {'watcher': True, 'regions': []}
    mpath = os.path.join(OUT, 'manifest.json')
    for reg in REGIONS:
        entry = {'id': reg}
        try:
            r = net.request(C_REGION_VER, bparam(bytes([reg])), attempts=3)
            v = r[4:] if len(r) >= 4 else b''
            entry['version_hex'] = v.hex()
        except Exception as e:
            entry['version_error'] = str(e)[:80]
            log('Region %02X: version FAIL (%s)' % (reg, str(e)[:60]))
            manifest['regions'].append(entry)
            try: net.close(); net = USBNet(timeout=8)
            except Exception: pass
            continue
        try:
            r = net.request(C_READ_REGION, bparam(bytes([reg])), attempts=3)
            # Response: [msn][0x47][status][version?][size BE24/32?]
            payload = r[4:] if len(r) >= 4 else b''
            n, ps = parse(r)
            size = be32(ps[0][1]) if ps else None
            entry['size'] = size
            entry['size_resp_hex'] = r.hex()
        except Exception as e:
            entry['size_error'] = str(e)[:80]
            log('Region %02X: size FAIL (%s)' % (reg, str(e)[:60]))
            manifest['regions'].append(entry)
            try: net.close(); net = USBNet(timeout=8)
            except Exception: pass
            continue
        if not size or size > 8 * 1024 * 1024:
            log('Region %02X: implausible size %s, skipped' % (reg, size))
            manifest['regions'].append(entry)
            continue
        log('Region %02X: version=%s size=%d' % (reg, entry.get('version_hex'), size))
        manifest['regions'].append(dump_region(net, reg, size, entry.get('version_hex')))
        with open(mpath, 'w') as f:
            json.dump(manifest, f, indent=2)
    try: net.close()
    except Exception: pass
    log('=== Watcher done: %s ===' % mpath)

if __name__ == '__main__':
    main()
