"""ClearToGo Setup Builder icon: same family as ClearToGo's (navy tile, round badge bottom right) - a data sheet with
rows and a gear badge. Writes a multi-size .ico (PNG entries) and a 256 px .png. Usage: make_icon.py <out folder>"""
import math
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

app = QGuiApplication([])


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    # tile (as ClearToGo)
    g = QLinearGradient(0, 0, 256, 256)
    g.setColorAt(0, QColor("#1f5290"))
    g.setColorAt(1, QColor("#0b2545"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 52, 52)
    # data sheet
    p.setBrush(QColor("white"))
    sheet = QRectF(46, 34, 126, 160)
    p.drawRoundedRect(sheet, 14, 14)
    # header band
    p.setBrush(QColor("#1363df"))
    hdr = QPainterPath()
    hdr.addRoundedRect(QRectF(46, 34, 126, 34), 14, 14)
    hdr.addRect(QRectF(46, 52, 126, 16))
    p.drawPath(hdr.simplified())
    # rows: a yellow 'fill in' cell and lines
    for i, y in enumerate((86, 114, 142)):
        p.setBrush(QColor("#ffd84d") if i == 0 else QColor("#cfe0f7"))
        p.drawRoundedRect(QRectF(62, y, 22, 16), 4, 4)
        p.setBrush(QColor("#9fb3cc"))
        p.drawRoundedRect(QRectF(94, y + 4, 62 if i != 1 else 48, 8), 4, 4)
    # badge (as ClearToGo's check badge): dark ring, green disc, white gear
    c = QPointF(184, 186)
    p.setBrush(QColor("#0b2545"))
    p.drawEllipse(c, 58, 58)
    p.setBrush(QColor("#2fa36b"))
    p.drawEllipse(c, 47, 47)
    gear = QPainterPath()
    teeth, r_out, r_in = 8, 33, 25
    pts = []
    for k in range(teeth * 4):
        a = 2 * math.pi * k / (teeth * 4) - math.pi / 2
        r = r_out if (k % 4) in (1, 2) else r_in
        pts.append(QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a)))
    gear.moveTo(pts[0])
    for q in pts[1:]:
        gear.lineTo(q)
    gear.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(c, 11, 11)
    p.setBrush(QColor("white"))
    p.setPen(QPen(QColor("white"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(gear.subtracted(hole))
    p.end()
    return img


def png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
blobs = [png(draw(s)) for s in sizes]
head = struct.pack("<HHH", 0, 1, len(sizes))
offset = 6 + 16 * len(sizes)
entries = b""
for s, b in zip(sizes, blobs):
    entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(b), offset)
    offset += len(b)
(out / "setup_builder.ico").write_bytes(head + entries + b"".join(blobs))
(out / "setup_builder.png").write_bytes(blobs[-1])
draw(32).save(str(out / "preview32.png"))
print("written", out)
