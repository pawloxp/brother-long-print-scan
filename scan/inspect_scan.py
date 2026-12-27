"""Show the size of a scan, where the paper ends and how bright each part is; write previews.

  python inspect_scan.py scan_s1.jpg
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

path = Path(sys.argv[1])
im = Image.open(path)
width, height = im.size
dpi = im.info.get("dpi", (300, 300))
print(f"JPEG header: {width} x {height} px, {dpi[0]} dpi -> "
      f"{width / dpi[0] * 25.4:.0f} x {height / dpi[1] * 25.4:.0f} mm, mode {im.mode}")
im.load()
a = np.asarray(im.convert("L"))
mean = a.mean(axis=1)
std = a.std(axis=1)
step = max(1, height // 30)
print("row [mm]     mean   std dev")
for y in range(0, height, step):
    print(f"  {y / dpi[1] * 25.4:7.0f}   {mean[y:y + step].mean():6.1f}   {std[y:y + step].mean():6.1f}")
busy = np.nonzero(std > 2.0)[0]      # rows after the end of the paper decode as one flat grey
if len(busy):
    print(f"last row that is not flat: {busy[-1]} px = {busy[-1] / dpi[1] * 25.4:.0f} mm")
small = im.resize((1400, max(1, round(height * 1400 / max(width, 1)))), Image.LANCZOS)
for i, y in enumerate(range(0, small.size[1], 1800), 1):
    part = small.crop((0, y, 1400, min(y + 1800, small.size[1])))
    out = path.with_name(f"{path.stem}_preview{i}.jpg")
    part.save(out, quality=80)
    print("preview:", out, part.size)
