"""Assemble the 9516 patch set for official G8+ MFi 9011 and write it as an edit file.

usage: python3 -I tools/mk9516.py [out.txt]   (default patches/edits_9516.txt)
9516 = 9515 + the letter A looks which phone it is (Android or iPhone), and iPhone mode has its own LED colour (edit 7).

Edits, each checked against the stock bytes first:
1. DualSense rumble (output report 0x02): motor bytes 1:1, 20 s hold (= 9512). The block's spare bytes hold
   CFG, the helper used by edit 3.
2. Mode select: while M + Home are held the pad sends no buttons to the host and runs no other combo; a tap on
   A / B / X switches the mode at once (auto-detect / DualSense / Xbox 360); Y does nothing. Other keys held at the same
   time do not matter. The keys stay muted until all but the triggers are released: a trigger that rests off its zero
   counts as a held key. A short buzz marks the start. Hooked where the key scanner builds the key word (0x1E1A488).
   Every stock mode combo is gone: Start + Options (Android <-> Xbox), Home + X + Y (DualSense, 5 s after
   plugging in), M + Home (mode 17), Home + Y in Xbox mode, Start + Options in mode 11. The hook lives in their place.
3. GCM command 0x25 "set rumble": also takes per-motor min/max (bytes 5/7 and 9/11) and keeps them in the saved
   config, so the tool can tune rumble at run time. max = 0 keeps the saved min/max: GameSir's app sends zeros
   there (stock then drops min/max to 0/255 until a replug; 9513+ keeps them).
4. Marker: bcdDevice of the Android-mode device descriptors (3537:0112, three copies) = 0x9516, so G8 Lab can tell
   its firmware from UsbDevice.getVersion() without talking to the pad. The DualSense descriptor stays: Android
   picks DualSense key layouts by the input version (bcdDevice | 0x8000).
5. Mode after a restart (sleep is one: the main chip powers off and boots again): stock keeps only a saved DualSense mode
   and turns anything else into 17 (auto-detect: Android on a phone). Now Xbox 360 is kept too.
6. Light bar in DualSense mode: stock takes an output report that sets only a green / blue light bar for the sign of an
   Android host, switches to Android mode and saves it. Linux hid-playstation sends exactly that on connect whenever
   its output worker runs before the player LEDs are set, so it depends on the phone's timing. Now a DualSense mode
   chosen by the user stays; one found by auto-detect still gives way.
7. A = auto-detect, as after plugging in with no DualSense / Xbox 360 chosen: iPhone mode (13) on an iPhone, Android mode
   on anything else. Before, A forced Android mode, and iPhone mode came back only after a replug. iPhone mode lights
   turquoise; stock uses white there, the same as DualSense.
"""
import hashlib, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "third_party", "pi32v2-isa"))
from pi32v2isa import asm, elf, table, objdump

BASE = 0x1E00000
MOTOR_SET = 0x1E18C4A   # motor_set(idx, strength, ms)
MOTOR_CFG = 0x1E17FF2   # cfg_motor(idx, min, max, level 0-4): scale/min/max used by motor_set
MODE_SWITCH = 0x1E1A290  # usbd_mode_switch(mode)
BUZZ = 0x1E1A158         # buzz(ms): both motors at 255
USB_STATE = 0x4410        # b[+5] = current USB mode
SAVED_MODE = 0x50F4 + 365 # RAM copy of the saved config: the mode chosen last
SAVE = 0x1E19570         # sends the saved config to the PD chip
USB_RESTART = 0x1E18C10
USB_INIT = 0x1E17112     # sets up the class of the current USB mode
AFTER_COMBOS = 0x1E1AC4E  # key handler code after the stock mode combos

# USB modes: 7 Android (3537:0112), 6 Xbox 360 (xpad), 4 DualSense (054c:0ce6), 17 auto-detect,
# 13 iPhone (3537:0107, iAP2 accessory), only found by auto-detect. Key word bits: A 0, B 1, physical X 3 (checked on the pad:
# 9513's bit-3 combo answered to X), physical Y 4, Home 12, M 21.
SELECT_KEYS = 0x201000
X_BIT = 3
TRIGGERS = 0x300  # set while a trigger is off its zero, which for some triggers is always
COMBOS = [(1 << 0, 17), (1 << 1, 4), (1 << X_BIT, 6)]

DS5 = (0x1E220C8, 0x38,
       "5944442040200146e1e10f10103fb1ecfe00101659430146e1e10f10143fb1ecfe00141601174020"
       "5a24bfeaaab5411740215a24bfeaa5b5")
DS5_PROG = [
    (None, "r1 = b[r5+4] (u)"),     # motor_left (Android strong) -> motor 0
    (None, "r0 = 0"),
    (None, "r2 = 20000"),           # hold: the host's stop report ends it
    (None, "call {MOTOR_SET}"),
    (None, "r1 = b[r5+3] (u)"),     # motor_right (weak) -> motor 1
    (None, "r0 = 1"),
    (None, "r2 = 20000"),
    (None, "call {MOTOR_SET}"),
    (None, "goto {END}"),
    # CFG(r0 = motor, r1 = GCM packet + 4 * motor, r3 = level; r5 = saved config): min b[r1+5], max b[r1+7]
    # go to the saved config unless max is 0 (GameSir's app), then motor_cfg with the saved pair
    ("CFG", "r2 = b[r1+7] (u)"),
    (None, "r1 = b[r1+5] (u)"),
    (None, "r0 = r0 + r5"),
    (None, "if (r2 == 0) goto {KEEP}"),
    (None, "b[r0+124] = r1"),       # cfg+124/125 min, +128/129 max: loaded at boot (0x1E1AA7A) and by M + Up/Down
    (None, "b[r0+128] = r2"),
    ("KEEP", "r1 = b[r0+124] (u)"),
    (None, "r2 = b[r0+128] (u)"),
    (None, "r0 = r0 - r5"),
    (None, "goto {MOTOR_CFG}"),
]

# Key scanner, 0x1E1A488: "r6 = r0 | r2" builds the key word that goes both to the host report (via [sp] and
# r13+1472) and to the combo words ([r13+228] -> [232]...). Replaced by a call to SEL, which does it and may mute it.
HOOK = (0x1E1A488, 4, "90e10062")
HOOK_PROG = [(None, "call {SEL}")]

# Stock mode combos (r13 = key state, r9 = USB state, r10 = saved config): skipped; SEL takes their bytes.
# b[r13+660] was the Start + Options latch (only used there): now "mode select active".
COMBOS_AREA = (0x1E1AB66, 0xE8, "sha256:8169d9a43f92b8b5576aac1031ab634bb741add164bdd0558ecb40ca2e5fd4e8")
COMBOS_PROG = [
    (None, "goto {AFTER_COMBOS}"),
    ("SEL", "r6 = r0 | r2"),            # the scanner's own instruction
    (None, f"r0 = {SELECT_KEYS}"),       # M + Home
    (None, "r1 = r6 & r0"),
    (None, "r2 = 660"),
    (None, "if (r1 == r0) goto {PICK0}"),
    (None, "r1 = b[r13+r2] (u)"),
    (None, "if (r1 == 0) goto {RET}"),   # no selection going on: keys pass
    (None, f"r1 = r6 & {~TRIGGERS & 0xFFFFFFFF:#x}"),
    (None, "if (r1 == 0) goto {DONE}"),
    (None, "r6 = 0"),                    # after a selection: mute until every key is up
    ("RET", "rts"),
    ("DONE", "b[r13+r2] = r1"),          # all released: selection over
    (None, "rts"),
    ("PICK0", "[--sp] = {{rets, r4}}"),
    (None, "r4 = r6"),
    (None, "r4 ^= r0"),                  # the other keys held with M + Home
    (None, "r6 = 0"),                    # nothing reaches the host or the stock combos
    (None, "r1 = b[r13+r2] (u)"),
    (None, "if (r1 != 0) goto {PICK}"),
    (None, "r1 = 1"),
    (None, "b[r13+r2] = r1"),
    (None, "r0 = 150"),
    (None, "call {BUZZ}"),               # selection starts
] + [x for i, (bit, mode) in enumerate(COMBOS[:-1])
        for x in (("PICK" if i == 0 else None, f"r0 = {mode}"), (None, f"if ((r4 & {bit}) != 0) goto {{SW}}"))] + [
    (None, f"r0 = {COMBOS[-1][1]}"),
    (None, f"if ((r4 & {COMBOS[-1][0]}) == 0) goto {{OUT}}"),
    ("SW", "r2 = 660"),
    (None, "r1 = b[r13+r2] (u)"),
    (None, "if (r0 == r1) goto {OUT}"),  # done for this press: auto-detect ends in another mode while A is still down
    (None, "b[r13+r2] = r0"),
    (None, f"r1 = {USB_STATE}"),
    (None, "r1 = b[r1+5] (u)"),
    (None, "if (r0 == r1) goto {OUT}"),  # already there
    (None, "if (r0 == 17) goto {AUTO}"),
    (None, "call {MODE_SWITCH}"),
    ("OUT", "{{pc, r4}} = [sp++]"),
    # AUTO: MODE_SWITCH(17), but cfg+368 = 7: detection takes that mode for any host that is not an iPhone or a PS5.
    # MODE_SWITCH would put 17 there, and a phone taken for a PC would get Xbox 360, where G8 Lab cannot flash.
    ("AUTO", f"r1 = {SAVED_MODE}"),
    (None, "b[r1+0] = r0"),
    (None, "r2 = 7"),
    (None, "b[r1+3] = r2"),
    (None, f"r1 = {USB_STATE}"),
    (None, "b[r1+5] = r0"),
    (None, "call {SAVE}"),
    (None, "call {USB_RESTART}"),
    (None, "call {USB_INIT}"),
    (None, "goto {OUT}"),
    # SAVED(r0 = 365, r2 = saved mode; r7 = saved config) -> r1 = mode to start in; what is not kept is saved as 17
    ("SAVED", "r1 = r2"),
    (None, "r2 = r2 & 0xFD"),
    (None, "if (r2 == 4) goto {KEPT}"),  # 4 DualSense, 6 Xbox 360
    (None, "r1 = 17"),
    (None, "b[r7+r0] = r1"),
    ("KEPT", "rts"),
    # LIGHT: the host set the light bar in DualSense mode. A chosen DualSense mode (saved 4) stays
    ("LIGHT", f"r0 = {SAVED_MODE}"),
    (None, "r0 = b[r0+0] (u)"),
    (None, "if (r0 == 4) goto {KEPT}"),
    (None, "r0 = 7"),
    (None, "goto {MODE_SWITCH}"),
]

# "r1 = 4; if (r2 != 4) { r1 = 17; b[r7+r0] = r1 }": when the saved settings arrive after a start
START = (0x1E1D1A6, 12, "4124b2e804404131d8ee7110")
START_PROG = [(None, "call {SAVED}")]
# The same with r1 = 365 and the mode in r0: when the PD chip reports a change of the USB switch
USB_SW = (0x1E18DFE, 20, "41e06d01d8ee70214024b2e804404031d8ee7101")
USB_SW_PROG = [
    (None, "r0 = 365"),
    (None, "r2 = b[r7+r0] (u)"),
    (None, "call {SAVED}"),
    (None, "r0 = r1"),
]
# "r0 = 7; call MODE_SWITCH": DualSense output report with nothing but a green / blue light bar
LIGHTBAR = (0x1E2208C, 6, "4027bfeaffc0")
LIGHTBAR_PROG = [(None, "call {LIGHT}")]
# LED colour of iPhone mode once the phone accepted the pad (before that the LED is off): 0xRRGGBB, stock 0xFFFFFE
LED = (0x1E214AE, 6, "c1fffeffff00")
LED_PROG = [(None, f"r1 = {0x00FFFF}")]

GCM25 = (0x1E2022C, 0x3A,
         "04f180a168444139f4f100316a48f4f120014560a0e1103252ee54088014"
         "7a3f4520bfead0be4bf00100406050ee040873e1f0004021bfeac6be")
GCM25_PROG = [
    (None, "@" + GCM25[2][:56]),     # stock: r4 = cfg holder; levels b[4]/25, b[8]/25 -> saved config +132
    (None, "r1 = r6"),
    (None, "r0 = 0"),
    (None, "call {CFG}"),
    (None, "r0 = b[r5+132] (u)"),
    (None, "r3 = r0 & 0xFFFFFF0F"),
    (None, "r1 = r6 + 4"),
    (None, "r0 = 1"),
    (None, "call {CFG}"),
    (None, "r5 = 0"),                # the stock code after this expects r5 = 0, r11 = 1
    (None, "r11 = 1"),
]

dec = objdump.decoder_for(table.load(table.TABLE))


def code(text):
    if text.startswith("@"):  # raw stock bytes, kept as they are
        return bytes.fromhex(text[1:])
    o = elf.read(asm.assemble_source(text + "\n", "x.s"))
    return bytes(next(s for s in o.sections if s.name == ".text").data)


def assemble(blocks, syms):
    """blocks: [(start, size, prog)] sharing labels; returns {start: bytes} padded with nops."""
    sizes = {b[0]: [len(code(t.format(**{k: 0 for k in "MOTOR_SET MOTOR_CFG MODE_SWITCH AFTER_COMBOS BUZZ END CFG KEEP SEL PICK0 PICK RET DONE SW OUT SAVED KEPT LIGHT AUTO SAVE USB_RESTART USB_INIT".split()})))
                    for _, t in b[2]] for b in blocks}
    for _ in range(8):  # re-layout until the sizes settle (branch forms depend on distance)
        addrs, labels = {}, dict(syms)
        for start, size, prog in blocks:
            a, addrs[start] = start, []
            for i, (lab, _) in enumerate(prog):
                addrs[start].append(a)
                if lab: labels[lab] = a
                a += sizes[start][i]
            labels.setdefault("END", start + size) if start == DS5[0] else None
        out, new = {}, {}
        for start, size, prog in blocks:
            parts = []
            for i, (_, t) in enumerate(prog):
                nxt = addrs[start][i] + sizes[start][i]
                parts.append(code(t.format(**{k: v - nxt for k, v in labels.items()})))
            new[start] = [len(p) for p in parts]
            out[start] = b"".join(parts)
        if new == sizes:
            break
        sizes = new
    nop = code("nop")
    for start, size, _ in blocks:
        n = size - len(out[start])
        if n < 0 or n % len(nop):
            sys.exit(f"{start:08x}: {len(out[start])} bytes do not fit in {size}")
        out[start] += nop * (n // len(nop))
    return out, labels


def show(start, blob):
    off = 0
    while off < len(blob):
        _, _, n, text = dec.decode(blob, off)
        m = text.split()
        extra = f"  -> {start + off + n + int(m[-1]):08x}" if m[0] in ("call", "goto") or " goto " in text else ""
        print(f"{start + off:08x}: {blob[off:off + n].hex(' '):<18} {text}{extra}")
        off += n


# bcdDevice (descriptor + 12) of the three 3537:0112 device descriptors
MARKER = [(0x1E2E848, 2, "0001"), (0x1E2E85A, 2, "0001"), (0x1E2E86C, 2, "0000")]
MARKER_BYTES = (0x9516).to_bytes(2, "little")

area = open(os.path.join(ROOT, "firmware", "9011", "area.bin"), "rb").read()
for start, size, stock in (DS5, HOOK, COMBOS_AREA, GCM25, START, USB_SW, LIGHTBAR, LED, *MARKER):
    have = area[start - BASE:start - BASE + size]
    have = "sha256:" + hashlib.sha256(have).hexdigest() if stock.startswith("sha256:") else have.hex()
    if have != stock:
        sys.exit(f"{start:08x}: not the stock 9011 bytes\n have {have}\n want {stock}")

syms = {"MOTOR_SET": MOTOR_SET, "MOTOR_CFG": MOTOR_CFG, "MODE_SWITCH": MODE_SWITCH, "AFTER_COMBOS": AFTER_COMBOS,
        "BUZZ": BUZZ, "SAVE": SAVE, "USB_RESTART": USB_RESTART, "USB_INIT": USB_INIT}
blocks = [(DS5[0], DS5[1], DS5_PROG), (HOOK[0], HOOK[1], HOOK_PROG), (COMBOS_AREA[0], COMBOS_AREA[1], COMBOS_PROG),
          (GCM25[0], GCM25[1], GCM25_PROG), (START[0], START[1], START_PROG), (USB_SW[0], USB_SW[1], USB_SW_PROG),
          (LIGHTBAR[0], LIGHTBAR[1], LIGHTBAR_PROG), (LED[0], LED[1], LED_PROG)]
out, labels = assemble(blocks, syms)
for start, size, _ in MARKER:
    assert area[start - BASE - 12:start - BASE - 4] == bytes.fromhex("1201") + area[start - BASE - 10:start - BASE - 4] \
        and area[start - BASE - 4:start - BASE] == bytes.fromhex("37351201"), hex(start)
for start, blob in out.items():
    print(f"-- {start:08x} ({len(blob)} bytes)")
    show(start, blob)
out.update({start: MARKER_BYTES for start, _, _ in MARKER})

dst = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "patches", "edits_9516.txt")
with open(dst, "w") as f:
    f.write("# G8+ MFi 9011 -> 9516 (tools/mk9516.py): DualSense rumble 1:1 + 20 s hold; modes only by M + Home\n")
    f.write(f"# (held: buttons muted) + tap A auto-detect / B DualSense / X Xbox 360 (key bit {X_BIT}), stock mode combos removed;\n")
    f.write("# Xbox 360 kept after sleep / replug, like DualSense; a light bar report does not end a chosen DualSense mode;\n")
    f.write("# GCM 0x25 takes per-motor min/max (bytes 5/7, 9/11, max 0 = keep saved). Android-mode bcdDevice = 0x9516; iPhone mode LED turquoise.\n")
    for start, blob in out.items():
        f.write(f"{start - BASE:x}:{blob.hex()}\n")
print("written", dst)
