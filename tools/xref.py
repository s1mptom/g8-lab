# xrefs: code immediates (decimal in disassembly) and 32-bit pointers in data, for given area offsets
import sys, re, struct
dis = open(sys.argv[1]).read().splitlines()
area = open(sys.argv[2], 'rb').read()
B = 0x1E00000
imm = {}
for line in dis:
    for m in re.finditer(r'(?<![\w+-])(\d{6,})(?!\d)', line.split(None, 1)[1] if ' ' in line else ''):
        imm.setdefault(int(m.group(1)), []).append(line.split(':')[0])
for spec in sys.argv[3:]:
    name, off = spec.split(':'); a = B + int(off, 16)
    code = imm.get(a, [])
    ptrs = [hex(m.start()) for m in re.finditer(re.escape(struct.pack('<I', a)), area)]
    print(f'{name:16} {off:>6} code {code[:8]} data-ptrs {ptrs[:8]}')
