"""Send a finished .prn file to the printer as RAW data through the Windows queue.

This prints. Without --yes it only shows what would be sent.
  python send_raw.py file.prn [--printer "queue name"] --yes
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path

from parse_stream import parse

PRINTER = "Brother MFC-J6520DW Printer"


class DOC_INFO_1(C.Structure):
    _fields_ = [("pDocName", W.LPWSTR), ("pOutputFile", W.LPWSTR), ("pDatatype", W.LPWSTR)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--printer", default=PRINTER, help="name of the Windows print queue")
    ap.add_argument("--yes", action="store_true", help="really send it")
    a = ap.parse_args(argv)
    data = Path(a.file).read_bytes()
    start = next((i for i, c in enumerate(data) if c != 0), 0)
    rec, _, reason = parse(data, start)
    pages = sum(t == "FF" for _, t, _ in rec)
    if reason != "end of file" or pages != 1:
        raise SystemExit(f"{a.file} is not a joined strip ({reason}, {pages} pages); run join_pages.py first")
    print(f"{a.file}: {len(data)} B -> {a.printer} (RAW)")
    if not a.yes:
        print("dry run, nothing sent (add --yes)")
        return
    ws = C.WinDLL("winspool.drv", use_last_error=True)
    h = W.HANDLE()
    if not ws.OpenPrinterW(a.printer, C.byref(h), None):
        raise OSError(C.get_last_error(), "OpenPrinter")
    try:
        di = DOC_INFO_1("long strip RAW", None, "RAW")
        if not ws.StartDocPrinterW(h, 1, C.byref(di)):
            raise OSError(C.get_last_error(), "StartDocPrinter")
        ws.StartPagePrinter(h)
        n = W.DWORD(0)
        if not ws.WritePrinter(h, data, len(data), C.byref(n)):
            raise OSError(C.get_last_error(), "WritePrinter")
        ws.EndPagePrinter(h)
        ws.EndDocPrinter(h)
        print(f"sent {n.value} B")
        if n.value != len(data):
            raise SystemExit(f"only {n.value} of {len(data)} B were sent")
    finally:
        ws.ClosePrinter(h)


if __name__ == "__main__":
    main()
