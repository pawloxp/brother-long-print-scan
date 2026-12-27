"""Print the record sequence of a stream with runs of G/Z rows folded into counts.

  python summarize_stream.py file.prn
"""
import sys
from pathlib import Path

from parse_stream import parse

b = Path(sys.argv[1]).read_bytes()
start = next(i for i, c in enumerate(b) if c != 0)
rec, stop, reason = parse(b, start)
print(f"{Path(sys.argv[1]).name}: {len(rec)} records, {reason}")

out, g, z = [], 0, 0
sum_F = count_I = 0


def flush():
    global g, z
    if g or z:
        out.append(f"[Gx{g} Zx{z}]")
        g = z = 0


for p, t, arg in rec:
    if t == "G":
        g += 1
        continue
    if t == "Z":
        z += 1
        continue
    flush()
    if t in ("F", "Y", "X"):
        v = int.from_bytes(arg, "little")
        out.append(f"{t}{v}")
        if t == "F":
            sum_F += v
    elif t == "I":
        out.append(f"I{arg[0]:02x}")
        count_I += 1
    elif t == "g":
        out.append(f"g{arg[1]}={int.from_bytes(arg[2:], 'little')}")
    elif t == "i":
        out.append("\n  i")
    elif t in ("FF", "ESC@"):
        out.append(t)
    else:
        out.append(f"{t}:{arg.hex()}")
flush()
print(" ".join(out))
print(f"sum of F = {sum_F}; I = {count_I}; G = {sum(1 for r in rec if r[1] == 'G')}; Z = {sum(1 for r in rec if r[1] == 'Z')}")
