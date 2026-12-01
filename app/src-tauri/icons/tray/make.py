"""Draws the tray ring icons (stdlib only): python3 make.py, then commit the PNGs.

32 px (16 at 200%). Shape first, colour last: only P0 is red. The black set is the
Mac template and the Windows light-taskbar set; "-white" is for dark taskbars.
"""

import math
import struct
import zlib
from pathlib import Path

SIZE, SS = 32, 4  # pixels, supersamples per axis
C, R, W = 16.0, 10.0, 2.5  # ring centre, radius, stroke


def ring(x, y):
    return abs(math.hypot(x - C, y - C) - R) <= W / 2


def disc(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) <= r


def dashed(x, y):
    a = math.atan2(y - C, x - C) % (math.pi / 4)
    return ring(x, y) and a < math.pi / 4 * 0.55


def bars(x, y):
    return 11 <= y <= 21 and (11.75 <= x <= 14.25 or 17.75 <= x <= 20.25)


SHAPES = {
    "calm": [ring],  # ◯
    "attention": [ring, disc(28, 4, 3.5)],  # ◯•
    "p0": [ring, disc(C, C, 6)],  # ◉
    "blind": [dashed],  # ◌
    "paused": [ring, bars],  # ◯‖
    "full_stop": [lambda x, y: 7 <= x <= 25 and 7 <= y <= 25],  # ■
}
INKS = {"": (0, 0, 0), "-white": (255, 255, 255)}
RED = {"": (0xD7, 0x00, 0x15), "-white": (0xFF, 0x69, 0x61)}  # critical, light and dark


def png(rgba: bytes) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + rgba[y * SIZE * 4 : (y + 1) * SIZE * 4] for y in range(SIZE))
    head = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def draw(parts, colour) -> bytes:
    out = bytearray()
    for py in range(SIZE):
        for px in range(SIZE):
            hits = sum(
                any(p(px + (i + 0.5) / SS, py + (j + 0.5) / SS) for p in parts) for i in range(SS) for j in range(SS)
            )
            out += bytes(colour) + bytes([round(255 * hits / SS**2)])
    return bytes(out)


if __name__ == "__main__":
    here = Path(__file__).parent
    for name, parts in SHAPES.items():
        for suffix, ink in INKS.items():
            colour = RED[suffix] if name == "p0" else ink
            (here / f"{name}{suffix}.png").write_bytes(png(draw(parts, colour)))
