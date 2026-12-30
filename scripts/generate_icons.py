#!/usr/bin/env python3
"""Generate multi-resolution Windows .ico and macOS .icns icons from assets/quire-studio.svg.

Uses PySide6.QtSvg + pure-Python struct packing (PNG-in-ICO / PNG-in-ICNS).
Usage:
  QT_QPA_PLATFORM=offscreen .venv/bin/python -B scripts/generate_icons.py
"""

import os
import struct
import sys

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SVG = os.path.join(ROOT, "assets", "quire-studio.svg")
DEFAULT_ICO = os.path.join(ROOT, "assets", "quire-studio.ico")
DEFAULT_ICNS = os.path.join(ROOT, "assets", "quire-studio.icns")
ICON_SIZES = (16, 32, 48, 64, 128, 256)
ICNS_FRAMES = (
    (16, b"icp4"),
    (32, b"icp5"),
    (64, b"icp6"),
    (128, b"ic07"),
    (256, b"ic08"),
    (512, b"ic09"),
    (1024, b"ic10"),
)


def render_svg_png_bytes(svg_path, size):
    renderer = QSvgRenderer(svg_path)
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG file: {svg_path}")
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    ok = img.save(buf, "PNG")
    buf.close()
    if not ok:
        raise RuntimeError(f"Failed to encode {size}x{size} PNG frame")
    return bytes(buf.data())


def build_ico_bytes(svg_path, sizes=ICON_SIZES):
    frames = [(s, render_svg_png_bytes(svg_path, s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    blobs = []
    for size, png in frames:
        dim = 0 if size >= 256 else size
        entries.append(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        )
        blobs.append(png)
        offset += len(png)
    return header + b"".join(entries) + b"".join(blobs)


def build_icns_bytes(svg_path, frames_spec=ICNS_FRAMES):
    chunks = []
    for size, ostype in frames_spec:
        png = render_svg_png_bytes(svg_path, size)
        chunks.append(ostype + struct.pack(">I", 8 + len(png)) + png)
    body = b"".join(chunks)
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


def generate_ico(svg_path=DEFAULT_SVG, ico_path=DEFAULT_ICO, sizes=ICON_SIZES):
    created_app = False
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(sys.argv[:1])
        created_app = True
    try:
        data = build_ico_bytes(svg_path, sizes=sizes)
    finally:
        if created_app:
            app.quit()
    os.makedirs(os.path.dirname(os.path.abspath(ico_path)), exist_ok=True)
    with open(ico_path, "wb") as f:
        f.write(data)
    return ico_path, len(sizes), len(data)


def generate_icns(svg_path=DEFAULT_SVG, icns_path=DEFAULT_ICNS, frames_spec=ICNS_FRAMES):
    created_app = False
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(sys.argv[:1])
        created_app = True
    try:
        data = build_icns_bytes(svg_path, frames_spec=frames_spec)
    finally:
        if created_app:
            app.quit()
    os.makedirs(os.path.dirname(os.path.abspath(icns_path)), exist_ok=True)
    with open(icns_path, "wb") as f:
        f.write(data)
    return icns_path, len(frames_spec), len(data)


def main():
    if len(sys.argv) > 2:
        svg_path, out_path = sys.argv[1], sys.argv[2]
        if out_path.lower().endswith(".icns"):
            out, count, nbytes = generate_icns(svg_path, out_path)
        else:
            out, count, nbytes = generate_ico(svg_path, out_path)
        print(f"Wrote {out} ({count} frames, {nbytes} bytes)")
        return
    svg_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SVG
    out_ico, ico_cnt, ico_len = generate_ico(svg_path, DEFAULT_ICO)
    print(f"Wrote {out_ico} ({ico_cnt} frames, {ico_len} bytes)")
    out_icns, icns_cnt, icns_len = generate_icns(svg_path, DEFAULT_ICNS)
    print(f"Wrote {out_icns} ({icns_cnt} frames, {icns_len} bytes)")


if __name__ == "__main__":
    main()
