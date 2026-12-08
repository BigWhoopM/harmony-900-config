#!/usr/bin/env python3
"""Read-only z-protocol probe for Harmony 1100 (MDLM-BLAN over USB, TCP 3074).

Queries ONLY (no writes, no update channel, no reset):
  - GET_SYSTEM_INFO (0x61): identity, arch, fw, skin, board
  - GET_GUID        (0x67): serial
  - GET_REGION_IDS  (0x6e): region list
  - GET_REGION_VERSION (0x6f): per-region version
  - READ_REGION     (0x47): region size (header only, then DONE)

Framing per libconcord CRemoteZ_USBNET::Write / protocol_z.txt:
  pkt = [0x20 | (cmd>>8), cmd & 0xFF, 0x80, nparams|0x00, param...]
  param = [desc][bytes];  desc: bits7-6 scale (00=x1, 01=x4, 11=x512), bits5-0 size
"""
import socket
import sys
import time

IP, PORT = "169.254.1.2", 3074
TIMEOUT = 6

REGION_NAMES = {
    0: "BOOTLOADER", 1: "SAFEMODE", 2: "APPLICATION", 3: "EMBEDDING_CONFIG",
    4: "USER_CONFIG", 5: "PIC_REGION", 6: "SPARE1", 7: "ZWAVE",
    8: "BLASTER_CONFIG", 9: "STATE_VARIABLE", 10: "LOGGING_REGION",
    11: "SPARE2", 12: "SPARE3", 13: "SPARE4", 14: "SPARE5", 15: "SPARE6",
}


def build_pkt(cmd, params=()):
    """params: iterable of (desc_byte, data_bytes)"""
    head = bytes([0x20 | ((cmd >> 8) & 0x0F), cmd & 0xFF, 0x80])
    if params:
        body = bytes([len(params)])
        for desc, data in params:
            body += bytes([desc]) + data
        return head + body
    return head + b"\x00"


def p1(val):
    """single 1-byte parameter"""
    return [(0x01, bytes([val]))]


def recv_pkt(sock):
    sock.settimeout(TIMEOUT)
    data = b""
    try:
        while True:
            chunk = sock.recv(1600)
            if not chunk:
                break
            data += chunk
            break  # one packet per recv (libconcord assumption)
    except socket.timeout:
        pass
    return data


def parse_params(data):
    """returns (header4, [param_bytes,...]) or (None, [])"""
    if len(data) < 5:
        return None, []
    i = 4
    params = []
    while i < len(data):
        d = data[i]
        scale = d & 0xC0
        plen = d & 0x3F
        if scale == 0x40:
            plen *= 4
        elif scale == 0xC0:
            plen *= 512
        params.append(data[i + 1:i + 1 + plen])
        i += 1 + plen
    return data[:4], params


def hexs(b):
    return " ".join(f"{x:02x}" for x in b)


def query(sock, cmd, params=(), label=""):
    pkt = build_pkt(cmd, params)
    sock.sendall(pkt)
    rsp = recv_pkt(sock)
    hdr, pl = parse_params(rsp)
    print(f"\n[{label}] cmd=0x{cmd:02x} sent={hexs(pkt)}")
    print(f"  rsp({len(rsp)})={hexs(rsp[:80])}{'...' if len(rsp) > 80 else ''}")
    return hdr, pl, rsp


def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(TIMEOUT)
    t0 = time.time()
    s.connect((IP, PORT))
    print(f"connected to {IP}:{PORT} in {time.time()-t0:.2f}s")

    # 1. GET_SYSTEM_INFO
    hdr, pl, _ = query(s, 0x61, label="GET_SYSTEM_INFO")
    if len(pl) >= 8:
        vid = int.from_bytes(pl[0], "big")
        pid = int.from_bytes(pl[1], "big")
        arch = int.from_bytes(pl[2], "big")
        fwmaj = int.from_bytes(pl[3], "big")
        fwmin = int.from_bytes(pl[4], "big")
        fwtype = pl[5][0]
        skin = int.from_bytes(pl[6], "big")
        board = int.from_bytes(pl[7], "big")
        print(f"  VID=0x{vid:04x} PID=0x{pid:04x} ARCH/TYPE={arch} "
              f"FW={fwmaj}.{fwmin} type={fwtype} SKIN={skin} BOARD=0x{board:04x}")
        hw = board
        print(f"  hw bytes: major={hw>>8} minor={(hw>>4)&0xF} micro={hw&0xF}")
    else:
        print(f"  !! unexpected param count: {len(pl)}")

    # 2. GET_GUID
    hdr, pl, _ = query(s, 0x67, label="GET_GUID")
    if pl:
        print(f"  GUID={pl[0].hex()}")

    # 3. GET_REGION_IDS
    hdr, pl, _ = query(s, 0x6e, p1(0x01), label="GET_REGION_IDS")
    region_ids = []
    if pl:
        raw = pl[0]
        print(f"  region list raw ({len(raw)} bytes): {hexs(raw)}")
        region_ids = list(raw)
        print(f"  regions: {region_ids}")

    # 4. GET_REGION_VERSION for implied 0 + each listed region
    print("\n[REGION VERSIONS]")
    for r in [0] + region_ids:
        if r > 15:
            continue
        hdr, pl, _ = query(s, 0x6f, p1(r), label=f"REGION_VERSION r={r}")
        if pl and len(pl[0]) >= 2:
            v = int.from_bytes(pl[0], "big")
            name = REGION_NAMES.get(r, "?")
            print(f"  region {r:2d} ({name:16s}) version=0x{v:04x} ({v>>8}.{v&0xff})")

    # 5. READ_REGION sizes (header only, then DONE to close session)
    print("\n[REGION SIZES]")
    for r in [0, 1, 2, 3, 4, 5, 7, 8]:
        try:
            hdr, pl, rsp = query(s, 0x47, p1(r), label=f"READ_REGION r={r}")
            if pl and len(pl[0]) >= 4:
                size = int.from_bytes(pl[0], "big")
                name = REGION_NAMES.get(r, "?")
                print(f"  region {r:2d} ({name:16s}) size={size} (0x{size:x})")
            else:
                print(f"  region {r}: no size param (rsp[2]={rsp[2] if len(rsp)>2 else '?'})")
            # close the region session cleanly
            query(s, 0x49, p1(r), label=f"READ_REGION_DONE r={r}")
        except Exception as e:
            print(f"  region {r}: ERROR {e}")
            # try to recover connection
            try:
                s.close()
            except Exception:
                pass
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(TIMEOUT)
            s.connect((IP, PORT))
            print("  reconnected")

    s.close()
    print("\ndone")


if __name__ == "__main__":
    main()