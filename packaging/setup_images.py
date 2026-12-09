"""Images of the setup wizard (packaging/setup.iss) drawn from the application logo: the tall side image of the
Welcome / Finish pages and the small logo at the top right of the other pages. BMP at 100 % to 250 % display scale.

    python packaging/setup_images.py <output folder>
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter  # noqa: E402

LOGO = Path(__file__).resolve().parent.parent / "cleartogo" / "resources" / "app.png"
SCALES = {100: "", 125: "-125", 150: "-150", 175: "-175", 200: "-200", 250: "-250"}


def side(scale: int) -> QImage:
    w, h = round(164 * scale / 100), round(314 * scale / 100)
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor("#0F1B2D"))
    g.setColorAt(1, QColor("#1A56DB"))
    p.fillRect(img.rect(), g)
    size = w * 0.62
    p.drawImage(QRectF((w - size) / 2, h * 0.22, size, size), QImage(str(LOGO)))
    font = QFont("Segoe UI", 1)
    font.setPixelSize(round(w * 0.13))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(0, h * 0.22 + size + h * 0.04, w, w * 0.2), Qt.AlignmentFlag.AlignHCenter, "ClearToGo")
    font.setPixelSize(round(w * 0.065))
    font.setBold(False)
    p.setFont(font)
    p.setPen(QColor("#C9D6EA"))
    p.drawText(QRectF(0, h * 0.22 + size + h * 0.04 + w * 0.2, w, w * 0.2), Qt.AlignmentFlag.AlignHCenter,
               "Dispatch compliance check")
    p.end()
    return img


def small(scale: int) -> QImage:
    s = round(55 * scale / 100)
    img = QImage(s, s, QImage.Format.Format_RGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(0, 0, s, s), QImage(str(LOGO)))
    p.end()
    return img


def main(out: str) -> int:
    QGuiApplication.instance() or QGuiApplication([])
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    for scale, suffix in SCALES.items():
        for name, draw in (("wizard", side), ("small", small)):
            if not draw(scale).save(str(folder / f"{name}{suffix}.bmp"), "BMP"):
                raise SystemExit(f"could not write {name}{suffix}.bmp")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "build/setup"))
