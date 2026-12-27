"""Talk to a Brother scanner through usbscan.sys, the scanner driver that comes with Windows. No libusb needed.

CreateFile on \\\\.\\UsbscanN, bulk reads and writes, control requests with IOCTL_SEND_USB_REQUEST.
"""
import ctypes as C
import time
from ctypes import wintypes as W

k32 = C.WinDLL("kernel32", use_last_error=True)
ULONG_PTR = C.c_size_t


class OVERLAPPED(C.Structure):
    _fields_ = [("Internal", ULONG_PTR), ("InternalHigh", ULONG_PTR), ("Offset", W.DWORD),
                ("OffsetHigh", W.DWORD), ("hEvent", W.HANDLE)]


class IO_BLOCK_EX(C.Structure):
    _fields_ = [("uOffset", W.ULONG), ("uLength", W.ULONG), ("pbyData", C.c_void_p), ("uIndex", W.ULONG),
                ("bRequest", C.c_ubyte), ("bmRequestType", C.c_ubyte), ("fTransferDirectionIn", C.c_ubyte)]


class DEVICE_DESCRIPTOR(C.Structure):
    _fields_ = [("usVendorId", W.USHORT), ("usProductId", W.USHORT), ("usBcdDevice", W.USHORT),
                ("usLanguageId", W.USHORT)]


class PIPE_INFO(C.Structure):
    _fields_ = [("MaximumPacketSize", W.USHORT), ("EndpointAddress", C.c_ubyte), ("Interval", C.c_ubyte),
                ("PipeType", W.ULONG)]


class PIPE_CONFIG(C.Structure):
    _fields_ = [("NumberOfPipes", W.ULONG), ("PipeInfo", PIPE_INFO * 8)]


class USBSCAN_TIMEOUT(C.Structure):
    _fields_ = [("TimeoutRead", W.ULONG), ("TimeoutWrite", W.ULONG), ("TimeoutEvent", W.ULONG)]


k32.CreateFileW.restype = W.HANDLE
k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
k32.CreateEventW.restype = W.HANDLE
k32.CreateEventW.argtypes = [C.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR]
k32.ReadFile.restype = W.BOOL
k32.ReadFile.argtypes = [W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.POINTER(OVERLAPPED)]
k32.WriteFile.restype = W.BOOL
k32.WriteFile.argtypes = [W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.POINTER(OVERLAPPED)]
k32.DeviceIoControl.restype = W.BOOL
k32.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p, W.DWORD,
                                C.POINTER(W.DWORD), C.POINTER(OVERLAPPED)]
k32.GetOverlappedResult.restype = W.BOOL
k32.GetOverlappedResult.argtypes = [W.HANDLE, C.POINTER(OVERLAPPED), C.POINTER(W.DWORD), W.BOOL]
k32.WaitForSingleObject.restype = W.DWORD
k32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
k32.CancelIoEx.restype = W.BOOL
k32.CancelIoEx.argtypes = [W.HANDLE, C.POINTER(OVERLAPPED)]
k32.CloseHandle.argtypes = [W.HANDLE]

INVALID = W.HANDLE(-1).value
ERROR_IO_PENDING = 997
WAIT_TIMEOUT = 258


def _ctl(function):
    return (0x8000 << 16) | (function << 2)


IOCTL_CANCEL_IO = _ctl(0x801)
IOCTL_GET_DEVICE_DESCRIPTOR = _ctl(0x806)
IOCTL_RESET_PIPE = _ctl(0x807)
IOCTL_SEND_USB_REQUEST = _ctl(0x809)
IOCTL_GET_PIPE_CONFIGURATION = _ctl(0x80A)
IOCTL_SET_TIMEOUT = _ctl(0x80B)


class TimedOut(OSError):
    pass


class Usbscan:
    def __init__(self, path):
        self.path = path
        h = k32.CreateFileW(path, 0x80000000 | 0x40000000, 1 | 2, None, 3, 0x40000000, None)  # OVERLAPPED
        if h is None or h == INVALID:
            raise OSError(C.get_last_error(), f"cannot open {path}")
        self.h = h

    def close(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def _wait(self, ok, ov, limit_s):
        """Finish an overlapped operation and return the byte count; on timeout cancel it and raise TimedOut(bytes)."""
        n = W.DWORD(0)
        try:
            if not ok:
                err = C.get_last_error()
                if err != ERROR_IO_PENDING:
                    raise OSError(err, C.FormatError(err))
                if k32.WaitForSingleObject(ov.hEvent, int(limit_s * 1000)) == WAIT_TIMEOUT:
                    k32.CancelIoEx(self.h, C.byref(ov))
                    k32.GetOverlappedResult(self.h, C.byref(ov), C.byref(n), True)
                    raise TimedOut(n.value)
            if not k32.GetOverlappedResult(self.h, C.byref(ov), C.byref(n), True):
                err = C.get_last_error()
                raise OSError(err, C.FormatError(err))
            return n.value
        finally:
            k32.CloseHandle(ov.hEvent)

    def _ov(self):
        ov = OVERLAPPED()
        ov.hEvent = k32.CreateEventW(None, True, False, None)
        return ov

    def ioctl(self, code, inp=None, out=None, limit_s=5.0):
        ov = self._ov()
        ip, isize = (C.byref(inp), C.sizeof(inp)) if inp is not None else (None, 0)
        op, osize = (C.byref(out) if not isinstance(out, C.Array) else out, C.sizeof(out)) if out is not None else (None, 0)
        ok = k32.DeviceIoControl(self.h, code, ip, isize, op, osize, None, C.byref(ov))
        return self._wait(ok, ov, limit_s)

    def descriptor(self):
        d = DEVICE_DESCRIPTOR()
        self.ioctl(IOCTL_GET_DEVICE_DESCRIPTOR, None, d)
        return d.usVendorId, d.usProductId

    def pipes(self):
        p = PIPE_CONFIG()
        self.ioctl(IOCTL_GET_PIPE_CONFIGURATION, None, p)
        types = {0: "control", 1: "iso", 2: "bulk", 3: "interrupt"}
        return [(f"0x{i.EndpointAddress:02x}", types.get(i.PipeType, i.PipeType), i.MaximumPacketSize)
                for i in p.PipeInfo[:p.NumberOfPipes]]

    def control_in(self, bRequest, wValue, wIndex, length, bmRequestType=0xC0):
        data = C.create_string_buffer(length)
        blk = IO_BLOCK_EX(wValue, length, C.cast(data, C.c_void_p), wIndex, bRequest, bmRequestType, 1)
        n = self.ioctl(IOCTL_SEND_USB_REQUEST, blk, data)
        return data.raw[:n]

    def write(self, data, limit_s=5.0):
        ov = self._ov()
        buf = C.create_string_buffer(bytes(data), len(data))
        ok = k32.WriteFile(self.h, buf, len(data), None, C.byref(ov))
        return self._wait(ok, ov, limit_s)

    def read(self, size=65536, limit_s=3.0):
        """Return the bytes read, or b"" if nothing came in time.

        While it has no data the scanner answers with empty packets, so the read has to be repeated.
        """
        end = time.monotonic() + limit_s
        buf = C.create_string_buffer(size)
        while True:
            ov = self._ov()
            ok = k32.ReadFile(self.h, buf, size, None, C.byref(ov))
            try:
                n = self._wait(ok, ov, max(0.05, end - time.monotonic()))
            except TimedOut as e:
                n = e.args[0]
            if n or time.monotonic() >= end:
                return buf.raw[:n]
            time.sleep(0.03)


def find_brother(vid=0x04F9):
    for i in range(10):
        path = rf"\\.\Usbscan{i}"
        try:
            u = Usbscan(path)
        except OSError:
            continue
        try:
            v, p = u.descriptor()
        except OSError:
            u.close()
            continue
        if v == vid:
            return u, (v, p)
        u.close()
    raise RuntimeError("no Brother scanner found among \\\\.\\Usbscan0..9")
