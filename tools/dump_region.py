#!/usr/bin/env python3
"""Read-only region dumper for Harmony 1100 z-protocol (MDLM-BLAN TCP 3074).

Usage: python3 dump_region.py [region] [outfile]
Default: region 2 (APPLICATION = firmware).
Queries only: GET_SYSTEM_INFO, GET_GUID, READ_REGION, READ_REGION_DATA,
READ_REGION_DONE. No writes, no update channel, no reset.
"""
import socket, sys, time, hashlib

IP, PORT = "169.254.1.2", 3074


def build_pkt(cmd, params=()):
    head = bytes([0x20 | ((cmd >> 8) & 0x0F), cmd & 0xFF, 0x80])
    if params:
        body = bytes([len(params)])
        for desc, data in params:
            body += bytes([desc]) + data
        return head + body
    return head + b"\x00"


def p1(val):
    return [(0x01, bytes([val]))]


def recv_pkt(sock, timeout=6):
    sock.settimeout(timeout)
    try:
        return sock.recv(1600)
    except socket.timeout:
        return b""


def parse_params(data):
    if len(data) < 5:
        return []
    i, params = 4, []
    while i < len(data):
        d = data[i]
        scale, plen = d & 0xC0, d & 0x3F
        if scale == 0x40:
            plen *= 4
        elif scale == 0xC0:
            plen *= 512
        params.append(data[i + 1:i + 1 + plen])
        i += 1 + plen
    return params


def hexs(b, n=64):
    return " ".join(f"{x:02x}" for x in b[:n])


def main():
    region = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    outfile = sys.argv[2] if len(sys.argv) > 2 else f"fw1100_region{region}.bin"

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(6)
    try:
        s.connect((IP, PORT))
    except Exception as e:
        print(f"CONNECT FAILED: {e}")
        sys.exit(1)

    # health: GET_SYSTEM_INFO
    s.sendall(build_pkt(0x61))
    rsp = recv_pkt(s, 5)
    if not rsp:
        print("DEVICE SILENT - no system-info response. Aborting.")
        sys.exit(2)
    pl = parse_params(rsp)
    if len(pl) >= 8:
        print(f"health OK: arch={int.from_bytes(pl[2],'big')} "
              f"fw={int.from_bytes(pl[3],'big')}.{int.from_bytes(pl[4],'big')} "
              f"skin={int.from_bytes(pl[6],'big')} board=0x{int.from_bytes(pl[7],'big'):04x}")
    else:
        print(f"health odd: {hexs(rsp)}")

    # warm-up: GET_GUID (session order per GetIdentity)
    s.sendall(build_pkt(0x67))
    recv_pkt(s, 5)

    # region size
    s.sendall(build_pkt(0x47, p1(region)))
    rsp = recv_pkt(s)
    pl = parse_params(rsp)
    if not pl or len(pl[0]) < 4:
        print(f"READ_REGION r={region} failed: {hexs(rsp)}")
        sys.exit(3)
    size = int.from_bytes(pl[0], "big")
    print(f"region {region}: size={size} (0x{size:x})")

    # data loop
    buf = bytearray()
    max_iter = size // 256 + 500
    it, t0 = 0, time.time()
    while len(buf) < size and it < max_iter:
        it += 1
        s.sendall(build_pkt(0x48, p1(region)))
        rsp = recv_pkt(s, 10)
        if not rsp:
            print(f"timeout at iter {it} ({len(buf)} bytes)")
            break
        if rsp[1] != 0x48:
            print(f"stream end at iter {it} (cmd=0x{rsp[1]:02x}, {len(buf)} B)")
            break
        pl = parse_params(rsp)
        if len(pl) < 3:
            print(f"bad params iter {it}")
            break
        chunk, ln = pl[1], int.from_bytes(pl[2], "big")
        if ln == 0:
            print(f"zero chunk iter {it}")
            break
        buf += chunk[:ln]
        if it % 200 == 0:
            print(f"  {it} chunks, {len(buf)} B, {time.time()-t0:.1f}s", flush=True)

    s.sendall(build_pkt(0x49, p1(region)))
    rsp = recv_pkt(s, 5)
    print(f"DONE rsp={hexs(rsp, 16)}")
    s.close()

    with open(outfile, "wb") as f:
        f.write(buf)
    print(f"saved {len(buf)} bytes -> {outfile}")
    print(f"sha256={hashlib.sha256(buf).hexdigest()}")
    print(f"first64={hexs(buf, 64)}")
    print(f"last64 ={hexs(buf[-64:], 64)}")


if __name__ == "__main__":
    main()