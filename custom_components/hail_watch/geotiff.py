"""Reads a square around home from a Radar-DPC GeoTIFF (no HA dependency, standard library only).

One float32 band on a 1 km Transverse Mercator grid, one row per strip, LZW: only the rows of the
square are decoded, so neither Pillow nor numpy is needed.
"""

from __future__ import annotations

import math
import struct
import zlib

HALF = 150  # km on each side of home

Grid = dict[tuple[int, int], float]


class OutsideRadar(ValueError):
    """Home is not on the radar grid."""


def tmerc(lat: float, lon: float, lat0: float = 42.0, lon0: float = 12.5) -> tuple[float, float]:
    """WGS84 to the metres of the radar grid (Snyder's series)."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)

    def arc(p: float) -> float:
        return a * (
            (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * p
            - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * p)
            + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * p)
            - (35 * e2**3 / 3072) * math.sin(6 * p)
        )

    phi = math.radians(lat)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t, c = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2
    q = math.radians(lon - lon0) * math.cos(phi)
    x = n * (q + (1 - t + c) * q**3 / 6 + (5 - 18 * t + t**2 + 72 * c - 58 * ep2) * q**5 / 120)
    y = (
        arc(phi)
        - arc(math.radians(lat0))
        + n
        * math.tan(phi)
        * (
            q**2 / 2
            + (5 - t + 9 * c + 4 * c**2) * q**4 / 24
            + (61 - 58 * t + t**2 + 600 * c - 330 * ep2) * q**6 / 720
        )
    )
    return x, y


def on_grid(lat: float, lon: float) -> bool:
    """Whether the radar grid (1200 x 1400 km around Italy) holds that point."""
    x, y = tmerc(lat, lon)
    return -600000 <= x < 600000 and -750000 < y <= 650000


def lzw_decode(data: bytes) -> bytes:
    """TIFF flavour of LZW (most significant bit first, early change)."""
    base = [bytes((i,)) for i in range(256)] + [b"", b""]
    table = list(base)
    out = []
    width, buffer, bits = 9, 0, 0
    previous: bytes | None = None
    for byte in data:
        buffer = (buffer << 8) | byte
        bits += 8
        if bits < width:
            continue
        bits -= width
        code = buffer >> bits
        buffer &= (1 << bits) - 1
        if code == 256:
            table = list(base)
            width, previous = 9, None
            continue
        if code == 257:
            break
        if previous is None:
            entry = table[code]
        else:
            entry = table[code] if code < len(table) else previous + previous[:1]
            table.append(previous + entry[:1])
            size = len(table)
            if size >= 2047:
                width = 12
            elif size >= 1023:
                width = 11
            elif size >= 511:
                width = 10
        out.append(entry)
        previous = entry
    return b"".join(out)


def _tags(tif: bytes, order: str) -> dict[int, tuple]:
    kinds = {1: "B", 3: "H", 4: "I", 12: "d", 16: "Q"}
    offset = struct.unpack_from(order + "I", tif, 4)[0]
    tags = {}
    for i in range(struct.unpack_from(order + "H", tif, offset)[0]):
        position = offset + 2 + i * 12
        tag, kind, count = struct.unpack_from(order + "HHI", tif, position)
        if kind not in kinds:
            continue
        fmt = f"{order}{count}{kinds[kind]}"
        start = position + 8
        if struct.calcsize(fmt) > 4:
            start = struct.unpack_from(order + "I", tif, start)[0]
        tags[tag] = struct.unpack_from(fmt, tif, start)
    return tags


def read_window(tif: bytes, lat: float, lon: float) -> Grid:
    """The positive values around home: {(km east, km north): value}."""
    order = {b"II": "<", b"MM": ">"}.get(tif[:2])
    if order is None or struct.unpack_from(order + "H", tif, 2)[0] != 42:
        raise ValueError("not a classic TIFF")
    tags = _tags(tif, order)
    columns, rows = tags[256][0], tags[257][0]
    if tags[258][0] != 32 or tags.get(339, (3,))[0] != 3 or tags.get(277, (1,))[0] != 1:
        raise ValueError("expected one float32 band")
    if tags.get(317, (1,))[0] != 1 or 273 not in tags:
        raise ValueError("unsupported TIFF layout")
    compression = tags.get(259, (1,))[0]
    per_strip = min(tags.get(278, (rows,))[0], rows)
    scale = tags.get(33550, (1000.0, 1000.0))
    tie = tags.get(33922, (0, 0, 0, -600000.0, 650000.0, 0))
    x, y = tmerc(lat, lon)
    col0, row0 = int((x - tie[3]) // scale[0]), int((tie[4] - y) // scale[1])
    if not (0 <= col0 < columns and 0 <= row0 < rows):
        raise OutsideRadar
    first, last = max(0, row0 - HALF), min(rows - 1, row0 + HALF)
    left, right = max(0, col0 - HALF), min(columns - 1, col0 + HALF)
    grid: Grid = {}
    for strip in range(first // per_strip, last // per_strip + 1):
        raw = tif[tags[273][strip] : tags[273][strip] + tags[279][strip]]
        if compression == 5:
            raw = lzw_decode(raw)
        elif compression in (8, 32946):
            raw = zlib.decompress(raw)
        elif compression != 1:
            raise ValueError(f"unsupported TIFF compression {compression}")
        top = strip * per_strip
        for row in range(max(first, top), min(last, top + per_strip - 1) + 1):
            begin = ((row - top) * columns + left) * 4
            values = struct.unpack_from(f"{order}{right - left + 1}f", raw, begin)
            for index, value in enumerate(values):
                if value > 0:
                    grid[(left + index - col0, row0 - row)] = value
    return grid
