# Find USB device/config descriptors and HID report descriptors in a firmware blob
import sys, re, struct
a = open(sys.argv[1], 'rb').read()
print('== device descriptors')
for m in re.finditer(rb'\x12\x01(\x00\x02|\x10\x01|\x00\x01)', a):
    o = m.start(); d = a[o:o+18]
    if len(d) < 18: continue
    bcd, cls, sub, proto, mps, vid, pid, rel = struct.unpack('<HBBBBHHH', d[2:14])
    if mps not in (8, 16, 32, 64): continue
    print(f'  @{o:#07x} usb {bcd:04x} class {cls:02x}/{sub:02x}/{proto:02x} ep0 {mps} vid:pid {vid:04x}:{pid:04x} rel {rel:04x}')
print('== config descriptors')
for m in re.finditer(rb'\x09\x02', a):
    o = m.start(); tot = struct.unpack('<H', a[o+2:o+4])[0]; nif = a[o+4]
    if not (18 <= tot <= 512 and 1 <= nif <= 8 and a[o+9:o+11] in (b'\x09\x04', b'\x08\x0b')): continue
    print(f'  @{o:#07x} total {tot} interfaces {nif}')
    p, end = o + 9, o + tot
    while p < end and p + 2 <= len(a) and a[p] >= 2:
        ln, ty = a[p], a[p+1]; b = a[p:p+ln]
        if ty == 4: print(f'     if {b[2]} alt {b[3]} eps {b[4]} class {b[5]:02x}/{b[6]:02x}/{b[7]:02x}')
        elif ty == 5: print(f'        ep {b[2]:02x} attr {b[3]:02x} mps {struct.unpack("<H", b[4:6])[0]} int {b[6]}')
        elif ty == 0x21: print(f'        HID/class desc 21: {b.hex()}')
        elif ty == 0x0b: print(f'     IAD first {b[2]} count {b[3]} class {b[4]:02x}')
        else: print(f'        desc type {ty:02x} len {ln}: {b[:12].hex()}')
        p += ln
