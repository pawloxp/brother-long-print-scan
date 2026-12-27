"""Ruler PDF -> 600 dpi slices: size, scale and orientation."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "print"))
import pdf_to_slices
import ruler_pdf

PX = 600 / 25.4


class Slices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir = Path(cls.tmp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            ruler_pdf.main([str(cls.dir / "r.pdf"), "--length-mm", "440"])

    def cut(self, name, *opts):
        with contextlib.redirect_stdout(io.StringIO()):
            pdf_to_slices.main([str(self.dir / "r.pdf"), str(self.dir / name), *opts])
        info = json.loads((self.dir / name / "slices.json").read_text(encoding="utf-8"))
        images = []
        for p in info["slices"]:
            with Image.open(p) as im:
                images.append(np.asarray(im.convert("L")))
        return info, images

    def test_size_scale_and_order(self):
        info, images = self.cut("a")
        rows = round(440 * PX) - 2 * 69
        self.assertEqual(info["rows"], rows)
        self.assertEqual([im.shape for im in images], [(10056, 6872), (rows - 10056, 6872)])
        strip = np.concatenate(images)
        # the ticks lie 26-34 mm from the top of the page, which is the right edge of the slice
        right = 6872 - round((30 - (297 - 6872 / PX) / 2) * PX)
        dark = strip[:, right - 40:right + 40].mean(axis=1) < 128
        starts = np.nonzero(dark[1:] & ~dark[:-1])[0] + 1
        ends = np.nonzero(~dark[1:] & dark[:-1])[0] + 1
        want = np.arange(10, 435, 10) * PX - 69
        self.assertEqual(len(starts), len(want))
        self.assertLess(np.abs((starts + ends) / 2 - want).max(), 1.0)

        info2, turned = self.cut("b", "--end-first")
        self.assertEqual([im.shape for im in turned], [im.shape for im in images])
        self.assertTrue(np.array_equal(np.concatenate(turned), strip[::-1, ::-1]))

    def test_cut_to_paper(self):
        info, images = self.cut("c", "--paper-mm", "400")
        self.assertEqual(info["rows"], (round(400 / 25.4 * 300) - 71) * 2)
        self.assertEqual(len(images), 1)

    def test_gamma_leaves_greys_alone(self):
        im = Image.fromarray(np.array([[[0, 0, 0], [128, 128, 128], [255, 255, 255], [200, 255, 200]]], dtype=np.uint8))
        out = np.asarray(pdf_to_slices.color_gamma(im, 1.6))[0]
        self.assertEqual(out[:3].tolist(), [[0, 0, 0], [128, 128, 128], [255, 255, 255]])
        self.assertLess(out[3][0], 200)


if __name__ == "__main__":
    unittest.main()
