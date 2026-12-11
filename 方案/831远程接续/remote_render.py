"""Read back a frozen synthetic page in the hosted runner's actual Chromium."""

import hashlib
import json
import struct
import sys
import tempfile
import zlib
from pathlib import Path


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "运行快照"))
from teacher_render import browser_proof, render_page


def diagram():
    width, height = 120, 80
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            on_axis = x == 10 or y == 69
            on_line = 10 <= x <= 104 and abs((y - 69) * 2 + x - 10) <= 1
            rows.extend((21, 85, 164) if on_line else (30, 30, 30) if on_axis else (255, 255, 255))

    def png_chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    header = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) + png_chunk(b"IDAT", zlib.compress(rows)) + png_chunk(b"IEND", b"")


def main():
    body = r"隔离显示校验。式子为 \(3^2+4^2=25\)。"
    picture = diagram()
    figure = {"path": "synthetic.png", "sha256": hashlib.sha256(picture).hexdigest(), "alt": "隔离坐标图"}
    page, formulas = render_page(body, [(figure, picture)])
    with tempfile.TemporaryDirectory(prefix="831-remote-view-") as directory:
        frozen = Path(directory) / "page.html"
        frozen.write_bytes(page)
        evidence, _ = browser_proof(frozen, body, formulas, [figure])
        assert all(row["body_sha256"] == hashlib.sha256(body.encode()).hexdigest() for row in evidence["views"])
    print(json.dumps({"mode": "TEST", "browser": evidence["browser"],
                      "verifiedWidths": [row["width"] for row in evidence["views"]],
                      "textMathAndFigureReadback": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()
