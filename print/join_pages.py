"""Join the pages of a driver stream (.prn from slices_to_prn.ps1) into one long page.

  python join_pages.py in.prn out.prn --length-mm 1000 --paper-mm 1000 --shift-mm 6.5

Works on records only; raster data is copied unchanged. The first page header stays, with the full length written into
its `s ff <width> <length>` record. Page ends and later headers are dropped and the feeds `F` are recalculated.
See docs/print-stream.md. Needs in.json next to in.prn (slices_to_prn.ps1 writes it).
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from parse_stream import encode, parse

UNIT = 40         # F units per 600 dpi row
PASS = 838        # height of one head pass in 600 dpi rows
MARGINS = 71      # top + bottom margin in 1/300 inch (5100 - 10059/2)


def feed(n):
    out = b""
    while n > 0:
        k = min(n, 32767)
        out += b"F" + k.to_bytes(2, "little")
        n -= k
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--length-mm", type=float, help="page length to declare; default: end of content + margins")
    ap.add_argument("--shift-mm", type=float, default=0.0, help="move all content towards the end of the paper")
    ap.add_argument("--paper-mm", type=float, help="real sheet length; stops if the content would run off the paper")
    a = ap.parse_args(argv)
    shift = round(a.shift_mm / 25.4 * 600)
    if Path(a.input).resolve() == Path(a.output).resolve():
        raise SystemExit("input and output are the same file")

    b = Path(a.input).read_bytes()
    Path(a.output).unlink(missing_ok=True)      # if this run stops, an older strip must not be there to be sent
    info = json.loads(Path(a.input).with_suffix(".json").read_text(encoding="utf-8-sig"))
    slice_px = info["slice_px"]
    start = next(i for i, c in enumerate(b) if c != 0)
    rec, stop, reason = parse(b, start)
    if reason != "end of file":
        raise SystemExit(f"parsing stopped at {stop:#x}: {reason}")
    if b"".join(encode(t, arg) for _, t, arg in rec) != b[start:]:
        raise SystemExit("re-encoded records differ from the input file")

    # job prologue | pages (header up to X, content up to FF) | ESC@
    tags = [t for _, t, _ in rec]
    i0 = tags.index("ESC|", 1)
    prologue = rec[:i0]
    pages, i = [], i0
    while i < len(rec) and tags[i] == "ESC|":
        ix = tags.index("X", i)
        iff = tags.index("FF", ix)
        pages.append((rec[i:ix + 1], rec[ix + 1:iff]))
        i = iff + 1
    rest = rec[i:]
    if [t for _, t, _ in rest] != ["ESC@"]:
        raise SystemExit(f"unexpected end of job: {[t for _, t, _ in rest]}")
    if info.get("pages", len(pages)) != len(pages):
        raise SystemExit(f"{len(pages)} pages in the stream, {info['pages']} in the .json; run slices_to_prn.ps1 again")
    header0 = [(t, arg) for _, t, arg in pages[0][0]]
    for nr, (header, _) in enumerate(pages[1:], 2):
        if [(t, arg) for _, t, arg in header] != header0:
            raise SystemExit(f"header of page {nr} differs from the first one")

    body = bytearray()
    fed = 0                     # F units written so far
    passes = dropped = 0
    feeds = []
    last_row = 0
    for k, (_, content) in enumerate(pages):
        page_fed, pending, j = 0, [], 0
        n = len(content)
        while j < n:
            _, t, arg = content[j]
            if t == "F":
                page_fed += int.from_bytes(arg, "little")
                j += 1
            elif t == "I":
                pending.append(encode(t, arg))
                j += 1
            else:
                # one pass: everything up to the next F, I or end of page
                m = j
                while m < n and content[m][1] not in ("F", "I"):
                    m += 1
                if page_fed % UNIT:
                    raise SystemExit(f"page {k + 1}: feed {page_fed} is not a multiple of {UNIT}")
                top = page_fed // UNIT - PASS
                if top >= slice_px:
                    dropped += 1        # the driver repeats a single row below the slice
                else:
                    target = (k * slice_px + top + PASS + shift) * UNIT
                    if target - fed < 0:
                        raise SystemExit(f"page {k + 1}: pass would move the paper back ({target - fed})")
                    body += b"".join(pending) + feed(target - fed)
                    feeds.append((target - fed) // UNIT)
                    fed = target
                    body += b"".join(encode(tt, aa) for _, tt, aa in content[j:m])
                    passes += 1
                    last_row = k * slice_px + top + PASS
                pending = []
                j = m

    content_end = min(last_row, info.get("rows", last_row))     # the last pass may be partly empty
    content_300 = -(-content_end // 2) + MARGINS
    length = round(a.length_mm / 25.4 * 300) if a.length_mm else content_300
    if length < content_300:
        raise SystemExit(f"declared length {length} < content {content_300} (1/300 inch)")
    # Measured on a printed ruler: without a shift the first row lands 4.8 mm before the paper edge.
    first = -4.8 + a.shift_mm
    last = first + content_end / 600 * 25.4
    print(f"content on paper: {first:+.1f} mm to {last:.1f} mm from the leading edge"
          + (f" (sheet {a.paper_mm:.0f} mm, {a.paper_mm - last:.1f} mm left at the end)" if a.paper_mm else ""))
    if first < 0:
        print("WARNING: content starts before the paper edge, ink would land on the roller; use --shift-mm 6.5")
    if a.paper_mm and last > a.paper_mm - 1.5:
        raise SystemExit("content ends less than 1.5 mm before the end of the paper")
    if length > 32767:
        raise SystemExit(f"length {length} is over 32767 (2.77 m)")
    header = bytearray()
    for t, arg in header0:
        if t == "s":
            if arg[0] != 0xFF:
                raise SystemExit("page has no custom size (s ff ...); make the stream with slices_to_prn.ps1")
            arg = arg[:3] + length.to_bytes(2, "little")
        header += encode(t, arg)

    result = b[:start] + b"".join(encode(t, arg) for _, t, arg in prologue) + bytes(header) + bytes(body) + b"\x0c\x1b@"

    rec2, _, reason2 = parse(result, start)
    count = Counter(t for _, t, _ in rec2)
    f_values = [int.from_bytes(x, "little") for _, t, x in rec2 if t == "F"]
    if reason2 != "end of file" or count["FF"] != 1:
        raise SystemExit(f"result does not parse as one page: {reason2}, FF={count['FF']}")
    if max(f_values, default=0) > 32767:       # the driver splits longer feeds into several records
        raise SystemExit(f"F record over 32767 ({max(f_values)})")
    Path(a.output).write_bytes(result)

    print(f"pages {len(pages)} -> 1; passes {passes}, dropped below the slice {dropped}")
    print(f"feeds between passes [600 dpi rows]: {dict(Counter(feeds))}")
    print(f"end of content: {last_row} rows = {last_row / 600 * 25.4:.1f} mm; "
          f"declared page length: {length} (1/300 inch) = {length / 300 * 25.4:.1f} mm")
    print(f"check: {reason2}; FF={count['FF']}, passes={count['i']}, rows G+Z={count['G'] + count['Z']}, "
          f"sum of F={sum(f_values)}, largest F={max(f_values, default=0)}")
    print(f"written {a.output}: {len(result)} B")


if __name__ == "__main__":
    main()
