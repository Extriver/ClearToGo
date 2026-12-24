"""Airport timeline window (operator 2026-12-14): engine/timeline.py drawn on one UTC axis. Display only."""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QToolTip, QVBoxLayout,
                               QWidget)

from ..core.enums import Status
from ..engine.timeline import Timeline
from ..palette import c as pal

TONE = {Status.VALID: "valid", Status.CONDITIONAL: "cond", Status.INVALID: "invalid", Status.UNKNOWN: "unknown",
        Status.NOT_APPLICABLE: "na"}
LEFT, RIGHT, TOP, ROW_H, LANE_H = 230, 24, 64, 100, 30


class TimelineView(QWidget):
    def __init__(self, tl: Timeline, title: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.tl = tl
        self.title = title
        self.hits: list[tuple[QRectF, str]] = []
        self.setMouseTracking(True)
        # sizes (the flight screen draws it more compact, redesign 2026-12-24)
        self.left, self.right, self.top, self.row_h, self.lane_h = LEFT, RIGHT, TOP, ROW_H, LANE_H
        self.setMinimumHeight(self.top + max(len(tl.lanes), 1) * self.row_h + 40)
        self.setMinimumWidth(900)

    def x(self, t) -> float:
        span = (self.tl.end - self.tl.start).total_seconds() or 1
        return self.left + (t - self.tl.start).total_seconds() / span * (self.width() - self.left - self.right)

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hits = []
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(pal("panel")))
        f = QFont(self.font())
        f.setPointSize(9)
        bold = QFont(f)
        bold.setBold(True)
        big = QFont(bold)
        big.setPointSize(12)
        if self.title:
            p.setFont(big)
            p.setPen(QColor(pal("text")))
            p.drawText(16, 28, self.title)
            p.setFont(f)
            p.setPen(QColor(pal("muted")))
            p.drawText(16, 48, "Times UTC. Blue box = when the flight needs the airport. Bars = TAF periods and "
                               "NOTAMs with an effect, coloured by the check (hover for the text).")
        p.setFont(f)
        self.paint_under(p)
        bottom = self.top + len(self.tl.lanes) * self.row_h
        t = self.tl.start
        hours = (self.tl.end - self.tl.start).total_seconds() / 3600
        step = 1 if hours <= 14 else 2 if hours <= 28 else 3
        while t <= self.tl.end:
            x = self.x(t)
            p.setPen(QPen(QColor(pal("border")), 1))
            p.drawLine(int(x), self.top, int(x), bottom)
            p.setPen(QColor(pal("muted")))
            p.drawText(int(x) - 16, bottom + 18, f"{t:%H:%M}")
            if t.hour == 0:
                p.drawText(int(x) - 16, bottom + 32, f"{t:%d %b}")
            t += timedelta(hours=step)
        for i, lane in enumerate(self.tl.lanes):
            y = self.top + i * self.row_h + 8
            if i:
                p.setPen(QPen(QColor(pal("border")), 1))
                p.drawLine(16, y - 8, W - self.right, y - 8)
            nf = QFont(bold)
            nf.setPointSize(11)
            p.setFont(nf)
            p.setPen(QColor(pal("text")))
            p.drawText(16, y + 18, lane.icao)
            p.setFont(f)
            p.setPen(QColor(pal("muted")))
            p.drawText(QRectF(16, y + 24, self.left - 24, 18), Qt.AlignmentFlag.AlignLeft, lane.subtitle)
            key = TONE.get(lane.status, "na")
            if "fails" in lane.verdict:
                key = "invalid"
            vf = QFont(bold)
            vf.setPointSize(8)
            p.setFont(vf)
            tw = p.fontMetrics().horizontalAdvance(lane.verdict.upper()) + 14
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal(key + "_bg") if key in ("valid", "cond", "invalid", "unknown") else pal("panel2")))
            p.drawRoundedRect(QRectF(16, y + 48, tw, 18), 3, 3)
            p.setPen(QColor(pal(key)))
            p.drawText(QRectF(16, y + 48, tw, 18), Qt.AlignmentFlag.AlignCenter, lane.verdict.upper())
            p.setFont(f)
            lanes = {"TAF": [b for b in lane.bars if b.lane == "TAF"], "NOTAM": [b for b in lane.bars if b.lane == "NOTAM"]}
            # TAF: prevailing on the first line; TEMPO / PROB stacked under it would hide the NOTAMs, so they share
            # the TAF line drawn thinner on top
            for k, kind in enumerate(("TAF", "NOTAM")):
                yy = y + 2 + k * (self.lane_h + 8)
                for b in lanes[kind]:
                    tone = TONE.get(b.status, "unknown")
                    temp = kind == "TAF" and (b.label.startswith(("TEMPO", "PROB", "INTER")))
                    r = QRectF(self.x(b.start) + 1, yy + (self.lane_h / 2 if temp else 0), max(self.x(b.end) - self.x(b.start) - 2, 4),
                               self.lane_h / 2 if temp else self.lane_h)
                    p.setPen(Qt.PenStyle.NoPen)
                    bg = tone + "_bg" if tone in ("valid", "cond", "invalid", "unknown") else "panel2"
                    p.setBrush(QColor(pal(bg)))
                    p.drawRoundedRect(r, 4, 4)
                    p.setBrush(QColor(pal(tone)))
                    p.drawRoundedRect(QRectF(r.x(), r.y(), 3, r.height()), 1.5, 1.5)
                    p.setPen(QColor(pal(tone)))
                    bf = QFont(f)
                    bf.setPointSize(8 if temp else 9)
                    bf.setBold(b.status == Status.INVALID or b.closure)
                    p.setFont(bf)
                    text = ("● " if b.closure else "") + (b.label if kind == "TAF" else b.label)
                    p.drawText(r.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(r.width() - 12)))
                    p.setFont(f)
                    self.hits.append((r, b.note))
            if not lane.bars:
                p.setPen(QColor(pal("muted")))
                p.drawText(QRectF(self.left + 8, y + 2, W - self.left - self.right - 16, self.lane_h), Qt.AlignmentFlag.AlignVCenter,
                           "Take-off minimum only - no TAF comparison drawn (see the result)" if lane.role == "DEP"
                           else "No TAF period or NOTAM with an effect to draw")
            ws, we = lane.window
            if ws and we:
                x0, x1 = self.x(ws), self.x(we)
                if x1 - x0 < 6:
                    x0, x1 = x0 - 3, x0 + 3
                box = QRectF(x0, y - 4, x1 - x0, self.row_h - 16)
                sh = QColor(pal("accent"))
                sh.setAlpha(36)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sh)
                p.drawRect(box)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(pal("accent")), 1.5, Qt.PenStyle.DashLine))
                p.drawRect(box)
                self.hits.append((box, f"{lane.icao} needed {ws:%d/%H%MZ}" + (f"-{we:%d/%H%MZ}" if we - ws > timedelta(minutes=1) else "")))
        p.end()

    def paint_under(self, p: QPainter) -> None:
        """Drawn before the lanes (the flight screen: selected lane)."""

    def mouseMoveEvent(self, e) -> None:  # noqa: N802 - Qt API
        pos = e.position()
        for r, note in self.hits:
            if r.contains(pos):
                QToolTip.showText(e.globalPosition().toPoint(), note, self)
                return
        QToolTip.hideText()


class TimelineDialog(QDialog):
    def __init__(self, tl: Timeline, title: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Timeline")
        self.resize(1240, min(900, TOP + len(tl.lanes) * ROW_H + 140))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 10)
        self.view = TimelineView(tl, title)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.view)
        lay.addWidget(sc, 1)
        row = QHBoxLayout()
        leg = "  ".join(f"<span style='color:{pal(k)};'>■</span> {n}" for k, n in
                        [("valid", "meets the requirement"), ("cond", "conditional / to check"), ("invalid", "fails"),
                         ("unknown", "not determined")])
        row.addWidget(QLabel(f"<span style='color:{pal('muted')};'>{leg} &nbsp; <span style='color:{pal('accent')};'>"
                             "┅</span> airport needed &nbsp; ● closure</span>"), 1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
