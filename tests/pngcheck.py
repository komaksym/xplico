from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from pathlib import Path


def paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_rows(path: str | Path) -> tuple[int, int, int, Iterator[bytearray]]:
    raw = Path(path).read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    width = height = 0
    ctype = 0
    body = b""
    while pos < len(raw):
        (length, kind) = struct.unpack(">I4s", raw[pos : pos + 8])
        data = raw[pos + 8 : pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", data)
            assert depth == 8 and interlace == 0 and ctype in (2, 6)
        elif kind == b"IDAT":
            body += data
        pos += 12 + length
    channels = 3 if ctype == 2 else 4
    stride = width * channels
    pixels = zlib.decompress(body)

    def rows() -> Iterator[bytearray]:
        prev = bytearray(stride)
        p = 0
        for _ in range(height):
            f = pixels[p]
            p += 1
            line = bytearray(pixels[p : p + stride])
            p += stride
            if f == 1:
                for i in range(channels, stride):
                    line[i] = (line[i] + line[i - channels]) & 255
            elif f == 2:
                for i in range(stride):
                    line[i] = (line[i] + prev[i]) & 255
            elif f == 3:
                for i in range(stride):
                    left = line[i - channels] if i >= channels else 0
                    line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
            elif f == 4:
                for i in range(stride):
                    left = line[i - channels] if i >= channels else 0
                    up = prev[i]
                    upleft = prev[i - channels] if i >= channels else 0
                    line[i] = (line[i] + paeth(left, up, upleft)) & 255
            prev = line
            yield line

    return width, height, channels, rows()


def luminance(path: str | Path) -> list[float]:
    width, _height, channels, rows = _png_rows(path)
    out: list[float] = []
    for line in rows:
        for x in range(width):
            r, g, b = line[x * channels], line[x * channels + 1], line[x * channels + 2]
            out.append(0.299 * r + 0.587 * g + 0.114 * b)
    return out


def interior_rec709_luma(path: str | Path, inset: float = 0.1) -> tuple[tuple[int, int], float]:
    """Return image size and mean Rec.709 luma over the central interior crop."""
    width, height, channels, rows = _png_rows(path)
    x0, x1 = int(width * inset), width - int(width * inset)
    y0, y1 = int(height * inset), height - int(height * inset)
    total = 0.0
    count = 0
    for y, line in enumerate(rows):
        if y < y0:
            continue
        if y >= y1:
            break
        for x in range(x0, x1):
            r = line[x * channels]
            g = line[x * channels + 1]
            b = line[x * channels + 2]
            total += 0.2126 * r + 0.7152 * g + 0.0722 * b
        count += x1 - x0
    return (width, height), total / count


def variance(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)
