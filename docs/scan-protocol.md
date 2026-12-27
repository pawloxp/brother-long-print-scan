# Scanning over USB

The scanner is USB interface `VID_04F9&PID_02F2&MI_01`, run by `usbscan.sys` from Windows. A program can open `\\.\Usbscan0` and use bulk
reads and writes, plus control requests with `IOCTL_SEND_USB_REQUEST`. The commands follow the network protocol of the MFC-J430W described in
[v0lp3/mfc-j430w](https://github.com/v0lp3/mfc-j430w); the replies below are from an MFC-J6520DW.

Session: vendor control request IN, 5 bytes, wValue 2, wIndex 0. bRequest 1 opens it (`05 10 01 02 00`), bRequest 2 closes it
(`05 10 02 02 00`).

Commands are ASCII lines ending with `\n`, then one byte `80`:

- `ESC I`, `R=300,300`, `M=CGRAY` returns `00 1D 00` and `300,300,2,292,3460,427,5052,`: resolution, feeder (1 = paper loaded, 2 = empty),
  width in mm and px, height in mm and px. With paper in the feeder the height is 0.
- `ESC X`, `R=300,300`, `M=CGRAY`, `C=JPEG`, `J=MID`, `B=50`, `N=50`, `A=0,0,<width px>,<height px>` starts a scan. The height in `A=` is not
  limited to the format offered by the driver.

Replies:

| First byte | Meaning |
|---|---|
| `64` | JPEG data: 12-byte header, data length in bytes 10-11, then the data |
| `82` | end of page, 10 bytes |
| `80` | end of scan |
| `C3` | seen when a 1044 mm sheet stopped in the feeder after 899 mm |
| `E8` | seen when 600 dpi x 700 mm was requested |

While there is no data yet, reads return empty packets, so the read has to be repeated. The JPEG header holds the requested height; when the
paper is shorter, the data simply end earlier.
