# Locate HID report descriptors (by Usage Page start + known lengths) and summarize Input/Output/Feature reports
import sys, re
a = open(sys.argv[1], 'rb').read()
lens = [int(x, 16) for x in sys.argv[2].split(',')]
def parse(d):
    out, rid, size, cnt, page, usages = [], 0, 0, 0, 0, []
    i = 0
    while i < len(d):
        b = d[i]; n = {0: 0, 1: 1, 2: 2, 3: 4}[b & 3]; tag = b & 0xFC
        v = int.from_bytes(d[i+1:i+1+n], 'little'); i += 1 + n
        if tag == 0x04: page = v
        elif tag == 0x84: rid = v
        elif tag == 0x74: size = v
        elif tag == 0x94: cnt = v
        elif tag == 0x08: usages.append((page, v))
        elif tag in (0x80, 0x90, 0xB0):
            kind = {0x80: 'IN', 0x90: 'OUT', 0xB0: 'FEAT'}[tag]
            out.append((kind, rid, size * cnt, page, usages[:3]))
            usages = []
        elif tag in (0xA0, 0xC0): usages = []
    return out
for m in re.finditer(rb'(\x05\x01\x09[\x04\x05\x06]\xa1\x01|\x06[\x00-\xff]\xff\x09[\x00-\xff]\xa1\x01|\x05\x0c\x09\x01\xa1\x01)', a):
    o = m.start()
    for L in lens:
        d = a[o:o+L]
        if d.endswith(b'\xc0') :
            print(f'@{o:#07x} len {L:#x} ({L}) starts {d[:8].hex()}')
            sums = {}
            for kind, rid, bits, page, us in parse(d):
                k = (kind, rid); sums.setdefault(k, [0, page, us]); sums[k][0] += bits
            for (kind, rid), (bits, page, us) in sorted(sums.items()):
                print(f'    {kind:4} report id {rid:#04x}: {bits//8} bytes ({bits} bits) page {page:#06x} first usages {[(hex(p), hex(u)) for p,u in us]}')
