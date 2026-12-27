"""Scan from a Brother MFC-J6520DW over USB (usbscan.sys), without the TWAIN/WIA driver.

  python scan.py --query-only --out scans                 ask what is loaded, nothing moves
  python scan.py --length-mm 800 --dpi 300 --out scans    strip from the document feeder

The machine picks the source itself: the feeder when there is paper in it, otherwise the glass.
The raw stream is always kept as .bin next to the image.
"""
import argparse
import time
from pathlib import Path

# only 0x64 (JPEG) has been seen on the MFC-J6520DW; the other types are untested
BLOCK_TYPES = {0x40: "grey", 0x42: "RLE", 0x44: "R", 0x48: "G", 0x4C: "B", 0x64: "JPEG"}


def query(u, dpi, mode):
    u.write(f"\x1bI\nR={dpi},{dpi}\nM={mode}\n".encode() + b"\x80")
    ans = u.read(limit_s=6.0)
    if len(ans) < 4 or ans[0] != 0x00:
        raise RuntimeError(f"unexpected answer to ESC I: {ans.hex(' ')}")
    fields = ans[3:].split(b"\x00")[0].decode("ascii").strip(",").split(",")
    dx, dy, feeder, width_mm, width_px, height_mm, height_px = (int(p) for p in fields[:7])
    return {"dpi": (dx, dy), "feeder": feeder, "width_mm": width_mm, "width_px": width_px,
            "height_mm": height_mm, "height_px": height_px}


def scan(u, dpi, mode, compression, width_px, height_px, bin_file, idle_s, start_s):
    cmd = (f"\x1bX\nR={dpi},{dpi}\nM={mode}\nC={compression}\nJ=MID\nB=50\nN=50\n"
           f"A=0,0,{width_px},{height_px}\n").encode() + b"\x80"
    u.write(cmd)
    pages, current, buf = [], bytearray(), bytearray()
    count, events = {}, []
    t0 = last = time.monotonic()
    done = False
    with open(bin_file, "wb") as raw:
        while not done:
            chunk = u.read(limit_s=1.0)
            now = time.monotonic()
            if chunk:
                raw.write(chunk)
                buf += chunk
                last = now
            else:
                limit = idle_s if (pages or current or count) else start_s
                if now - last > limit:
                    events.append(f"no data for {limit:.0f} s, giving up")
                    break
                continue
            while buf:
                t = buf[0]
                if t in BLOCK_TYPES:
                    if len(buf) < 12:
                        break
                    n = buf[10] | (buf[11] << 8)
                    if len(buf) < 12 + n:
                        break
                    current += buf[12:12 + n]
                    count[t] = count.get(t, 0) + 1
                    del buf[:12 + n]
                elif t in (0x81, 0x82, 0x83):
                    if len(buf) < 10:
                        break
                    events.append(f"{now - t0:6.1f} s  end of page 0x{t:02x}: {bytes(buf[:10]).hex(' ')}")
                    pages.append(bytes(current))
                    current = bytearray()
                    del buf[:10]
                elif t == 0x80:
                    events.append(f"{now - t0:6.1f} s  end of scan (0x80)")
                    del buf[:1]
                    done = True
                    break
                else:
                    events.append(f"{now - t0:6.1f} s  status/error byte 0x{t:02x}; next: {bytes(buf[:16]).hex(' ')}")
                    del buf[:1]
                    if t >= 0xC0:
                        done = True
                        break
    if current:
        pages.append(bytes(current))
        events.append(f"page without an end marker: {len(current)} B")
    return pages, count, events, time.monotonic() - t0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--mode", default="CGRAY")
    ap.add_argument("--compression", default="JPEG")
    ap.add_argument("--length-mm", type=float, help="scan length; needed for the feeder, for the glass the default is the full area")
    ap.add_argument("--width-px", type=int, help="width in pixels; default: full width")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--name", default=None)
    ap.add_argument("--idle-s", type=float, default=20.0, help="how long to wait without data during a scan")
    ap.add_argument("--start-s", type=float, default=45.0, help="how long to wait for the first data")
    ap.add_argument("--query-only", action="store_true", help="only ask for the scan area, do not scan")
    a = ap.parse_args(argv)

    from brother_usbscan import find_brother

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    name = a.name or time.strftime("scan_%Y%m%d_%H%M%S")

    u, _ = find_brother()
    try:
        opened = u.control_in(1, 2, 0, 5)
        if opened != bytes.fromhex("0510010200"):
            raise RuntimeError(f"session not opened: {opened.hex(' ')}")
        u.read(limit_s=0.5)
        p = query(u, a.dpi, a.mode)
        print(f"scanner: {p['dpi'][0]}x{p['dpi'][1]} dpi, area {p['width_mm']} x {p['height_mm']} mm "
              f"= {p['width_px']} x {p['height_px']} px, paper in feeder: {'yes' if p['feeder'] == 1 else 'no'}")
        if a.query_only:
            return
        width = a.width_px or p["width_px"]
        height = round(a.length_mm / 25.4 * p["dpi"][1]) if a.length_mm else p["height_px"]
        if not height:
            raise SystemExit("with paper in the feeder the scanner reports no height; give --length-mm")
        if height > 32767:
            raise SystemExit(f"height {height} px is over 32767; use a lower dpi or a shorter length")
        print(f"requesting 0,0,{width},{height} px ({height / p['dpi'][1] * 25.4:.0f} mm)")
        if p["feeder"] == 1:
            print("WARNING: the longest sheet that went through was 825 mm. A 1044 mm sheet stopped after 899 mm and jammed "
                  "(code 0xC3).")
        pages, count, events, seconds = scan(u, a.dpi, a.mode, a.compression, width, height,
                                             out / f"{name}.bin", a.idle_s, a.start_s)
        print(f"{seconds:.1f} s; data blocks: " + (", ".join(f"{BLOCK_TYPES[t]} x{n}" for t, n in count.items()) or "none"))
        for e in events:
            print("  ", e)
        ext = "jpg" if a.compression == "JPEG" else "raw"
        for i, s in enumerate(pages, 1):
            if not s:
                continue
            file = out / f"{name}_s{i}.{ext}"
            file.write_bytes(s)
            print(f"page {i}: {len(s)} B -> {file}")
    finally:
        try:
            u.control_in(2, 2, 0, 5)
        except OSError as e:
            print("closing the session failed:", e)
        u.close()


if __name__ == "__main__":
    main()
