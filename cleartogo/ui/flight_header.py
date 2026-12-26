"""Flight screen header, design B (operator 2026-12-26, 'Route strip'): departure / arrival with STD / STA and the
block time on a line, then an aircraft card and the tankering card. Display only - no business logic."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout

from ..palette import c as pal

CARD_H = 76


def _paint_card(w: QFrame, bg: str = "", border: str = "") -> None:
    """Rounded card in the CURRENT theme colours (painted, so a Day / Night switch never leaves old colours)."""
    p = QPainter(w)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(border or pal("border")), 1))
    p.setBrush(QColor(bg or pal("panel")))
    p.drawRoundedRect(QRectF(w.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
    p.end()


def block_text(std: Optional[datetime], sta: Optional[datetime]) -> str:
    """"12h 21m block" from STD / STA ('' when one is missing or STA is not after STD)."""
    if not std or not sta or sta <= std:
        return ""
    m = int((sta - std).total_seconds() // 60)
    return f"{m // 60}h {m % 60:02d}m block"


class RouteStrip(QFrame):
    """LLBG  STD 25 1400Z  ●- - - ✈ - - -●  KJFK  STA 26 0221Z, block time under the plane."""

    def __init__(self):
        super().__init__()
        self.setObjectName("RouteStrip")
        self.setFixedHeight(CARD_H)
        self.setMinimumWidth(360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.dep = self.dest = ""
        self.std: Optional[datetime] = None
        self.sta: Optional[datetime] = None
        self.restyle()

    def restyle(self) -> None:
        self.update()

    def set_flight(self, dep: str, dest: str, std: Optional[datetime], sta: Optional[datetime]) -> None:
        self.dep, self.dest, self.std, self.sta = dep, dest, std, sta
        self.update()

    def paintEvent(self, e) -> None:  # noqa: N802 - Qt API
        _paint_card(self)
        if not (self.dep or self.dest):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, pad = self.width(), 18
        big = QFont(self.font())
        big.setPointSizeF(15)
        big.setWeight(QFont.Weight.Bold)
        mono = QFont("Consolas")
        mono.setPointSizeF(9.5)
        small = QFont(self.font())
        small.setPointSizeF(8.5)
        small.setWeight(QFont.Weight.DemiBold)
        text, muted, accent = QColor(pal("text")), QColor(pal("muted")), QColor(pal("accent"))
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        p.setFont(big)
        p.setPen(text)
        p.drawText(QRectF(pad, 8, 140, 32), left, self.dep or "-")
        p.drawText(QRectF(w - pad - 140, 8, 140, 32), right, self.dest or "-")
        dep_w = p.fontMetrics().horizontalAdvance(self.dep or "-")
        dest_w = p.fontMetrics().horizontalAdvance(self.dest or "-")
        p.setFont(mono)
        p.setPen(muted)
        std = f"STD {self.std:%d %H%MZ}" if self.std else "STD -"
        sta = f"STA {self.sta:%d %H%MZ}" if self.sta else "STA -"
        p.drawText(QRectF(pad, 42, 200, 22), left, std)
        p.drawText(QRectF(w - pad - 200, 42, 200, 22), right, sta)
        # the line between the airports, the plane in the middle, the block time under it
        x0, x1, y = pad + dep_w + 18, w - pad - dest_w - 18, 24.0
        if x1 - x0 > 60:
            pen = QPen(QColor(pal("border")), 2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(x0, y), 4.5, 4.5)
            p.drawEllipse(QPointF(x1, y), 4.5, 4.5)
            mid = (x0 + x1) / 2
            p.setBrush(QColor(pal("panel")))
            p.drawRect(QRectF(mid - 14, y - 9, 28, 18))
            p.setBrush(accent)
            p.drawPath(_plane(QPointF(mid, y), 11))
            blk = block_text(self.std, self.sta)
            if blk:
                p.setFont(small)
                p.setPen(muted)
                p.drawText(QRectF(mid - 90, 42, 180, 22), Qt.AlignmentFlag.AlignCenter, blk)
        p.end()


def _plane(c: QPointF, s: float) -> QPainterPath:
    """A small aircraft seen from above, nose to the right (drawn, so it never depends on a font glyph)."""
    pts = [(1.0, 0.0), (0.55, -0.1), (0.15, -0.1), (-0.25, -0.85), (-0.42, -0.85), (-0.2, -0.1), (-0.65, -0.1),
           (-0.82, -0.38), (-0.95, -0.38), (-0.85, 0.0), (-0.95, 0.38), (-0.82, 0.38), (-0.65, 0.1), (-0.2, 0.1),
           (-0.42, 0.85), (-0.25, 0.85), (0.15, 0.1), (0.55, 0.1)]
    path = QPainterPath()
    path.moveTo(c.x() + pts[0][0] * s, c.y() + pts[0][1] * s)
    for x, y in pts[1:]:
        path.lineTo(c.x() + x * s, c.y() + y * s)
    path.closeSubpath()
    return path


class InfoCard(QFrame):
    """Small card: LABEL / value / one muted line under it. ``clicked`` when it is clickable."""

    clicked = Signal()

    def __init__(self, label: str, name: str = "InfoCard"):
        super().__init__()
        self.setObjectName(name)
        self.setFixedHeight(CARD_H)
        self.setMinimumWidth(170)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 8, 14, 8)
        v.setSpacing(0)
        self.key = QLabel(label)
        self.value = QLabel("-")
        self.sub = QLabel("")
        for w_ in (self.key, self.value, self.sub):
            w_.setStyleSheet("background:transparent; border:none;")
            v.addWidget(w_)
        self._colours: tuple[str, str, str] = ("", "", "")
        self.restyle()

    def set_colours(self, fg: str = "", bg: str = "", border: str = "") -> None:
        self._colours = (fg, bg, border)
        self.restyle()

    def restyle(self) -> None:
        fg = self._colours[0]
        self.key.setStyleSheet(f"background:transparent; border:none; color:{fg or pal('muted')}; font-size:7.5pt; "
                               "font-weight:600; letter-spacing:1px;")
        self.value.setStyleSheet(f"background:transparent; border:none; color:{fg or pal('text')}; font-size:13pt; "
                                 "font-weight:700;")
        self.sub.setStyleSheet(f"background:transparent; border:none; color:{fg or pal('muted')}; font-size:8.5pt;")
        self.update()

    def paintEvent(self, e) -> None:  # noqa: N802 - Qt API
        _paint_card(self, self._colours[1], self._colours[2])
        if not self._colours[0] and self.key.styleSheet().find(pal("muted")) < 0:
            self.restyle()  # theme switched since the last paint: label colours follow

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802 - Qt API
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)
