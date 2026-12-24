"""Route timeline of the flight screen (redesign 2026-12-24, operator: 'I loved the timeline of a flight').

The airport timeline (engine/timeline.py, the same drawing as the Timeline window) always visible under the verdict:
one row per airport with its role and required minima on the left, TAF periods and NOTAMs coloured by their effect,
the blue box = when the flight needs the airport; NOW / STD / STA lines. Click a row = that airport below.
Display only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from ..engine.timeline import Timeline
from ..palette import c as pal
from .timeline_dialog import TimelineView


class FlightTimeline(TimelineView):
    clicked = Signal(int)  # row index of the flight screen (self.rows)

    def __init__(self):
        super().__init__(Timeline(datetime.now(timezone.utc), datetime.now(timezone.utc)), "")
        self.left, self.top, self.row_h, self.lane_h = 250, 40, 84, 26
        self.lane_rows: list[int] = []
        self.sel_lane = -1
        self.std = self.sta = None
        self.now: Optional[datetime] = None
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_timeline(None, [])

    def set_timeline(self, tl: Optional[Timeline], lane_rows: list[int], std=None, sta=None,
                     now: Optional[datetime] = None) -> None:
        self.tl = tl or Timeline(datetime.now(timezone.utc), datetime.now(timezone.utc))
        self.lane_rows, self.std, self.sta, self.now = lane_rows, std, sta, now
        n = len(self.tl.lanes)
        h = self.top + n * self.row_h + 34 if n else 0
        self.setFixedHeight(h)
        if self.parentWidget() is None or self.isVisible():
            self.setVisible(bool(n))
        self.update()

    def select_row(self, row: int) -> None:
        self.sel_lane = self.lane_rows.index(row) if row in self.lane_rows else -1
        self.update()

    def lane_at(self, y: float) -> int:
        k = int((y - self.top) // self.row_h) if y >= self.top else -1
        return k if 0 <= k < len(self.tl.lanes) else -1

    def lane_rect(self, k: int) -> QRectF:
        return QRectF(0, self.top + k * self.row_h, self.width(), self.row_h)

    def _marks(self):
        return [(t, text, col, style) for t, text, col, style in
                ((self.std, "STD", "text", Qt.PenStyle.DotLine), (self.sta, "STA", "text", Qt.PenStyle.DotLine),
                 (self.now, "NOW", "invalid", Qt.PenStyle.SolidLine))
                if t is not None and self.tl.start <= t <= self.tl.end]

    def paint_under(self, p: QPainter) -> None:
        """Selected airport row, and the NOW / STD / STA lines - under the bars, so their text stays readable."""
        if 0 <= self.sel_lane < len(self.tl.lanes):
            p.fillRect(self.lane_rect(self.sel_lane).adjusted(4, 1, -4, -1), QColor(pal("accent_soft")))
            p.fillRect(QRectF(4, self.top + self.sel_lane * self.row_h + 1, 3, self.row_h - 2), QColor(pal("accent")))
        bottom = self.top + len(self.tl.lanes) * self.row_h
        for t, _text, col, style in self._marks():
            x = self.x(t)
            p.setPen(QPen(QColor(pal(col)), 1.5, style))
            p.drawLine(int(x), self.top - 6, int(x), bottom)

    def paintEvent(self, e) -> None:  # noqa: N802 - Qt API
        super().paintEvent(e)
        if not self.tl.lanes:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont(self.font())
        f.setPointSizeF(8)
        f.setBold(True)
        p.setFont(f)
        for t, text, col, _style in self._marks():
            x = self.x(t)
            p.setPen(QColor(pal(col)))
            p.drawText(QRectF(x - 50, self.top - 24, 100, 14), Qt.AlignmentFlag.AlignCenter, f"{text} {t:%H%MZ}")
        p.end()

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt API
        k = self.lane_at(e.position().y())
        if k >= 0 and k < len(self.lane_rows):
            self.clicked.emit(self.lane_rows[k])
        super().mousePressEvent(e)


__all__ = ["FlightTimeline"]
