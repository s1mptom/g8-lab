# Resolve base+offset data references in a pi32v2 linear disassembly (heuristic constant tracking per function)
import re, sys, json
B = 0x1E00000
lines = open(sys.argv[1]).read().splitlines()
out = []  # (insn_addr, target)
const = {}
reg = r'r(\d+)'
for line in lines:
    addr = int(line[:8], 16)
    t = line[29:].split('#')[0].strip()
    if t.startswith('[--sp] = {rets') or t in ('rts',) or t.startswith('{pc') or t.startswith('pc ='):
        const = {}
        continue
    if t.startswith('call'):
        for r in range(0, 4): const.pop(r, None)
        continue
    m = re.fullmatch(reg + r' = (\d+)', t)
    if m:
        a, v = int(m.group(1)), int(m.group(2))
        const[a] = v
        if v >= 0x1000: out.append((addr, v))
        continue
    m = re.fullmatch(reg + r' = ' + reg + r' ([+-]) (\d+)', t)
    if m:
        a, b, s, k = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4))
        if b in const:
            v = const[b] + (k if s == '+' else -k); const[a] = v; out.append((addr, v))
        else: const.pop(a, None)
        continue
    m = re.fullmatch(reg + r' = ' + reg, t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if b in const: const[a] = const[b]
        else: const.pop(a, None)
        continue
    m = re.fullmatch(reg + r' ([+-])= (\d+)', t)
    if m:
        a, s, k = int(m.group(1)), m.group(2), int(m.group(3))
        if a in const:
            const[a] += (k if s == '+' else -k); out.append((addr, const[a]))
        continue
    # memory operand with base+disp: [rN+K]
    for mm in re.finditer(r'\[r(\d+)\+(-?\d+)\]', t):
        b, k = int(mm.group(1)), int(mm.group(2))
        if b in const: out.append((addr, const[b] + k))
    m = re.match(r'(?:[bhd]\[)?r(\d+)(?:_r\d+)?\s*(=|\+=|-=|\|=|&=|\^=|<<=|>>=|<=|\*=)', t)
    if m and not t.startswith('['):
        const.pop(int(m.group(1)), None)
json.dump(out, open(sys.argv[2], 'w'))
print(len(out), 'refs')
