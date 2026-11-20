"""Draw the application icon (original design) and write dispatch_assistant/resources/app.ico + app.png.

Airliner climbing along a dashed route on a navy tile, green check badge = dispatch release / compliance.
Run:  .venv\\Scripts\\python.exe tools\\make_icon.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QTransform)

OUT = Path(__file__).resolve().parent.parent / "dispatch_assistant" / "resources"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def _airplane() -> QPainterPath:
    """Top view, nose up, in a 100 x 100 box."""
    p = QPainterPath()
    p.setFillRule(Qt.FillRule.WindingFill)
    p.addRoundedRect(QRectF(45, 4, 10, 88), 5, 5)  # fuselage
    wing = QPainterPath()
    wing.moveTo(50, 34)
    wing.lineTo(97, 58)
    wing.lineTo(97, 66)
    wing.lineTo(50, 54)
    wing.lineTo(3, 66)
    wing.lineTo(3, 58)
    wing.closeSubpath()
    tail = QPainterPath()
    tail.moveTo(50, 76)
    tail.lineTo(71, 88)
    tail.lineTo(71, 94)
    tail.lineTo(50, 89)
    tail.lineTo(29, 94)
    tail.lineTo(29, 88)
    tail.closeSubpath()
    return p.united(wing).united(tail)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    # tile
    g = QLinearGradient(0, 0, 256, 256)
    g.setColorAt(0, QColor("#1B4F8A"))
    g.setColorAt(1, QColor("#0B2545"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 52, 52)
    # route (left out at the smallest sizes - it would only blur)
    if size >= 32:
        route = QPainterPath(QPointF(40, 206))
        route.cubicTo(QPointF(60, 160), QPointF(85, 136), QPointF(112, 122))
        pen = QPen(QColor("#9CC3E6"), 9, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
        pen.setDashPattern([1.2, 2.2])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(route)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#9CC3E6"))
        p.drawEllipse(QPointF(40, 206), 12, 12)
    # airliner, heading up-right
    plane = _airplane()
    k = 1.25 if size >= 32 else 1.55
    t = QTransform()
    t.translate(132 if size >= 32 else 112, 96 if size >= 32 else 104)
    t.rotate(45)
    t.scale(k, k)
    t.translate(-50, -50)
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(t.map(plane))
    # check badge
    c, r = QPointF(190, 190), 46
    p.setBrush(QColor("#0B2545"))
    p.drawEllipse(c, r + 9, r + 9)
    p.setBrush(QColor("#2FA463"))
    p.drawEllipse(c, r, r)
    tick = QPainterPath(QPointF(168, 191))
    tick.lineTo(184, 207)
    tick.lineTo(212, 176)
    p.setPen(QPen(QColor("#FFFFFF"), 13, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(tick)
    p.end()
    return img


def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba.data())


def write_ico(path: Path, images: list[QImage]) -> None:
    """ICO with PNG-compressed entries (Windows Vista and later)."""
    pngs = [_png(i) for i in images]
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, data = b"", b""
    for img, png in zip(images, pngs):
        w = img.width() if img.width() < 256 else 0
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    path.write_bytes(head + entries + data)


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841 - needed for QPainter text/fonts
    images = [render(s) for s in SIZES]
    OUT.mkdir(parents=True, exist_ok=True)
    write_ico(OUT / "app.ico", images)
    images[-1].save(str(OUT / "app.png"))
    print("written", OUT / "app.ico", OUT / "app.png")


if __name__ == "__main__":
    main()
