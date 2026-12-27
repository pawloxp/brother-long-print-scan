"""Find sideways jumps in the scan of a printed ruler (ruler_pdf.py) by following the lines that run along the strip.

  python measure_lines.py scan_trimmed.jpg [--start right|left] [--dpi 300] [--threshold 2.5] [--plot out.png]

The strip must lie horizontally in the image; --start is the side where printing began. Works on isolated lines only, not
on ordinary drawings. Positive = the line jumps down in the image. --plot needs matplotlib.
"""
import argparse

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
ap = argparse.ArgumentParser()
ap.add_argument("scan")
ap.add_argument("--start", choices=("right", "left"), default="right")
ap.add_argument("--dpi", type=float, default=300)
ap.add_argument("--threshold", type=float, default=2.5, help="smallest jump to report [scan px]")
ap.add_argument("--window", type=int, default=22, help="half of the search window across the line [px]")
ap.add_argument("--min-gap", type=int, default=40, help="skip lines closer to each other than this [px]")
ap.add_argument("--plot")
a = ap.parse_args()

im = np.asarray(Image.open(a.scan).convert("RGB"), dtype=np.float32)
dark = 255 - im.min(axis=2)                # darkest channel, so that coloured lines count too
H, W = dark.shape
if a.start == "right":                     # x grows in the printing direction
    dark = dark[:, ::-1]
mm = 25.4 / a.dpi
STEP = 4

# lines crossing the middle of the strip
x0 = W // 2
profile = dark[:, x0 - 30:x0 + 30].mean(axis=1)
found = [y for y in range(5, H - 5) if profile[y] > 40 and profile[y] == profile[y - 4:y + 5].max()]
lines = [y for y in found if all(abs(y - z) >= a.min_gap for z in found if z != y)]
print(f"scan {W} x {H} px, {W * mm:.0f} mm; lines at x={x0}: {found}; following: {lines}")


def centre(x, y, window):
    lo, hi = max(0, int(round(y)) - window), min(H, int(round(y)) + window + 1)
    p = dark[lo:hi, x:x + STEP].mean(axis=1)
    p = np.where(p > max(25, p.max() * 0.4), p, 0)
    if p.sum() <= 0:
        return None
    return lo + float((p * np.arange(len(p))).sum() / p.sum())


def follow(y_start):
    xs = np.arange(0, W - STEP, STEP)
    ys = np.full(len(xs), np.nan)
    i0 = int(np.argmin(abs(xs - x0)))
    for step in (1, -1):
        y, lost = float(y_start), 0
        i = i0
        while 0 <= i < len(xs):
            s = centre(int(xs[i]), y, a.window)
            if s is None:
                lost += 1
                if lost > 60:
                    break
            else:
                ys[i], y, lost = s, s, 0
            i += step
    return xs, ys


def jumps(xs, ys, half=75, gap=4):
    """Difference between straight lines fitted on both sides of each sample."""
    n = len(xs)
    J = np.full(n, np.nan)
    for i in range(half + gap, n - half - gap):
        L = slice(i - gap - half, i - gap)
        R = slice(i + gap, i + gap + half)
        if np.isnan(ys[L]).sum() > half // 3 or np.isnan(ys[R]).sum() > half // 3:
            continue
        mL, mR = ~np.isnan(ys[L]), ~np.isnan(ys[R])
        pL = np.polyfit(xs[L][mL], ys[L][mL], 1)
        pR = np.polyfit(xs[R][mR], ys[R][mR], 1)
        J[i] = np.polyval(pR, xs[i]) - np.polyval(pL, xs[i])
    return J


results = []
for y in lines:
    xs, ys = follow(y)
    J = jumps(xs, ys)
    ok = ~np.isnan(ys)
    if ok.sum() < 200:
        continue
    slope = np.polyfit(xs[ok], ys[ok], 1)[0] * 1000
    print(f"\nline y={y}: followed {xs[ok].min() * mm:.0f}-{xs[ok].max() * mm:.0f} mm, slope {slope:+.1f} mm/m")
    Ja = np.where(np.isnan(J), 0, J)
    i = 0
    while i < len(Ja):
        if abs(Ja[i]) >= a.threshold:
            j = i
            while j < len(Ja) and abs(Ja[j]) >= a.threshold * 0.6 and np.sign(Ja[j]) == np.sign(Ja[i]):
                j += 1
            k = i + int(np.argmax(abs(Ja[i:j])))
            print(f"  jump at {xs[k] * mm:6.1f} mm: {Ja[k]:+.2f} px = {Ja[k] * mm:+.3f} mm")
            i = j
        else:
            i += 1
    results.append((y, xs, ys, J))

if a.plot and results:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(14, 7), sharex=True)
    for y, xs, ys, J in results:
        ok = ~np.isnan(ys)
        p = np.polyfit(xs[ok], ys[ok], 1)
        axes[0].plot(xs * mm, (ys - np.polyval(p, xs)) * mm, lw=0.8, label=f"line y={y}")
        axes[1].plot(xs * mm, J * mm, lw=0.8)
    axes[0].set_ylabel("distance from a straight line [mm]")
    axes[1].set_ylabel("jump [mm]")
    axes[1].set_xlabel("distance from the start of the scan [mm]")
    for ax in axes:
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=7, ncol=4)
    fig.tight_layout()
    fig.savefig(a.plot, dpi=110)
    print("plot:", a.plot)
