"""Runs the patched firmware in an emulator (tools/emu.py) and checks what the pad does after a start and on M + Home.

usage: python3 tools/test_modes.py [edits.txt]   (default patches/edits_9516.txt; needs firmware/9011, see fetch_deps.sh)
The main chip's real code runs from boot; the two chips next to it are modelled by the packets they send: the USB-PD chip
(saved settings on request, sticks + a trigger every 3 ms) and the chip of the other half (keys + the other trigger).
There is no USB host, so mode 17 (auto-detect) stays 17 until a test reports what was found.
"""
import os, struct, sys
from multiprocessing import Pool
from emu import Emu, Stop, ROOT

STATE, CFG, USB_MODE = 0x5940, 0x50F4, 0x4415
ANDROID, DS5, XBOX, IPHONE, AUTO = 7, 4, 6, 13, 17
M, HOME, KEY = 1 << 21, 17, {'A': 3, 'B': 7, 'X': 8, 'Y': 9}     # M: key word bit; the rest: main chip pins


def patched(edits):
    a = bytearray(open(os.path.join(ROOT, 'firmware', '9011', 'area.bin'), 'rb').read())
    for l in open(edits):
        l = l.split('#')[0].strip()
        if l:
            o, new = l.split(':'); o, new = int(o, 16), bytes.fromhex(new)
            a[o:o + len(new)] = new
    return bytes(a)


def packet(*b):
    b = bytes(b); return b + bytes([sum(b) & 255])


class Pad:
    """wake: the PD chip already streams when the main chip starts (after sleep); else only from 1 s (after plugging in)."""
    def __init__(s, area, saved, wake, trigger=100):
        s.e, s.t, s.trigger = Emu(area), 0.0, trigger
        s.cfg = bytearray(380); s.cfg[6] = 1; s.cfg[12] = 0x7D
        s.cfg[14] = s.cfg[365] = s.cfg[368] = saved
        s.pins, s.keys3, s.buzz, s.uart, s.rx, s.replies = set(), 0, 0, [], [b'', b''], []
        s.next = {'sticks': 1.3 if wake else 1000.0, 'keys': 60.0}
        s.stub()
        s.e.call(0x1E26A6C)                                      # board init
        s.sleep(150)
        s.e.R[17], s.e.pc = 0xDEAD0000, 0x1E21086                # main task

    def stub(s):
        e, h = s.e, s.e.hooks
        def copy(e):
            for i in range(e.R[2]): e.st(e.R[0] + i, 1, e.ld(e.R[1] + i, 1))
        def fill(e):
            for i in range(e.R[2]): e.st(e.R[0] + i, 1, e.R[1])
        def compare(e): return int(any(e.ld(e.R[0] + i, 1) != e.ld(e.R[1] + i, 1) for i in range(e.R[2])))
        def uart_open(e):                                        # device: +4 link, +16 read, +20 write
            i, d = len(s.uart), 0x30000 + 64 * len(s.uart)
            for o, v in ((4, e.ld(e.R[0] + 24, 4)), (16, 0x3000000 + 16 * i), (20, 0x3000100 + 16 * i)): e.st(d + o, 4, v)
            s.uart.append((d, e.ld(e.R[0] + 20, 4)))
            return d
        def read(i):
            def f(e):
                b, s.rx[i] = s.rx[i][:e.R[1]], s.rx[i][e.R[1]:]
                for k, x in enumerate(b): e.st(e.R[0] + k, 1, x)
                return len(b)
            return f
        def write(e):
            if e.ld(e.R[0] + 2, 1) == 0xFA:                       # settings request: six fragments
                t = s.t + 0.6
                for i in range(0, 380, 67):
                    d = s.cfg[i:i + 67]; t += 0.4
                    s.replies.append((t, 0, packet(0xA4, len(d) + 5, 0xFA, i // 67 + 1, *d)))
            return e.R[1]
        def buzz(e): s.buzz += 1
        h[0x21127A8] = h[0x21127AC] = copy; h[0x21127B4] = fill; h[0x21127B0] = compare
        h[0x200191A] = lambda e: int(s.t)                         # ms since start
        h[0x2002A06] = lambda e: s.sleep(10 * e.R[0])             # OS delay
        h[0x200335E] = s.tick
        h[0x1E348F0] = uart_open
        for i in (0, 1): h[0x3000000 + 16 * i] = read(i); h[0x3000100 + 16 * i] = write
        h[0x1E1A090] = lambda e: int(e.R[0] not in s.pins)        # key pins: 0 = pressed
        h[0x1E257EA] = lambda e: 1                                # back button up
        h[0x1E191A0] = lambda e: 512
        h[0x1E1951C] = lambda e: s.trigger                        # raw trigger, 180..800 is the default range
        h[0x1E1A158] = buzz
        # logs, interrupts on/off, power registers, flash settings store, LEDs, USB start / stop, HID send
        for a in (0x1E05080, 0x1E04F98, 0x1E050D4, 0x1E05056, 0x200188C, 0x20018A8, 0x1E053AC, 0x1E05556, 0x1E0541A, 0x2002D14,
                  0x2002992, 0x2002930, 0x2000058, 0x20000A0, 0x2000A9A, 0x20007E6, 0x20000E2, 0x1E06768, 0x1E06842, 0x20008D8,
                  0x1E17112, 0x1E170E8, 0x1E18BEE, 0x1E16BDE, 0x1E17168): h[a] = lambda e: 0

    def sleep(s, ms):
        """Time passes: packets arrive through the firmware's own UART interrupt handler."""
        end = s.t + ms
        while True:
            ev = [(t, 0, k) for k, t in s.next.items()] + s.replies
            t, i, p = min(ev, key=lambda x: x[0])
            if t > end: break
            if p == 'sticks': s.next[p] = t + 3; p = packet(0xA5, 20, 0xF7, *struct.pack('<8H', *[2048] * 8))
            elif p == 'keys': s.next[p] = t + 3; i = 1; p = packet(0xA5, 20, 0xF4, *struct.pack('<I6H', s.keys3, *[2048] * 6))
            else: s.replies.remove((t, i, p))
            if i < len(s.uart):
                s.rx[i] += p; s.e.call(s.uart[i][1], s.uart[i][0], 3)
        s.t = end

    def tick(s, e):
        """The main loop waits for its 1 ms timer message."""
        s.sleep(1)
        if s.t >= s.until: raise Stop('time')
        e.st(e.R[0], 4, 0x100000); e.st(e.R[0] + 4, 4, 0x42000000)
        return 13

    def host(s, report):
        """The host sends an output report: the main loop gets the endpoint's message, then reads the data."""
        h, tick = s.e.hooks, s.e.hooks[0x200335E]
        def data(e):
            for i, b in enumerate(report): e.st(e.R[1] + i, 1, b)
            return len(report)
        def message(e):
            h[0x200335E] = tick
            e.st(e.R[0], 4, 0x100000); e.st(e.R[0] + 4, 4, 0x46000001)
            return 13
        h[0x1E1F3C8], h[0x200335E] = data, message
        s.run(50)

    def run(s, ms, pins='', keys3=0):
        s.pins, s.keys3, s.until = {HOME if k == 'H' else KEY[k] for k in pins}, keys3, s.t + ms
        try:
            while True: s.e.step()
        except Stop as x:
            if str(x) != 'time': raise
        s.e.pc = 0x200335E
        return s

    mode = property(lambda s: s.e.b(USB_MODE))
    keys = property(lambda s: s.e.w(STATE + 1472))                # the key word that goes to the host


def restart(k):
    area, saved, wake, want = k
    return f"{'wake' if wake else 'plug in'}, saved mode {saved}: starts in {want}", Pad(area, saved, wake).run(900).mode, want


def select(k):
    area, letter, trigger, want = k
    p = Pad(area, ANDROID, True, trigger).run(900)
    p.e.st(USB_MODE, 1, ANDROID if want != AUTO else DS5)
    p.run(100, 'H', M); p.run(100, 'H' + letter, M)
    muted, mode = p.keys & 0xFF, p.mode
    p.run(100); p.run(100, 'A')
    return f"M + Home + {letter}, resting trigger {trigger}: mode, keys sent meanwhile, buzzes, A works afterwards", \
        (mode, muted, p.buzz, p.keys & 1), (want, 0, 1, 1)


def autodetect(k):
    """M + Home + A from DualSense; the firmware's own detection then reports the host while A is still held."""
    area, found, want = k
    p = Pad(area, DS5, True).run(900)
    p.run(100, 'H', M); p.run(50, 'HA', M)
    searching = p.mode
    p.e.call(0x1E1EA82, found)
    p.run(200, 'HA', M); held = p.mode
    p.run(100); p.run(50, 'H', M); p.run(50, 'HA', M)              # a second press looks again
    return f"M + Home + A, detection result {found}: mode while searching, with A still held, saved mode, on the next press", \
        (searching, held, p.e.b(CFG + 365), p.mode), (AUTO, want, AUTO, AUTO)


def led(k):
    area, mode, want = k
    p = Pad(area, DS5, True).run(900)
    p.e.st(USB_MODE, 1, mode); p.e.st(STATE + 32, 1, 1); p.e.st(STATE + 460, 1, 1)   # USB ready, iPhone link up
    p.run(100)
    return f"LED colour in mode {mode}", f'{p.e.w(STATE + 600):06x}', want


def usb_switch(k):
    """The PD chip reports that its USB switch moved: the firmware restarts USB in the saved mode."""
    area, letter, want = k
    p = Pad(area, ANDROID, True).run(900)
    p.e.st(USB_MODE, 1, DS5 if want != DS5 else ANDROID)
    p.run(100, 'H', M); p.run(100, 'H' + letter, M); p.run(100)
    for v in (0, 1):
        p.replies.append((p.t + 1, 0, packet(0xA5, 5, 0xF6, v))); p.run(100)
    return f"M + Home + {letter}, then the USB switch moves: mode", p.mode, want


def lightbar(k):
    """Linux hid-playstation turns the light bar blue on connect; alone in a report, that is stock's sign of an Android host."""
    area, saved, want = k
    p = Pad(area, saved, True).run(900)
    p.e.st(USB_MODE, 1, DS5)
    report = bytes([2, 0, 4]) + bytes(44) + bytes([128])          # DS5 output report: only the light bar, blue 128
    p.host(report)
    motors = []
    p.e.hooks[0x1E18C4A] = lambda e: motors.append((e.R[0], e.R[1]))
    if want == DS5: p.host(bytes([2, 3, 0, 10, 200]) + bytes(43))  # rumble: right 10, left 200
    return f"DualSense, saved mode {saved}, the phone sets the light bar: mode, saved mode, rumble after it", \
        (p.mode, p.e.b(CFG + 365), motors), (want, want, [(0, 200), (1, 10)] if want == DS5 else [])


def check(k): return k[0](k[1])


if __name__ == '__main__':
    area = patched(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'patches', 'edits_9516.txt'))
    jobs = [(restart, (area, saved, wake, want)) for wake in (False, True) for saved, want in ((DS5, DS5), (XBOX, XBOX), (ANDROID, AUTO), (13, AUTO))]
    jobs += [(select, (area, l, t, m)) for t in (100, 200, 600) for l, m in (('A', AUTO), ('B', DS5), ('X', XBOX))]
    jobs += [(usb_switch, (area, 'B', DS5)), (usb_switch, (area, 'X', XBOX))]
    jobs += [(lightbar, (area, DS5, DS5)), (lightbar, (area, AUTO, ANDROID))]
    # 0, 7: Android; 2, 8: PC-like hosts, Android too so that G8 Lab can always reach the pad; 9: iPhone
    jobs += [(autodetect, (area, f, m)) for f, m in ((0, ANDROID), (7, ANDROID), (2, ANDROID), (8, ANDROID), (9, IPHONE))]
    jobs += [(led, (area, m, c)) for m, c in ((DS5, 'ffffff'), (XBOX, '00ff00'), (ANDROID, '0000ff'), (IPHONE, '00ffff'))]
    with Pool() as pool: res = pool.map(check, jobs, 1)
    for what, got, want in res: print('ok  ' if got == want else 'FAIL', what, '' if got == want else f'-> got {got}, want {want}')
    sys.exit(any(got != want for _, got, want in res))
