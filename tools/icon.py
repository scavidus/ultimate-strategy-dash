"""Draws lmufuel/dash.ico: the car from the timeline over a chequered line.

    python tools/icon.py

Stdlib only, like the rest: an .ico is a small header and plain pixels.
"""
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lmufuel.ui import CAR, DIM, FG, PANEL                    # noqa: E402

OUT = os.path.join(ROOT, "lmufuel", "dash.ico")
SIDE = 64                       # the drawing: the car is 63 wide


def rgb(name: str) -> tuple[int, int, int]:
    return tuple(int(name[i:i + 2], 16) for i in (1, 3, 5))


def drawing() -> list[list[tuple[int, int, int]]]:
    art = [[rgb(PANEL)] * SIDE for _ in range(SIDE)]
    for y, row in enumerate(CAR):
        for x, ch in enumerate(row):
            if ch != " ":
                art[y + 7][x] = rgb(FG if ch == "W" else DIM)
    for y in range(16):                     # two rows of eight
        for x in range(SIDE):
            art[y + 41][x] = rgb(FG) if (x // 8 + y // 8) % 2 == 0 else (11, 16, 22)
    return art


def sized(art, n: int):
    """The drawing n pixels square: each one the average of what it covers."""
    out = []
    for y in range(n):
        row = []
        ys = range(y * SIDE // n, max((y + 1) * SIDE // n, y * SIDE // n + 1))
        for x in range(n):
            xs = range(x * SIDE // n, max((x + 1) * SIDE // n, x * SIDE // n + 1))
            cells = [art[j][i] for j in ys for i in xs]
            row.append(tuple(sum(c[k] for c in cells) // len(cells)
                             for k in range(3)))
        out.append(row)
    return out


def bitmap(px) -> bytes:
    n = len(px)
    head = struct.pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0, 0, 0, 0, 0, 0)
    body = b"".join(bytes((b, g, r, 255)) for row in reversed(px)
                    for r, g, b in row)
    return head + body + bytes(((n + 31) // 32 * 4) * n)    # nothing masked


def png(px) -> bytes:
    n = len(px)
    raw = b"".join(b"\0" + bytes(v for p in row for v in p) for row in px)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def build() -> bytes:
    art = drawing()
    images = [(n, bitmap(sized(art, n))) for n in (16, 24, 32, 48, 64)]
    images.append((256, png(sized(art, 256))))
    out = struct.pack("<HHH", 0, 1, len(images))
    at = 6 + 16 * len(images)
    for n, data in images:
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32,
                           len(data), at)
        at += len(data)
    return out + b"".join(data for _, data in images)


if __name__ == "__main__":
    with open(OUT, "wb") as f:
        f.write(build())
    print(f"wrote {OUT}")
