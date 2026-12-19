# Linear disassembly of the decrypted G8+ MFi area (runtime addr = area offset + 0x1E00000)
import sys
sys.path.insert(0, sys.argv[1])  # pi32v2-isa checkout
from pi32v2isa import table, objdump
area = open(sys.argv[2], 'rb').read()
lo, hi = int(sys.argv[3], 16), int(sys.argv[4], 16)
dec = objdump.decoder_for(table.load(table.TABLE))
BASE = 0x1E00000
off = lo
out = sys.stdout
while off < hi:
    got = dec.decode(area, off)
    if got is None:
        n = 2; text = '.short 0x' + area[off:off+2][::-1].hex()
    else:
        _, _, n, text = got
    out.write(f'{BASE+off:08x}: {area[off:off+n].hex(" "):<18} {text}\n')
    off += n
