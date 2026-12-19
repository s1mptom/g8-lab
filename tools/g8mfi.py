# Decrypt G8+ MFi ota.bin program area (JieLi SFC, key 0x3496, per jun182/controller-mod-tool mfifw.py) + CRC check
import struct, sys
POLY, KEY, BLK, AREA = 0x1021, 0x3496, 32, 0x5000
def crypt(d, key=KEY):
    out = bytearray(d)
    for o in range(0, len(out), BLK):
        s = (key ^ (o >> 2)) & 0xFFFF
        for i in range(o, min(o + BLK, len(out))):
            out[i] ^= s & 0xFF
            s = ((s << 1) & 0xFFFF) ^ (POLY if s & 0x8000 else 0)
    return out
def crc16(b, c=0):
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ POLY) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c
d = open(sys.argv[1], 'rb').read()
assert d[4:8] == b'G8MF', d[:16]
a = crypt(d[AREA:])
for i in range(3):
    e = a[i*32:(i+1)*32]
    hc, dc, addr, ln = struct.unpack('<HHII', e[:12])
    name = e[16:].split(b'\0')[0].decode('latin-1')
    lo, hi = (0x20, ln) if i == 0 else (addr, addr + ln)
    print(f'{name:14} 0x{lo:05x}-0x{hi:05x} hdr {"OK" if crc16(e[2:])==hc else "BAD"} data {"OK" if crc16(a[lo:hi])==dc else "BAD"}')
open(sys.argv[2], 'wb').write(a)
