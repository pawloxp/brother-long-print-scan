"""Split a Brother print stream (.prn) into records. Stops at the first byte it does not know.

  python parse_stream.py file.prn [--dump N] [--head N] [--tail N]
"""
import argparse
from collections import Counter
from pathlib import Path

# tag -> number of argument bytes, for records of fixed length
FIXED = {
    0x52: 2,   # R
    0x49: 1,   # I
    0x4D: 1,   # M
    0x44: 1,   # D
    0x4E: 2,   # N
    0x50: 5,   # P
    0x54: 1,   # T
    0x53: 8,   # S  four 16-bit margins
    0x79: 1,   # y
    0x59: 2,   # Y
    0x58: 2,   # X
    0x46: 2,   # F  paper feed
    0x69: 4,   # i  starts a head pass, always 76 54 32 01
    0x67: 6,   # g  16-bit index + 32-bit count
    0x5A: 0,   # Z  empty row
}


def parse(b, start):
    """Return ([(position, tag, argument)], stop position, reason)."""
    i, rec = start, []
    n = len(b)
    while i < n:
        t = b[i]
        if t == 0x1B:
            if b[i + 1] == 0x40:
                rec.append((i, "ESC@", b""))
                i += 2
            elif b[i + 1] == 0x7C:
                size = b[i + 2] | (b[i + 3] << 8)
                rec.append((i, "ESC|", b[i + 4:i + 4 + size]))
                i += 4 + size
            else:
                return rec, i, f"ESC + 0x{b[i + 1]:02x}"
        elif t == 0x0C:
            rec.append((i, "FF", b""))
            i += 1
        elif t == 0x55:                       # U + letter + 16-bit length + data
            size = b[i + 2] | (b[i + 3] << 8)
            rec.append((i, "U" + chr(b[i + 1]), b[i + 4:i + 4 + size]))
            i += 4 + size
        elif t == 0x47:                       # G + 16-bit length + row data
            size = b[i + 1] | (b[i + 2] << 8)
            rec.append((i, "G", b[i + 3:i + 3 + size]))
            i += 3 + size
        elif t == 0x73:                       # s + paper code; ff = custom, followed by 16-bit width and length
            size = 5 if b[i + 1] == 0xFF else 1
            rec.append((i, "s", b[i + 1:i + 1 + size]))
            i += 1 + size
        elif t == 0x34 and b[i + 1] == 0x59:  # '4Y' + zero-terminated user name
            k = b.index(0, i + 2)
            rec.append((i, "4Y", b[i + 2:k]))
            i = k + 1
        elif t in FIXED:
            size = FIXED[t]
            rec.append((i, chr(t), b[i + 1:i + 1 + size]))
            i += 1 + size
        else:
            return rec, i, f"unknown tag 0x{t:02x}"
    return rec, i, "end of file"


def encode(t, arg):
    if t == "ESC@":
        return b"\x1b@"
    if t == "ESC|":
        return b"\x1b|" + len(arg).to_bytes(2, "little") + arg
    if t == "FF":
        return b"\x0c"
    if t == "4Y":
        return b"4Y" + arg + b"\x00"
    if t.startswith("U") and len(t) == 2:
        return t.encode() + len(arg).to_bytes(2, "little") + arg
    if t == "G":
        return b"G" + len(arg).to_bytes(2, "little") + arg
    return t.encode("latin1") + arg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--dump", type=int, default=0, help="hex dump of this many bytes after the leading zeros")
    ap.add_argument("--head", type=int, default=0, help="list this many first records")
    ap.add_argument("--tail", type=int, default=0, help="list this many last records")
    a = ap.parse_args()
    b = Path(a.file).read_bytes()
    start = next(i for i, c in enumerate(b) if c != 0)
    print(f"{Path(a.file).name}: {len(b)} B, {start} leading zeros")
    if a.dump:
        for i in range(start, min(start + a.dump, len(b)), 16):
            w = b[i:i + 16]
            print(f"  {i:06x}  {w.hex(' '):<47}  {''.join(chr(c) if 32 <= c < 127 else '.' for c in w)}")
    rec, stop, reason = parse(b, start)
    print(f"{len(rec)} records; stopped at {stop:#x} ({stop - len(b)} from the end): {reason}")
    if reason != "end of file":
        print("  context:", b[max(start, stop - 24):stop].hex(" "), "|", b[stop:stop + 40].hex(" "))
    print("counts:", dict(Counter(r[1] for r in rec)))

    def show(r):
        p, t, arg = r
        print(f"  {p:06x} {t:<5} {len(arg):4d}  {arg[:24].hex(' ')}")

    for r in rec[:a.head]:
        show(r)
    if a.tail:
        print("  ...")
        for r in rec[-a.tail:]:
            show(r)


if __name__ == "__main__":
    main()
