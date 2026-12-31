"""Small pi32v2 interpreter: runs the pad's own firmware code (area.bin). ROM, OS and peripherals are Python hooks
(see tools/test_modes.py). Instructions are decoded by third_party/pi32v2-isa and translated from its text."""
import math, os, re, struct, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'third_party', 'pi32v2-isa'))
from pi32v2isa import table, objdump, codec
DEC = objdump.decoder_for(table.load(table.TABLE), 'r3', ('instrev3',))
M32 = 0xFFFFFFFF
FLASH, RAMIMG, RAMLEN = 0x1E00000, 0x34C28, 0x475C


def s32(v): v &= M32; return v - (1 << 32) if v >> 31 else v
def sx(v, n): v &= (1 << n) - 1; return v - (1 << n) if v >> (n - 1) else v


class Stop(Exception): pass


class Emu:
    def __init__(self, area):
        self.area = bytes(area)
        self.ram = bytearray(0x40000)
        self.ram[:RAMLEN] = self.area[RAMIMG:RAMIMG + RAMLEN]
        self.R = [0] * 18            # r0..r15, sp, rets
        self.R[16] = 0x3F000
        self.c = self.vnz = 0
        self.pc = 0
        self.mmio = {}
        self.hooks = {}
        self.code = {}
        self.n = 0
        self.cond = None             # [then_left, else_left] of the open if-block, and whether it holds
        self.trace = None
        self.resume = {}

    # --- memory
    def ld(self, a, n, signed=False):
        a &= M32
        if 0x2000000 <= a < 0x2040000: a -= 0x2000000
        if a + n <= len(self.ram): v = int.from_bytes(self.ram[a:a + n], 'little')
        elif FLASH <= a < FLASH + len(self.area): v = int.from_bytes(self.area[a - FLASH:a - FLASH + n], 'little')
        else: v = self.io_read(a, n)
        return sx(v, 8 * n) & M32 if signed else v

    def st(self, a, n, v):
        a &= M32
        if a + n <= len(self.ram): self.ram[a:a + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, 'little')
        elif FLASH <= a < FLASH + len(self.area): raise Stop('write to flash %x at %x' % (a, self.pc))
        else: self.io_write(a, n, v)

    def io_read(self, a, n): return self.mmio.get(a, 0)
    def io_write(self, a, n, v): self.mmio[a] = v & M32
    def b(self, a): return self.ram[a]
    def w(self, a): return struct.unpack_from('<I', self.ram, a)[0]

    def flags(self, a, b, cin):
        a &= M32; b &= M32; r = a + b + cin
        self.c = r >> 32; r &= M32
        self.vnz = ((a ^ r) & (b ^ r)) >> 31 | (r == 0) << 2 | (r >> 31) << 3
    def psr(self): return self.vnz | self.c << 1

    # --- decode: instruction text -> python function(e)
    def fetch(self, a):
        got = self.code.get(a)
        if got: return got
        if 0x2000000 <= a < 0x2000000 + RAMLEN: data, off = self.area, a - 0x2000000 + RAMIMG
        elif FLASH <= a < FLASH + len(self.area): data, off = self.area, a - FLASH
        else: raise Stop('pc %x' % a)
        d = DEC.decode(data, off)
        if not d: raise Stop('undecodable at %x' % a)
        insn, vals, n, text = d
        got = self.code[a] = (compile_insn(insn, vals, text, a, n), n, text, text.rstrip().endswith('#'))
        return got

    def step(self):
        a = self.pc
        if a in self.resume: self.cond = self.resume.pop(a)      # back from a call made inside an if-block
        h = self.hooks.get(a)
        if h:
            r = h(self)
            if r is not None: self.R[0] = r & M32
            if self.pc == a: self.pc = self.R[17]
            return
        f, n, text, pair = self.fetch(a)
        self.n += 1
        if self.trace: self.trace(a, text)
        run = True
        if self.cond:
            c = self.cond
            if c[0] > 0: run = c[2]; c[0] -= 1
            else: run = not c[2]; c[1] -= 1
            if c[0] == 0 and c[1] == 0: self.cond = None
        nxt = a + n
        if pair:
            f2, n2, t2, _ = self.fetch(a + n)
            nxt += n2
            self.pc = nxt
            if run:
                old = self.R[:]
                f(self)
                new = self.R; self.R = old[:]
                f2(self)
                for i in range(18):
                    if new[i] != old[i]: self.R[i] = new[i]
            return
        self.pc = nxt
        if run:
            f(self)
            if self.pc != nxt and self.cond and '{' not in text:
                if text.startswith('call'): self.resume[nxt] = self.cond
                self.cond = None

    def call(self, addr, *args, limit=20_000_000):
        """Run a function to its return; the caller's registers are kept."""
        save, spc, scond = self.R[:], self.pc, self.cond
        self.R[:len(args)] = [x & M32 for x in args]
        self.R[17], self.pc, self.cond = 0xDEAD0000, addr, None
        stop = self.n + limit
        while self.pc != 0xDEAD0000:
            self.step()
            if self.n > stop: raise Stop('limit in %x, pc %x' % (addr, self.pc))
        r = self.R[0]
        self.R[:], self.pc, self.cond = save, spc, scond
        return r


REG = r'(?:r\d+|sp|rets|psr|reti)'
def reg(t):
    if t == 'sp': return 'R[16]'
    if t == 'rets': return 'R[17]'
    if t in ('psr', 'reti', 'retx', 'rete', 'sr4', 'usp', 'ssp', 'icfg'): return None
    return 'R[%d]' % int(t[1:])

def rlist(t):
    out = []
    for p in t.split(','):
        p = p.strip()
        if '-' in p:
            a, b = p.split('-'); a, b = int(a[1:]), int(b[1:])
            out += ['r%d' % k for k in range(a, b - 1, -1)]
        else: out.append(p)
    return out

MEM = re.compile(r'(\b[bhd])?\[([^\]]+)\](?: \((u|s)\))?')

def addr(t, pre, post, size):
    """python expression of the address; side effects go to pre/post"""
    m = re.fullmatch(r'\+\+(r\d+)=(\S+)', t)
    if m:
        r = reg(m.group(1)); pre.append(f'{r} = ({r} + ({ex(m.group(2))})) & M32'); return r
    m = re.fullmatch(r'(r\d+|sp)\+\+=(\S+)', t)
    if m:
        r = reg(m.group(1)); post.append(f'{r} = (A + ({ex(m.group(2))})) & M32'); return r
    m = re.fullmatch(rf'({REG})(?:\+(.+))?', t)
    if not m: raise Stop('addr ' + t)
    return reg(m.group(1)) + (f' + ({ex(m.group(2))})' if m.group(2) else '')

def ex(t):
    """register/constant expression -> python"""
    t = t.strip()
    t = re.sub(r'(r\d+)\.b(\d)', lambda m: f'(({reg(m.group(1))} >> {8 * int(m.group(2))}) & 0xFF)', t)
    t = re.sub(r'(r\d+)\.l\b', lambda m: f'({reg(m.group(1))} & 0xFFFF)', t)
    t = re.sub(r'(r\d+)\.h\b', lambda m: f'({reg(m.group(1))} >> 16)', t)
    t = re.sub(r'\br(\d+)_r(\d+)\b', lambda m: f'(R[{m.group(1)}] << 32 | R[{m.group(2)}])', t)
    t = re.sub(r'(?<![\w\[])(r\d+|sp|rets)\b', lambda m: reg(m.group(1)), t)
    return t

def cond(t, signed):
    if signed == 'f':
        m = re.fullmatch(r'(r\d+) (u?)(==|!=|<=|>=|<|>) (\S+)', t)
        x, y = f'fl({reg(m.group(1))})', f'fl({ex(m.group(4))})'
        q = f'{x} {m.group(3)} {y}'
        return f'({q} or {x} != {x} or {y} != {y})' if m.group(2) else q
    m = re.fullmatch(r'(.+?) (==|!=|<=|>=|<|>) (\S+)', t)
    if not m: raise Stop('cond ' + t)
    l, op, r = ex(m.group(1)), m.group(2), ex(m.group(3))
    if signed: return f's32({l}) {op} s32({r})'
    return f'(({l}) & M32) {op} (({r}) & M32)'

def compile_insn(insn, vals, text, a, n):
    t = text.split('#')[0].strip()
    nxt = a + n
    src = None
    if t.startswith(('nop', 'csync', 'ssync', 'idle', 'pfetch', 'cli', 'sti', 'swi', 'lockset', 'lockclr')): src = ['pass']
    elif t in ('rts', 'rti'): src = ['e.pc = R[17]']
    elif t.startswith('tbb'):
        src = [f'e.pc = {nxt} + 2 * e.ld({nxt} + {reg(t[5:-1])}, 1)']
    elif t.startswith('tbh'):
        src = [f'e.pc = {nxt} + 2 * e.ld({nxt} + {reg(t[5:-1])}, 2)']
    elif t.startswith('rep '):
        m = re.fullmatch(r'rep (\d+) (\S+)(?: \{)?', t); size, cnt = int(m.group(1)), m.group(2)
        def rep(e, size=size, cnt=cnt):
            k = e.R[int(cnt[1:])] if cnt[0] == 'r' else int(cnt)
            for _ in range(k):
                e.pc = nxt
                while e.pc < nxt + size: e.step()
            if cnt[0] == 'r': e.R[int(cnt[1:])] = 0
            e.pc = nxt + size
        return rep
    else:
        m = re.fullmatch(r'(call|goto) (-?\d+)', t)
        if m:
            to = nxt + int(m.group(2))
            src = ([f'R[17] = {nxt}'] if m.group(1) == 'call' else []) + [f'e.pc = {to}']
        m = re.fullmatch(r'(call|goto|callns) (r\d+)', t)
        if m: src = [f'x = {reg(m.group(2))} & ~1'] + ([f'R[17] = {nxt}'] if m.group(1) != 'goto' else []) + ['e.pc = x']
        m = re.fullmatch(r'(if[sf]?) \((.+)\) goto (-?\d+)', t)
        if m: src = [f'if {cond(m.group(2), m.group(1)[2:])}: e.pc = {nxt + int(m.group(3))}']
        m = re.fullmatch(r'(if[sf]?) \((.+)\) \{', t)
        if m:
            def cnt(key):
                f = insn.fields[insn.block[key]]
                return codec.value(f, vals[insn.block[key]], len(insn.field_bits(insn.block[key])))
            src = [f'e.cond = [{cnt("then")}, {cnt("else")}, {cond(m.group(2), m.group(1)[2:])}]']
        m = re.fullmatch(r'\{(.+)\} = \[sp\+\+\]', t)
        if m:
            src = []
            for r in reversed(rlist(m.group(1))):
                if r == 'pc': src.append('e.pc = e.ld(R[16], 4) & ~1')
                elif reg(r): src.append(f'{reg(r)} = e.ld(R[16], 4)')
                src.append('R[16] += 4')
        m = re.fullmatch(r'\[--sp\] = \{(.+)\}', t)
        if m:
            src = []
            for r in rlist(m.group(1)):
                src += ['R[16] -= 4', f'e.st(R[16], 4, {reg(r) or 0})']
        if t == '[--sp] = rets': src = ['R[16] -= 4', 'e.st(R[16], 4, R[17])']
        if t == 'pc = [sp++]': src = ['e.pc = e.ld(R[16], 4) & ~1', 'R[16] += 4']
        if src is None: src = assign(t)
    body = '\n '.join(src)
    env = dict(fl=fl, fb=fb, fdiv=fdiv, ftoi=ftoi, M32=M32, s32=s32, sx=sx, div=div, sdiv=sdiv, rev8=rev8, Stop=Stop)
    try: exec(f'def f(e):\n R = e.R\n {body}\n', env)
    except SyntaxError: raise Stop(f'cannot translate {a:x}: {text!r} -> {src}')
    f = env['f']
    f.src = body
    return f

def fl(v): return struct.unpack('<f', struct.pack('<I', v & M32))[0]
def fb(x):
    try: return struct.unpack('<I', struct.pack('<f', x))[0]
    except (OverflowError, ValueError): return 0x7F800000 if x > 0 else 0xFF800000
def fdiv(a, b): return a / b if b else (float('nan') if a == 0 or a != a else math.copysign(float('inf'), a))
def ftoi(x, k):
    if x != x: return 0
    if x in (float('inf'), float('-inf')): return 0x7FFFFFFF if x > 0 else -0x80000000
    return max(-0x80000000, min(0x7FFFFFFF, math.floor(x) if k == 'floor' else int(x)))

def div(a, b): return a // b if b else 0
def sdiv(a, b):
    a, b = s32(a), s32(b)
    return int(abs(a) // abs(b)) * (1 if (a < 0) == (b < 0) else -1) if b else 0
def rev8(v): return int.from_bytes((v & M32).to_bytes(4, 'little'), 'big')

SZ = {None: 4, 'b': 1, 'h': 2, 'd': 8}

def assign(t):
    pre, post = [], []
    m = re.fullmatch(r'(r\d+) ([-+]?)= (r\d+) ([-+*/]) (r\d+) \(f\)', t)
    if m:
        d, acc, x, op, y = reg(m.group(1)), m.group(2), f'fl({reg(m.group(3))})', m.group(4), f'fl({reg(m.group(5))})'
        v = f'fdiv({x}, {y})' if op == '/' else f'{x} {op} {y}'
        return [f'{d} = fb(fl({d}) {acc} {v})' if acc else f'{d} = fb({v})']
    m = re.fullmatch(r'(r\d+) = ([iu])tof\((r\d+)\)', t)
    if m: return [f'{reg(m.group(1))} = fb(float({"s32(" + reg(m.group(3)) + ")" if m.group(2) == "i" else reg(m.group(3))}))']
    m = re.fullmatch(r'(r\d+) = fto([iu])\((r\d+)\) \((\w+)\)', t)
    if m: return [f'{reg(m.group(1))} = ftoi(fl({reg(m.group(3))}), "{m.group(4)}") & M32']
    m = re.fullmatch(r'(r\d+) <= insert\((r\d+), p:(\d+), l:(\d+)\)', t)
    if m:
        d, s, p, l = reg(m.group(1)), reg(m.group(2)), int(m.group(3)), int(m.group(4))
        k = (1 << l) - 1
        return [f'{d} = (({d} & ~{k << p}) | (({s} & {k}) << {p})) & M32']
    m = re.fullmatch(r'(.+?) (<<=|>>=|>>>=|[-+*&|^]?=) (.+)', t)
    if not m: raise Stop('cannot parse ' + t)
    lhs, op, rhs = m.groups()
    sfx = ''
    q = re.fullmatch(r'(.+) \((u|s)\)', rhs)
    memr = MEM.fullmatch(rhs)
    if memr:
        k, at, sg = memr.groups()
        A = addr(at, pre, post, SZ[k])
        val = f'e.ld(A, {SZ[k]}, {sg == "s"})'
        out = pre + [f'A = {A}'] + [f'V = {val}'] + post
    else:
        if q: rhs, sfx = q.groups()
        out = [f'V = {value(rhs, sfx)}'] + carry(rhs)
    # destination
    d = re.fullmatch(r'(r\d+|sp|rets)', lhs)
    p = re.fullmatch(r'r(\d+)_r(\d+)', lhs)
    if d:
        r = reg(lhs)
        if op == '=': return out + [f'{r} = V & M32']
        if op == '>>>=': return out + [f'{r} = (s32({r}) >> (V & 63)) & M32']
        if op in ('+=', '-='): out.append(f'e.flags({r}, V, 0)' if op == '+=' else f'e.flags({r}, ~V, 1)')
        return out + [f'{r} = ({r} {op[:-1]} V) & M32']
    if p:
        hi, lo = p.groups()
        if op == '=': return out + [f'R[{hi}] = (V >> 32) & M32', f'R[{lo}] = V & M32']
        if op == '>>>=': return out + [f'V = sx(R[{hi}] << 32 | R[{lo}], 64) >> V', f'R[{hi}] = (V >> 32) & M32', f'R[{lo}] = V & M32']
        return out + [f'V = ((R[{hi}] << 32 | R[{lo}]) {op[:-1]} V)', f'R[{hi}] = (V >> 32) & M32', f'R[{lo}] = V & M32']
    mm = MEM.fullmatch(lhs)
    if not mm: raise Stop('lhs ' + lhs)
    if memr: raise Stop('mem to mem ' + t)
    k = mm.group(1); pre, post = [], []
    A = addr(mm.group(2), pre, post, SZ[k])
    if k == 'd' and not p:
        out = [x.replace('V = ', 'V = ', 1) for x in out]
    out = out + pre + [f'A = {A}']
    if op != '=': out.append(f'V = e.ld(A, {SZ[k]}) {op[:-1]} V')
    return out + [f'e.st(A, {SZ[k]}, V)'] + post

def carry(rhs):
    m = re.fullmatch(r'(\S+) ([-+]) (\S+?)( \+ c| - !c)?', rhs)
    if not m: return []
    l, op, r = ex(m.group(1)), m.group(2), ex(m.group(3))
    cin = 'e.c' if m.group(4) else ('0' if op == '+' else '1')
    return [f'e.flags({l}, {r if op == "+" else "~(" + r + ")"}, {cin})']

def value(rhs, sfx):
    if rhs == 'psr': return 'e.psr()'
    m = re.fullmatch(r'(u|s)extra\((r\d+), p:(\d+), l:(\d+)\)', rhs)
    if m:
        k, r, p, l = m.group(1), reg(m.group(2)), int(m.group(3)), int(m.group(4))
        return f'({r} >> {p}) & {(1 << l) - 1}' if k == 'u' else f'sx({r} >> {p}, {l})'
    m = re.fullmatch(r'(abs|rev8|clz|sat16)\((r\d+)\)', rhs)
    if m:
        r = reg(m.group(2))
        return {'abs': f'abs(s32({r}))', 'rev8': f'rev8({r})', 'clz': f'32 - {r}.bit_length()',
                'sat16': f'max(-32768, min(32767, s32({r})))'}[m.group(1)]
    m = re.fullmatch(r'(umin|umax|smin|smax)\((r\d+), (\S+)\)', rhs)
    if m:
        f, x, y = m.group(1), reg(m.group(2)), ex(m.group(3))
        return f'{f[1:]}({x}, {y})' if f[0] == 'u' else f'{f[1:]}(s32({x}), s32({y}))'
    m = re.fullmatch(r'(r\d+)\.(b\d|l|h)', rhs)
    if m:
        n = 8 if m.group(2)[0] == 'b' else 16
        return f'sx({ex(rhs)}, {n})' if sfx == 's' else ex(rhs)
    m = re.fullmatch(r'(\S+) / (\S+)', rhs)
    if m: return ('sdiv' if sfx == 's' else 'div') + f'({ex(m.group(1))}, {ex(m.group(2))})'
    m = re.fullmatch(r'(\S+) >>> (\S+)', rhs)
    if m: return f's32({ex(m.group(1))}) >> ({ex(m.group(2))} & 63)'
    m = re.fullmatch(r'(\S+) (<<|>>) (r\d+)', rhs)
    if m: return f'{ex(m.group(1))} {m.group(2)} ({ex(m.group(3))} & 63)'
    if sfx == 's' and ' * ' in rhs:
        x, y = rhs.split(' * '); return f's32({ex(x)}) * s32({ex(y)})'
    rhs = rhs.replace('- !c', '- (1 - e.c)').replace('+ c', '+ e.c')
    if re.search(r'[A-Za-z_]\w*\(', rhs): raise Stop('function in ' + rhs)
    return ex(rhs)
