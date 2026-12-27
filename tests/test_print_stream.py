"""Parsing and joining on made-up streams that follow the layout in docs/print-stream.md. No printer needed."""
import contextlib
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "print"))
import join_pages
import send_raw
from parse_stream import encode, parse

SLICE, PASS, ROWS = 10056, 838, 419


def u16(*v):
    return b"".join(x.to_bytes(2, "little") for x in v)


def feed(rows):
    n, out = rows * 40, b""
    while n:
        k = min(n, 32767)
        out += b"F" + u16(k)
        n -= k
    return out


def one_pass(rnd, rows=ROWS):
    """One black pass; row data is random, so it also contains 0c, 1b and record letters."""
    out = b"i\x76\x54\x32\x01" + b"".join(b"g\x00" + bytes([k]) + (rows * 1376).to_bytes(4, "little") for k in range(5))
    for _ in range(rows):
        if rnd.random() < 0.3:
            out += b"Z"
        else:
            d = rnd.randbytes(rnd.randint(1, 60))
            out += b"G" + u16(len(d)) + d
    return out


def page(rnd, tops, size=b"\xff" + u16(3506, 5100), leak=True):
    out = b"\x1b|\x01\x00\r" + b"4Ysomeone\x00" + b"Uc" + u16(6) + b"strip\x00" + b"R\x02\x01I\x40M\x08D\x00N\x04\x00N\x05\x00"
    out += b"P\x90\x01\x00\xa3\x01T\x03s" + size + b"S" + u16(68, 72, 68, 72) + b"y\x00"
    out += b"Up\x02\x00\x01\x38Uq\x02\x00\x00\x38Ur\x02\x00\x00\x37Y\x00\x00X\x00\x00I\x40"
    at = 0
    for top in tops:
        out += feed(top + PASS - at) + one_pass(rnd)
        at = top + PASS
    if leak:                       # the extra row the driver writes below the slice
        out += feed(SLICE + PASS - at) + one_pass(rnd)
    return out + b"\x0c"


def job(*pages):
    return bytes(4608) + b"\x1b|\x01\x00\r\x1b@" + b"".join(pages) + b"\x1b@"


def full_page(rnd, **kw):
    return page(rnd, range(0, SLICE, PASS), **kw)


def passes(rec):
    """[(top row, raster bytes)] of a parsed page."""
    out, fed = [], 0
    for _, t, arg in rec:
        if t == "F":
            fed += int.from_bytes(arg, "little")
        elif t == "i":
            out.append((fed // 40 - PASS, bytearray()))
        elif t in ("g", "G", "Z"):
            out[-1][1].extend(encode(t, arg))
    return out


class Streams(unittest.TestCase):
    def setUp(self):
        self.rnd = random.Random(1)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def join(self, data, rows, *opts):
        (self.dir / "in.prn").write_bytes(data)
        (self.dir / "in.json").write_text(json.dumps({"slice_px": SLICE, "rows": rows}))
        out = self.dir / "out.prn"
        out.unlink(missing_ok=True)
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            join_pages.main([str(self.dir / "in.prn"), str(out), *opts])
        return out.read_bytes(), text.getvalue()

    def test_parse_and_encode_give_the_same_bytes(self):
        b = job(full_page(self.rnd), page(self.rnd, [0, 838]))
        rec, stop, reason = parse(b, 4608)
        self.assertEqual((stop, reason), (len(b), "end of file"))
        self.assertEqual(b"".join(encode(t, a) for _, t, a in rec), b[4608:])

    def test_parse_stops_at_unknown_byte(self):
        rec, stop, reason = parse(b"I\x40M\x08\x99\x00", 0)
        self.assertEqual((len(rec), stop, reason), (2, 4, "unknown tag 0x99"))

    def test_three_pages_become_one(self):
        src = [full_page(self.rnd), full_page(self.rnd), page(self.rnd, [0, 838, 1676], leak=False)]
        rows = 2 * SLICE + 3 * PASS
        joined, _ = self.join(job(*src), rows, "--shift-mm", "6.5")
        rec, _, reason = parse(joined, 4608)
        tags = [t for _, t, _ in rec]
        self.assertEqual(reason, "end of file")
        self.assertEqual(joined[:4608], bytes(4608))
        self.assertEqual((tags.count("FF"), tags.count("s"), tags.count("ESC@")), (1, 1, 2))
        self.assertLessEqual(max(int.from_bytes(a, "little") for _, t, a in rec if t == "F"), 32767)

        shift = round(6.5 / 25.4 * 600)
        got = passes(rec)
        self.assertEqual([top for top, _ in got], [shift + PASS * i for i in range(27)])
        want = []
        for k, p in enumerate(src):
            want += [raster for top, raster in passes(parse(p, 0)[0]) if top < SLICE]
        self.assertEqual([r for _, r in got], want)

        size = next(a for _, t, a in rec if t == "s")
        self.assertEqual(size, b"\xff" + u16(3506, rows // 2 + 71))
        self.assertEqual(next(a for _, t, a in rec if t == "T"), b"\x03")

    def test_refused_strip_leaves_no_old_file(self):
        out = self.dir / "out.prn"
        out.write_bytes(b"older strip")
        (self.dir / "in.prn").write_bytes(job(full_page(self.rnd), page(self.rnd, [0], leak=False)))
        (self.dir / "in.json").write_text(json.dumps({"slice_px": SLICE, "rows": SLICE + PASS}))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            join_pages.main([str(self.dir / "in.prn"), str(out), "--paper-mm", "300"])
        self.assertFalse(out.exists())

    def test_send_refuses_what_is_not_a_joined_strip(self):
        import send_raw
        two = self.dir / "two.prn"
        two.write_bytes(job(full_page(self.rnd), page(self.rnd, [0], leak=False)))
        one = self.dir / "one.prn"
        one.write_bytes(self.join(two.read_bytes(), SLICE + PASS)[0])
        cut = self.dir / "cut.prn"
        cut.write_bytes(one.read_bytes()[:-400])
        with contextlib.redirect_stdout(io.StringIO()) as text:
            send_raw.main([str(one)])                     # dry run
            for bad in (two, cut):
                with self.assertRaisesRegex(SystemExit, "not a joined strip"):
                    send_raw.main([str(bad)])
        self.assertIn("nothing sent", text.getvalue())

    def test_gap_between_passes_is_kept(self):
        joined, _ = self.join(job(page(self.rnd, [0, 5028]), page(self.rnd, [1676], leak=False)), SLICE + 2514)
        self.assertEqual([top for top, _ in passes(parse(joined, 4608)[0])], [0, 5028, SLICE + 1676])

    def test_declared_length(self):
        src = job(full_page(self.rnd), page(self.rnd, [0], leak=False))
        joined, _ = self.join(src, SLICE + PASS, "--length-mm", "500")
        size = next(a for _, t, a in parse(joined, 4608)[0] if t == "s")
        self.assertEqual(int.from_bytes(size[3:], "little"), round(500 / 25.4 * 300))
        with self.assertRaisesRegex(SystemExit, "declared length"):
            self.join(src, SLICE + PASS, "--length-mm", "450")

    def test_paper_edges(self):
        src, rows = job(full_page(self.rnd), page(self.rnd, [0], leak=False)), SLICE + PASS     # 461.2 mm
        with self.assertRaisesRegex(SystemExit, "1.5 mm"):
            self.join(src, rows, "--shift-mm", "6.5", "--paper-mm", "464")
        self.join(src, rows, "--shift-mm", "6.5", "--paper-mm", "465")
        self.assertIn("WARNING", self.join(src, rows)[1])

    def test_bad_input_is_refused(self):
        a4 = b"\x2a"
        cases = {
            "differs": job(full_page(self.rnd), full_page(self.rnd, size=b"\xff" + u16(3506, 5000))),
            "custom size": job(full_page(self.rnd, size=a4)),
            "unknown tag": job(full_page(self.rnd)) + b"\x99",
            "unexpected end": job(full_page(self.rnd)) + b"\x1b@",
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                self.join(data, SLICE)
            self.assertFalse((self.dir / "out.prn").exists())

    def test_send_raw_needs_yes(self):
        import send_raw
        f = self.dir / "x.prn"
        f.write_bytes(self.join(job(full_page(self.rnd), page(self.rnd, [0], leak=False)), SLICE + PASS)[0])
        with mock.patch.object(send_raw.C, "WinDLL", side_effect=AssertionError("printer touched"), create=True), \
                contextlib.redirect_stdout(io.StringIO()) as text:
            send_raw.main([str(f), "--printer", "Some queue"])
        self.assertIn("nothing sent", text.getvalue())
        self.assertIn("Some queue", text.getvalue())


if __name__ == "__main__":
    unittest.main()
