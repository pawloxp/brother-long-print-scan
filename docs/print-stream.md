# Print stream of the MFC-J6520DW driver

What can be seen in files written by the Windows driver with PrintToFile: 21 jobs, black and colour, A3 and custom size.
`parse_stream.py` reads all of them to the end and `encode` gives the same bytes back. Numbers are little-endian. "Unknown" means just that.

```
4608 zero bytes
1B 7C 01 00 0D              ESC |
1B 40                       ESC @
--- page ---
1B 7C 01 00 0D
34 59 <user name> 00        the Windows user name: do not share .prn files
55 63 <n16> <document name> 00 <1 byte>
52 02 01                    R   unknown
49 40 | 49 41               I   40 in black jobs, 41 in colour jobs
4D 08   44 00   4E 04 00   4E 05 00   50 90 01 00 A3 01        unknown
54 03                       T   the same in every file
73 1E | 73 FF <w16> <l16>   s   paper: 1E = A3, FF = custom width and length in 1/300 inch
53 <4 x 16 bit>             S   margins in 1/600 inch
79 00   55 70 ..   55 71 ..   55 72 ..   59 00 00   58 00 00   unknown
--- head passes ---
0C                          end of page
1B 40                       end of job, after the last page
```

`0C` also occurs inside raster data, so pages cannot be split by searching for it.

## Head pass

```
49 4x                       I, none or several
46 <n16>                    F, paper feed; one or more
44 00 | 44 FF               D, colour jobs only; unknown
69 76 54 32 01              i
67 <plane> <k> <n32>        g, k = 0..4 for each plane; the five counts add up to 419 x page width in pixels
419 rows for each plane:    47 <n16> <data>   or   5A for an empty row
```

- Black jobs have one plane (0), colour jobs four, in the order 2, 3, 1, 0.
- 600 dpi across, 300 dpi along the paper. A pass covers 419 rows, which is 838 rows at 600 dpi or 35.5 mm.
- `F` moves the paper by n/24000 inch, 40 units for one 600 dpi row. The driver splits feeds over 32767 into several records.
- First row of a pass, in 600 dpi rows from the top of the printable area: (sum of F on the page) / 40 - 838.
- The driver starts a pass where the content starts. With a small black dot every 838 rows all passes fall on a regular grid.
- The compression of the `G` rows is not worked out. Joining does not need it.

## Joining

`join_pages.py` keeps the header of the first page, writes the full length into `s FF`, removes the page ends and the other headers and
recalculates `F`, so that a pass of page k lands at k x slice height + its own position. Raster data is copied unchanged.

The driver cuts a custom page to 5100/300 inch (431.8 mm). Its printable area is then 6872 x 10059 px at 600 dpi.
