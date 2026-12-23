"""Android draws the notification badge from its alpha channel only: a filled icon becomes a plain square."""
from pathlib import Path
import re
import struct
import zlib

WEB = Path(__file__).resolve().parents[1] / "web"


def alpha(path):
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, depth, kind = struct.unpack(">IIBB", raw[16:26])
    assert (depth, kind) == (8, 6), "8-bit RGBA expected"
    pos, data = 8, b""
    while pos < len(raw):
        size = struct.unpack(">I", raw[pos:pos + 4])[0]
        if raw[pos + 4:pos + 8] == b"IDAT":
            data += raw[pos + 8:pos + 8 + size]
        pos += size + 12
    data, line, prev, out = zlib.decompress(data), width * 4, bytes(width * 4), []
    for y in range(height):
        mode, row = data[y * (line + 1)], bytearray(data[y * (line + 1) + 1:(y + 1) * (line + 1)])
        for i in range(line):
            a, b, c = row[i - 4] if i > 3 else 0, prev[i], prev[i - 4] if i > 3 else 0
            p = a + b - c
            near = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            row[i] = (row[i] + (0, a, b, (a + b) // 2, near)[mode]) & 255
        out.append(row[3::4])
        prev = row
    return width, height, out


def test_badge_is_a_shape_on_transparent_background():
    worker = (WEB / "blinq-sw.js").read_text(encoding="utf-8")
    badge, icon = (WEB / re.search(rf"{key}: '/([^?']+)", worker)[1] for key in ("badge", "icon"))
    assert badge != icon and icon.is_file()
    width, height, rows = alpha(badge)
    assert (width, height) == (192, 192)
    assert not any(rows[y][x] for x in (0, 191) for y in range(192)) and not any(rows[0]) and not any(rows[191])
    solid = sum(v > 127 for row in rows for v in row) / (192 * 192)
    assert .1 < solid < .5, solid
