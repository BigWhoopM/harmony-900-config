#!/usr/bin/env python3
"""Dump of the remaining regions (03, 04, 0c, 0e, 10) + re-verify 01/02.

STRICTLY READ-ONLY: uses only 0x6f (version), 0x47 (size), 0x48 (data), 0x49 (done).
Clean session per region (size -> data -> DONE); on connection errors
reconnect. Partial data is NOT written (only on a complete
hit), so no corrupt half-dump is created. The manifest is written
incrementally. Old dumps with differing size -> .prev backup.
"""
import sys, os, json, time, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from usbnet_probe import (USBNet, parse, bparam, be32, xor_chk,
                          C_READ_REGION, C_READ_DATA, C_READ_DONE, C_REGION_VER)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'work', 'regions')
MPATH = os.path.join(OUT, 'manifest.json')


def load_manifest():
    if os.path.exists(MPATH):
        with open(MPATH) as f:
            return json.load(f)
    return {'regions': []}


def save_manifest(m):
    with open(MPATH, 'w') as f:
        json.dump(m, f, indent=2)


def region_entry(m, rid):
    for e in m['regions']:
        if e.get('id') == rid:
            return e
    e = {'id': rid}
    m['regions'].append(e)
    return e


def dump_region(net, rid, m):
    e = region_entry(m, rid)
    # --- version ---
    try:
        n, ps = parse(net.request(C_REGION_VER, bparam(bytes([rid]))))
        v = ps[0][1]
        e['version'] = '%d.%d' % (v[1], v[0])
    except Exception as ex:
        e['version'] = None
        e['version_error'] = str(ex)
    # --- size ---
    try:
        n, ps = parse(net.request(C_READ_REGION, bparam(bytes([rid]))))
        size = be32(ps[0][1])
        e['size'] = size
    except Exception as ex:
        e['size'] = None
        e['size_error'] = str(ex)
        save_manifest(m)
        print('region %02X: SIZE FAILED: %s' % (rid, ex), flush=True)
        return 'size_failed'
    print('region %02X: version=%s size=%d' % (rid, e.get('version'), size), flush=True)
    path = os.path.join(OUT, 'region_%02X.bin' % rid)
    # --- resume? ---
    if os.path.exists(path) and os.path.getsize(path) == size:
        e['dumped'] = size
        e['resumed'] = True
        with open(path, 'rb') as f:
            dd = f.read()
        e['xor_0x69'] = xor_chk(dd)
        e['head_hex'] = dd[:16].hex()
        save_manifest(m)
        print('  resumed (%d B on disk), closing session' % size, flush=True)
        try:
            parse(net.request(C_READ_DONE, bparam(bytes([rid]))))
        except Exception:
            pass
        return 'resumed'
    # --- back up old file with differing size ---
    if os.path.exists(path) and os.path.getsize(path) != size:
        prev = path + '.prev%d' % os.path.getsize(path)
        shutil.copy2(path, prev)
        print('  old file (%d B) backed up -> %s' % (os.path.getsize(path), os.path.basename(prev)), flush=True)
    # --- data loop ---
    data = bytearray()
    ok = True
    try:
        while len(data) < size:
            n, ps = parse(net.request(C_READ_DATA, bparam(bytes([rid]))))
            pkt_len = be32(ps[2][1])
            if pkt_len == 0:
                print('  zero-length chunk at %d (of %d)' % (len(data), size), flush=True)
                ok = False
                break
            if len(ps[1][1]) < pkt_len:
                print('  short chunk (%d < %d)' % (len(ps[1][1]), pkt_len), flush=True)
                ok = False
                break
            data += ps[1][1][:pkt_len]
            if len(data) > size + 4096:
                print('  overread stop at %d' % len(data), flush=True)
                ok = False
                break
    except Exception as ex:
        e['data_error'] = str(ex)
        ok = False
        print('  DATA ERROR: %s' % ex, flush=True)
    # --- DONE (close session) ---
    try:
        parse(net.request(C_READ_DONE, bparam(bytes([rid]))))
        e['done_ok'] = True
    except Exception as ex:
        e['done_ok'] = False
        e['done_error'] = str(ex)
        print('  DONE FAILED: %s' % ex, flush=True)
    e['dumped'] = len(data)
    if ok and len(data) == size:
        with open(path, 'wb') as f:
            f.write(data)
        e['path'] = path
        e['xor_0x69'] = xor_chk(data)
        e['head_hex'] = bytes(data[:16]).hex()
        print('  OK: %d bytes -> %s (xor=%02x)' % (len(data), path, xor_chk(data)), flush=True)
        save_manifest(m)
        return 'dumped'
    # incomplete: do not write, but record status
    e['dumped'] = len(data)
    e['incomplete'] = True
    save_manifest(m)
    print('  INCOMPLETE (%d of %d), not written' % (len(data), size), flush=True)
    return 'incomplete'


def main():
    targets = [int(x, 16) for x in sys.argv[1:]] if len(sys.argv) > 1 \
        else [2, 3, 4, 0x0c, 0x0e, 0x10]
    m = load_manifest()
    net = USBNet()
    for rid in targets:
        res = None
        for attempt in range(3):
            try:
                res = dump_region(net, rid, m)
                break
            except (ConnectionError, OSError, RuntimeError) as ex:
                print('region %02X: attempt %d failed: %s' % (rid, attempt + 1, str(ex)[:100]), flush=True)
                region_entry(m, rid)['last_error'] = str(ex)
                save_manifest(m)
                try:
                    net.close()
                except Exception:
                    pass
                time.sleep(15)
                try:
                    net = USBNet()
                except OSError as ce:
                    print('  reconnect failed: %s' % ce, flush=True)
                    time.sleep(30)
                    net = USBNet()
        if res is None:
            region_entry(m, rid)['error'] = 'all attempts failed'
        save_manifest(m)
    # --- Size recheck region 01 (query only, no re-dump) ---
    try:
        n, ps = parse(net.request(C_READ_REGION, bparam(bytes([1]))))
        print('region 01 size recheck: %d (file: %d)'
              % (be32(ps[0][1]), os.path.getsize(os.path.join(OUT, 'region_01.bin'))), flush=True)
        try:
            parse(net.request(C_READ_DONE, bparam(bytes([1]))))
        except Exception:
            pass
    except Exception as ex:
        print('region 01 recheck failed: %s' % ex, flush=True)
    net.close()
    print('DONE-ALL', flush=True)


if __name__ == '__main__':
    main()
