# Assemble the DualSense rumble fix for G8+ MFi fw 8900 / 9011 and write it as an mfifw.py edit file.
# usage: python3 -I mkpatch.py <pi32v2-isa dir> <area.bin> <out edits.txt> <block area offset: 22142 (8900), 220c8 (9011)> [raw]
# raw = calibration build: motor bytes 1:1 (no floor), same 20 s hold.
import sys
sys.path.insert(0, sys.argv[1])
from pi32v2isa import asm, elf, table, objdump

BASE = 0x1E00000
START = BASE + int(sys.argv[4], 16)  # DS5 output handler: motor bytes -> motor_set(), up to the 'goto' back
END = START + 0x38
# Stock bytes of the block (8900 and 9011 alike); the two call displacements (xx) differ per build.
STOCK = "5944442040200146e1e10f10103fb1ecfe00101659430146e1e10f10143fb1ecfe00141601174020" \
        "5a24bfeaxxxx411740215a24bfeaxxxx"

# 1..255 -> 104..255 (motor starts at ~105, measured), 0 = off; 20 s hold: the host's stop report ends it.
PROG = [
    (None, "r1 = b[r5+4] (u)"),            # motor_left (Android strong) -> motor 0
    (None, "if (r1 == 0) goto {L0}"),
    (None, "r1 = r1 * 19"),
    (None, "r1 = r1 >> 5"),
    (None, "r1 = r1 + 104"),
    ("L0", "r0 = 0"),
    (None, "r2 = 20000"),
    (None, "call {MS}"),
    (None, "r1 = b[r5+3] (u)"),            # motor_right (Android weak) -> motor 1
    (None, "if (r1 == 0) goto {L1}"),
    (None, "r1 = r1 * 19"),
    (None, "r1 = r1 >> 5"),
    (None, "r1 = r1 + 104"),
    ("L1", "r0 = 1"),
    (None, "r2 = 20000"),
    (None, "call {MS}"),
]


RAW = [
    (None, "r1 = b[r5+4] (u)"),
    (None, "r0 = 0"),
    (None, "r2 = 20000"),
    (None, "call {MS}"),
    (None, "r1 = b[r5+3] (u)"),
    (None, "r0 = 1"),
    (None, "r2 = 20000"),
    (None, "call {MS}"),
]
if len(sys.argv) > 5 and sys.argv[5] == "raw":
    PROG = RAW


def code(text):
    o = elf.read(asm.assemble_source(text + "\n", "x.s"))
    return bytes(next(s for s in o.sections if s.name == ".text").data)


def layout(sizes):
    addrs, a = [], START
    for n in sizes:
        addrs.append(a)
        a += n
    return addrs, a


area = open(sys.argv[2], "rb").read()
old = area[START - BASE:END - BASE].hex()
if len(old) != len(STOCK) or any(c != "x" and c != o for c, o in zip(STOCK, old)):
    sys.exit("area does not hold the stock DS5 rumble block at this offset")
dec = objdump.decoder_for(table.load(table.TABLE))
_, _, n, text = dec.decode(area, START - BASE + 0x2A)  # first 'call motor_set'
MOTOR_SET = START + 0x2A + n + int(text.split()[-1])  # motor_set(idx, strength 0-255, duration ms)
print(f"motor_set at {MOTOR_SET:08x}")

sizes = [len(code(t.format(L0=0, L1=0, MS=0))) for _, t in PROG]
for _ in range(5):  # re-layout until the sizes settle (branch forms depend on distance)
    addrs, end = layout(sizes)
    labels = {lab: addrs[i] for i, (lab, _) in enumerate(PROG) if lab}
    out = []
    for i, (_, t) in enumerate(PROG):
        nxt = addrs[i] + sizes[i]
        tgt = {k: v - nxt for k, v in labels.items()}
        tgt["MS"] = MOTOR_SET - nxt
        out.append(code(t.format(**tgt)))
    new = [len(b) for b in out]
    if new == sizes:
        break
    sizes = new
blob = b"".join(out)
nop = code("nop")
if len(blob) > END - START or (END - START - len(blob)) % len(nop):
    sys.exit(f"does not fit: {len(blob)} bytes")
blob += nop * ((END - START - len(blob)) // len(nop))

off = 0
while off < len(blob):
    _, _, n, text = dec.decode(blob, off)
    extra = ""
    m = text.split()
    if m[0] == "call" or "goto" in text:
        extra = f"  -> {START + off + n + int(m[-1]):08x}"
    print(f"{START + off:08x}: {blob[off:off + n].hex(' '):<18} {text}{extra}")
    off += n

with open(sys.argv[3], "w") as f:
    f.write(f"# G8+ MFi ({sys.argv[2]}), DualSense mode (Home + X + Y): system rumble fix.\n")
    f.write(f"# DS5 output report 0x02 handler {START:#X}..{END:#X}: motor bytes were x15 (max from 17/255) and held\n")
    f.write("# 100 ms (motor never spins up; Linux sends one report per start/stop). Now "
            + ("1:1 (calibration)" if PROG is RAW else "1..255 -> 104..255") + " and 20 s hold.\n")
    f.write(f"{START - BASE:x}:{blob.hex()}\n")
print("written", sys.argv[3], len(blob), "bytes")
