"""PDF page (landscape strip, long side horizontal) -> 600 dpi BMP slices for slices_to_prn.ps1.

  python pdf_to_slices.py drawing.pdf outdir [--page 1] [--paper-mm 1000] [--end-first] [--color-gamma 1.6]

Scale is 1:1. The strip is turned so that its length runs along the paper feed, and the 2.9 mm unprintable margin is cut
off on each side. Writes outdir/w01.bmp ... and outdir/slices.json.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
DPI = 600
WIDTH_PX = 6872       # printable width reported by the driver for 297 mm paper
SLICE_PX = 10056      # 12 head passes of 838 rows
MARGIN_MM = 2.9


def render_part(page, x, y, w, h):
    """Render the w x h pixel window at (x, y) of the page at DPI."""
    full_w, full_h = (round(v * DPI / 72) for v in page.get_size())
    bmp = pdfium.PdfBitmap.new_native(w, h, pdfium_c.FPDFBitmap_BGR)
    bmp.fill_rect((255, 255, 255, 255), 0, 0, w, h)
    pdfium_c.FPDF_RenderPageBitmap(bmp, page, -x, -y, full_w, full_h, 0, pdfium_c.FPDF_ANNOT)
    im = bmp.to_pil().convert("RGB")
    bmp.close()
    return im


def color_gamma(im, g, rows=1024):
    """Gamma curve weighted by saturation; black, greys and white stay as they are."""
    a = np.asarray(im).copy()
    for y in range(0, a.shape[0], rows):
        f = a[y:y + rows].astype(np.float32) / 255
        weight = np.clip((f.max(2) - f.min(2)) / 0.15, 0, 1)[..., None]
        a[y:y + rows] = ((f * (1 - weight) + (f ** g) * weight) * 255).round().astype(np.uint8)
    return Image.fromarray(a)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("outdir")
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--end-first", action="store_true", help="the right end of the strip enters the printer first")
    ap.add_argument("--paper-mm", type=float, help="page length that will be declared to the printer; content is cut to fit")
    ap.add_argument("--color-gamma", type=float, default=1.0,
                    help="gamma for coloured pixels only (1.6 makes light colours stronger); greys are not changed")
    ap.add_argument("--shift-mm", type=float, default=6.5, help="the same value as for join_pages.py")
    a = ap.parse_args(argv)
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "slices.json").unlink(missing_ok=True)
    doc = pdfium.PdfDocument(a.pdf)
    page = doc[a.page - 1]
    w_mm, h_mm = (v / 72 * 25.4 for v in page.get_size())
    if w_mm < h_mm:
        raise SystemExit("the page is upright; the long side of the strip must be horizontal")
    if h_mm > 298:
        raise SystemExit(f"the page is {h_mm:.0f} mm high, the printer takes 297 mm")
    px = DPI / 25.4
    m = round(MARGIN_MM * px)
    rows = round(w_mm * px) - 2 * m
    if a.paper_mm:
        # printable length = page length - 71/300 inch (both margins)
        limit = (round(a.paper_mm / 25.4 * 300) - 71) * 2
        limit -= round((a.shift_mm - 6.5) * px)
        if rows > limit:
            print(f"content cut from {rows} to {limit} rows ({(rows - limit) / px:.1f} mm off the end of the strip)")
            rows = limit
    y0 = (round(h_mm * px) - WIDTH_PX) // 2
    if y0 < 0:
        raise SystemExit(f"the page is {h_mm:.0f} mm high, too narrow for {WIDTH_PX} px")
    images, r = [], 0
    while r < rows:
        h = min(SLICE_PX, rows - r)
        im = render_part(page, m + r, y0, h, WIDTH_PX)
        if a.color_gamma != 1.0:
            im = color_gamma(im, a.color_gamma)
        im = im.transpose(Image.ROTATE_270)           # clockwise: the left end of the strip enters first
        images.append(im)
        print(f"slice {len(images)}: rows {r}-{r + h} ({im.size[0]} x {im.size[1]} px)")
        r += h
    page.close()
    doc.close()
    if a.end_first:
        # rotate the whole strip and cut it again, so that the short slice is still the last one
        whole = Image.new("RGB", (WIDTH_PX, rows), "white")
        y = 0
        for im in reversed(images):
            whole.paste(im.transpose(Image.ROTATE_180), (0, y))
            y += im.size[1]
        images = [whole.crop((0, t, WIDTH_PX, min(t + SLICE_PX, rows))) for t in range(0, rows, SLICE_PX)]
    names = []
    for i, im in enumerate(images, 1):
        p = outdir / f"w{i:02d}.bmp"
        im.save(p)
        names.append(str(p.resolve()))
    info = {"pdf": str(a.pdf), "page": a.page, "page_mm": [round(w_mm, 1), round(h_mm, 1)], "dpi": DPI,
            "rows": rows, "slices": names, "end_first": a.end_first}
    (outdir / "slices.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"page {w_mm:.0f} x {h_mm:.0f} mm -> {len(names)} slices, {rows} rows ({rows / px:.0f} mm printed)")


if __name__ == "__main__":
    main()
