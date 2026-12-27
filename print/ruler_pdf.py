"""Test ruler as a PDF page (length x 297 mm, landscape), to be printed like any other strip.

  python ruler_pdf.py ruler.pdf --length-mm 838 [--content-to-mm 780]

Ticks every 10 mm show the scale, lines along the strip show sideways jumps. Labels are millimetres from the left end of
the PDF page; on paper they are offset by the cut margin (2.9 mm) and the start of printing.
"""
import argparse
from pathlib import Path

MM = 72 / 25.4
H = 297.0
BLACK = (0, 0, 0)


def write_pdf(path, width_pt, height_pt, content):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.4f %.4f] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>" % (width_pt, height_pt),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for nr, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (nr, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    Path(path).write_bytes(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("output")
    ap.add_argument("--length-mm", type=float, required=True, help="page length")
    ap.add_argument("--content-to-mm", type=float, help="draw up to this position (default: length - 6)")
    a = ap.parse_args(argv)
    length = a.length_mm
    end = a.content_to_mm or length - 6
    ops = []

    def line(x1, y1, x2, y2, width=0.25, color=BLACK):      # mm from the top left corner
        ops.append("%g %g %g RG %.4f w %.4f %.4f m %.4f %.4f l S" % (
            *color, width * MM, x1 * MM, (H - y1) * MM, x2 * MM, (H - y2) * MM))

    # along the strip: two near the edges, five close together in the middle, four in colour
    for y in (20, 277):
        line(5, y, end, y)
    for i in range(5):
        line(5, 140 + 2 * i, end, 140 + 2 * i, 0.18)
    for y, color in ((200, (0, 0.6, 0)), (204, (0.9, 0, 0)), (208, (0, 0, 0.9)), (212, (0.95, 0.6, 0.2))):
        line(5, y, end, y, 0.25, color)
    x = 10
    while x <= end:
        line(x, 26, x, 26 + (22 if x % 50 == 0 else 8))
        if x % 50 == 0:
            ops.append("BT /F1 9 Tf 0 0 0 rg %.4f %.4f Td (%d mm) Tj ET" % ((x + 1.2) * MM, (H - 56) * MM, x))
        if x % 100 == 0 and x + 100 <= end:
            line(x, 70, x + 100, 120)
        x += 10
    write_pdf(a.output, length * MM, H * MM, "\n".join(ops).encode("ascii"))
    print(f"{a.output}: page {length:.0f} x {H:.0f} mm, content up to {end:.0f} mm")


if __name__ == "__main__":
    main()
