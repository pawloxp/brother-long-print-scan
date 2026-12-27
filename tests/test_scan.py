"""Scanner replies read from a fake device. No scanner needed."""
import io
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

SCAN = Path(__file__).resolve().parents[1] / "scan"
sys.path.insert(0, str(SCAN))
import scan


class FakeDevice:
    def __init__(self, data, chunk):
        self.data, self.chunk, self.written = data, chunk, b""

    def write(self, data):
        self.written += data

    def read(self, limit_s=1.0):
        out, self.data = self.data[:self.chunk], self.data[self.chunk:]
        return out


def block(d):
    return bytes.fromhex("64070001008400000000") + len(d).to_bytes(2, "little") + d


END_PAGE = bytes.fromhex("82070001008400000000")


class Scan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_scan(self, data, chunk=1000):
        dev = FakeDevice(data, chunk)
        pages, count, events, _ = scan.scan(dev, 300, "CGRAY", "JPEG", 3460, 9000, self.dir / "x.bin", 0.05, 0.05)
        return dev, pages, count, " ".join(events)

    def test_blocks_are_joined_for_any_chunk_size(self):
        parts = [bytes([0x80, 0x82, 0xC3]) * 500, b"\x64" * 70000, b"end"]
        data = b"".join(map(block, (parts[0], parts[1][:65535], parts[1][65535:], parts[2]))) + END_PAGE + b"\x80"
        for chunk in (7, 4096, 1 << 20):
            with self.subTest(chunk=chunk):
                dev, pages, count, events = self.run_scan(data, chunk)
                self.assertEqual(pages, [b"".join(parts)])
                self.assertEqual(count, {0x64: 4})
                self.assertIn("end of scan", events)
                self.assertEqual((self.dir / "x.bin").read_bytes(), data)
                self.assertIn(b"A=0,0,3460,9000\n\x80", dev.written)

    def test_paper_stopped_in_the_feeder(self):
        _, pages, _, events = self.run_scan(block(b"abc") + b"\xc3" + block(b"ignored"))
        self.assertEqual(pages, [b"abc"])
        self.assertIn("0xc3", events)
        self.assertIn("without an end marker", events)

    def test_refused_and_silent(self):
        _, pages, _, events = self.run_scan(b"\xe8")
        self.assertEqual(pages, [])
        self.assertIn("0xe8", events)
        self.assertIn("no data", self.run_scan(b"")[3])

    def test_query(self):
        dev = FakeDevice(b"\x00\x1d\x00300,300,2,292,3460,427,5052,\x00", 100)
        p = scan.query(dev, 300, "CGRAY")
        self.assertEqual((p["feeder"], p["width_px"], p["height_px"]), (2, 3460, 5052))
        with self.assertRaises(RuntimeError):
            scan.query(FakeDevice(b"", 100), 300, "CGRAY")

    def run_main(self, feeder_and_size, *opts):
        dev = FakeDevice(b"", 1 << 20)
        dev.control = []
        answer = b"\x00\x1d\x00300,300," + feeder_and_size + b",\x00"

        def control_in(request, value, index, length):
            dev.control.append(request)
            return bytes([5, 0x10, request, 2, 0])

        def write(data):
            dev.written += data
            dev.data = answer if data.startswith(b"\x1bI") else block(b"image") + END_PAGE + b"\x80"

        dev.control_in, dev.write, dev.close = control_in, write, lambda: dev.control.append("closed")
        module = types.SimpleNamespace(find_brother=lambda: (dev, None))
        with mock.patch.dict(sys.modules, brother_usbscan=module), redirect_stdout(io.StringIO()):
            try:
                scan.main(["--out", str(self.dir), "--name", "t", *opts])
            finally:
                self.assertEqual(dev.control, [1, 2, "closed"])
        return dev

    def test_whole_run(self):
        dev = self.run_main(b"1,292,3460,0,0", "--length-mm", "900")
        self.assertIn(b"A=0,0,3460,10630\n", dev.written)
        self.assertEqual((self.dir / "t_s1.jpg").read_bytes(), b"image")

    def test_query_only_does_not_scan(self):
        self.assertNotIn(b"\x1bX", self.run_main(b"1,292,3460,0,0", "--query-only").written)

    def test_feeder_needs_a_length(self):
        with self.assertRaisesRegex(SystemExit, "--length-mm"):
            self.run_main(b"1,292,3460,0,0")
        self.assertIn(b"A=0,0,3460,5052\n", self.run_main(b"2,292,3460,427,5052").written)

    def test_trim(self):
        noise = np.random.default_rng(1).integers(0, 256, (1600, 300, 3), dtype=np.uint8)
        buf = io.BytesIO()
        Image.fromarray(noise).save(buf, "JPEG", dpi=(300, 300))
        (self.dir / "s.jpg").write_bytes(buf.getvalue()[:len(buf.getvalue()) // 2])
        subprocess.run([sys.executable, str(SCAN / "trim_scan.py"), str(self.dir / "s.jpg"), "--rotate", "90"],
                       check=True, capture_output=True)
        with Image.open(self.dir / "s_trimmed.jpg") as im:
            self.assertEqual(im.size[1], 300)
            self.assertEqual(im.size[0] % 8, 0)
            self.assertAlmostEqual(im.size[0], 800, delta=24)


if __name__ == "__main__":
    unittest.main()
