"""Makes Radar-DPC like GeoTIFFs (float32, 1 km, LZW, one row per strip) with storms around home."""

import math
import struct

COLUMNS, ROWS = 1200, 1400
LAT, LON = 45.54, 10.21
COL0, ROW0 = 421, 254


def lzw_encode(data: bytes) -> bytes:
    table = {bytes((i,)): i for i in range(256)}
    size, width, buffer, bits = 258, 9, 256, 9
    out = bytearray()

    def flush():
        nonlocal buffer, bits
        while bits >= 8:
            bits -= 8
            out.append(buffer >> bits)
            buffer &= (1 << bits) - 1

    word = b""
    for value in data:
        longer = word + bytes((value,))
        if longer in table:
            word = longer
            continue
        buffer, bits = (buffer << width) | table[word], bits + width
        flush()
        table[longer] = size
        size += 1
        if size in (512, 1024, 2048):
            width += 1
        elif size == 4094:
            buffer, bits = (buffer << width) | 256, bits + width
            flush()
            table = {bytes((i,)): i for i in range(256)}
            size, width = 258, 9
        word = bytes((value,))
    buffer, bits = (buffer << width) | table[word], bits + width
    flush()
    if size in (511, 1023, 2047):
        width += 1
    buffer, bits = (buffer << width) | 257, bits + width
    flush()
    if bits:
        out.append((buffer << (8 - bits)) & 0xFF)
    return bytes(out)


EMPTY = lzw_encode(struct.pack("<f", -9998.0) * COLUMNS)


def geotiff(cells: list[tuple[float, float, float, float]], hail: bool = False) -> bytes:
    """Cells: (km east, km north, peak dBZ, width km); hail=True gives the probability product."""
    rows: dict[int, list[float]] = {}
    for east, north, peak, width in cells:
        for dn in range(-20, 21):
            for de in range(-20, 21):
                value = peak - 4 * (math.hypot(de, dn) / width) ** 2
                if hail:
                    value = 0.8 if value >= 54 else -9998.0
                if value <= 0:
                    continue
                column, row = COL0 + round(east) + de, ROW0 - round(north) - dn
                if 0 <= column < COLUMNS and 0 <= row < ROWS:
                    line = rows.setdefault(row, [-9998.0] * COLUMNS)
                    line[column] = max(line[column], value)
    strips = [lzw_encode(struct.pack(f"<{COLUMNS}f", *rows[r])) if r in rows else EMPTY for r in range(ROWS)]
    entries = 12
    head = 8 + 2 + entries * 12 + 4
    offsets_at, counts_at = head, head + ROWS * 4
    scale_at, tie_at = counts_at + ROWS * 4, counts_at + ROWS * 4 + 24
    offset = tie_at + 48
    offsets = []
    for strip in strips:
        offsets.append(offset)
        offset += len(strip)
    tags = [
        (256, 3, 1, COLUMNS),
        (257, 3, 1, ROWS),
        (258, 3, 1, 32),
        (259, 3, 1, 5),
        (262, 3, 1, 1),
        (273, 4, ROWS, offsets_at),
        (277, 3, 1, 1),
        (278, 3, 1, 1),
        (279, 4, ROWS, counts_at),
        (339, 3, 1, 3),
        (33550, 12, 3, scale_at),
        (33922, 12, 6, tie_at),
    ]
    out = struct.pack("<2sHIH", b"II", 42, 8, entries)
    out += b"".join(struct.pack("<HHII", *t) for t in tags) + bytes(4)
    out += struct.pack(f"<{ROWS}I", *offsets) + struct.pack(f"<{ROWS}I", *map(len, strips))
    out += struct.pack("<3d", 1000, 1000, 0) + struct.pack("<6d", 0, 0, 0, -600000, 650000, 0)
    return out + b"".join(strips)
