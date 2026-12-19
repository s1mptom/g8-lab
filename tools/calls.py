# Build callers map from linear disassembly: call target = addr + insn_len + offset
import re, sys, json
calls = []
funcs = []
prev = None
for line in open(sys.argv[1]):
    addr = int(line[:8], 16); raw = line[10:28].split(); n = len(raw)
    t = line[29:].strip()
    if t.startswith('[--sp] = {rets') or t.startswith('[--sp] = rets'): funcs.append(addr)
    m = re.fullmatch(r'call (-?\d+)', t)
    if m: calls.append((addr, addr + n + int(m.group(1))))
json.dump({'calls': calls, 'funcs': funcs}, open(sys.argv[2], 'w'))
print(len(calls), 'calls', len(funcs), 'prologues')
