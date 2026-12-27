"""Cut a scanned strip to the real paper length and turn it for reading.

The JPEG header holds the requested length, but the data end where the paper ended; the rest decodes as flat grey 128.

  python trim_scan.py scan_s1.jpg [--rotate 90|180|270]     (degrees clockwise)
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("--rotate", type=int, default=0, choices=(0, 90, 180, 270))
ap.add_argument("--quality", type=int, default=95)
a = ap.parse_args()

path = Path(a.file)
im = Image.open(path)
dpi = im.info.get("dpi", (300, 300))
im.load()
grey = np.asarray(im.convert("L"))
fill = (grey.min(axis=1) == 128) & (grey.max(axis=1) == 128)
content = np.nonzero(~fill)[0]
end = int(content[-1]) + 1 if len(content) else im.size[1]
end = max(1, end - (end % 8))            # drop the incomplete last row of JPEG blocks
result = im.crop((0, 0, im.size[0], end))
if a.rotate:
    result = result.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[a.rotate])
target = path.with_name(path.stem + "_trimmed.jpg")
result.save(target, quality=a.quality, dpi=dpi, subsampling=0)
print(f"header: {im.size[0]} x {im.size[1]} px; paper: {end} px = {end / dpi[1] * 25.4:.0f} mm")
print(f"written: {target}  {result.size[0]} x {result.size[1]} px, {dpi[0]} dpi, {target.stat().st_size / 1e6:.1f} MB")
small = result.copy()
small.thumbnail((2000, 2000))
preview = path.with_name(path.stem + "_trimmed_preview.jpg")
small.save(preview, quality=80)
print(f"preview: {preview}  {small.size}")
