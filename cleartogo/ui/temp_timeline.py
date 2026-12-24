"""Temperature timeline at the destination (fuel tankering, operator 2026-12-20).

Draws the hourly model forecast (line), the METAR temperature (dot), the TAF max / min (triangles), the landing time
(vertical line, OAT label) and the tankering limits of the OM-A rule (dashed lines). Display only.
Mouse over the chart: the model temperature at that time (operator 2026-12-25), straight line between the hourly
forecast values, as the line is drawn.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..palette import c as pal


class TempTimeline(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.result = None
        self.hover_x: Optional[float] = None
        self._geo = None            # (area, t0, t1) of the last paint, for the mouse
        self.setMouseTracking(True)

    def set_result(self, result) -> None:
        self.result = result
        self.update()

    def mouseMoveEvent(self, e):  # noqa: N802
        self.hover_x = e.position().x()
        self.update()

    def leaveEvent(self, _e):  # noqa: N802
        self.hover_x = None
        self.update()

    def value_at(self, t: datetime) -> Optional[float]:
        """Model temperature at t: between two hourly values on the straight line; None outside the forecast."""
        s = sorted(self.result.series) if self.result is not None else []
        for (ta, va), (tb, vb) in zip(s, s[1:]):
            if ta <= t <= tb:
                f = (t - ta).total_seconds() / max(1.0, (tb - ta).total_seconds())
                return va + (vb - va) * f
        return s[0][1] if len(s) == 1 and s[0][0] == t else None

    def hover_text(self) -> Optional[str]:
        """'0915Z  7.4 °C (model)' under the mouse, None when the mouse is not over the chart."""
        if self.hover_x is None or self._geo is None:
            return None
        area, t0, t1 = self._geo
        if not area.left() <= self.hover_x <= area.right():
            return None
        t = t0 + (t1 - t0) * ((self.hover_x - area.left()) / area.width())
        v = self.value_at(t)
        return f"{t:%H%MZ}  " + (f"{v:.1f} °C (model)" if v is not None else "no forecast")

    def _span(self) -> Optional[tuple[datetime, datetime]]:
        r = self.result
        if r is None:
            return None
        times = [t for t, _v in r.series] + [p.time for p in r.points]
        if r.landing_time:
            times.append(r.landing_time)
            # around landing: 12 h before to 6 h after, trimmed to the data
            lo, hi = r.landing_time - timedelta(hours=12), r.landing_time + timedelta(hours=6)
            inside = [t for t in times if lo <= t <= hi]
            times = inside or [r.landing_time]
            times += [r.landing_time - timedelta(hours=3), r.landing_time + timedelta(hours=2)]
        if not times:
            return None
        return min(times), max(times)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        text, muted, border = QColor(pal("text")), QColor(pal("muted")), QColor(pal("border"))
        span = self._span()
        r = self.result
        if span is None:
            p.setPen(muted)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "No temperature data yet - download the forecast or enter the landing OAT.")
            return
        t0, t1 = span
        if t1 <= t0:
            t1 = t0 + timedelta(hours=1)
        series = [(t, v) for t, v in r.series if t0 <= t <= t1]
        pts = [x for x in r.points if t0 <= x.time <= t1]
        vals = [v for _t, v in series] + [x.temp_c for x in pts] + [v for v in r.limits if v is not None]
        if r.oat_c is not None:
            vals.append(r.oat_c)
        vmin, vmax = (min(vals), max(vals)) if vals else (0.0, 15.0)
        vmin, vmax = vmin - 2, vmax + 2
        L, R, T, B = 44, 14, 14, 26
        area = QRectF(L, T, max(10, self.width() - L - R), max(10, self.height() - T - B))

        def x(t):
            return area.left() + area.width() * (t - t0).total_seconds() / (t1 - t0).total_seconds()

        def y(v):
            return area.bottom() - area.height() * (v - vmin) / (vmax - vmin)
        self._geo = (area, t0, t1)
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        p.setFont(f)
        # frame, temperature grid
        p.setPen(QPen(border, 1))
        p.drawRect(area)
        step = 5 if vmax - vmin > 12 else 2
        v = (int(vmin) // step) * step
        while v <= vmax:
            if v >= vmin:
                p.setPen(QPen(border, 1, Qt.PenStyle.DotLine))
                p.drawLine(QPointF(area.left(), y(v)), QPointF(area.right(), y(v)))
                p.setPen(muted)
                p.drawText(QRectF(0, y(v) - 8, L - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           f"{v}°")
            v += step
        # hour labels
        hours = max(1, int((t1 - t0).total_seconds() // 3600))
        every = 1 if hours <= 8 else 3 if hours <= 24 else 6
        h = t0.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while h <= t1:
            if h.hour % every == 0:
                p.setPen(muted)
                p.drawText(QRectF(x(h) - 22, area.bottom() + 4, 44, 16), Qt.AlignmentFlag.AlignCenter,
                           f"{h:%H}Z")
            h += timedelta(hours=1)
        # limits
        for lim, key, label in ((r.limits[0], "cond", "not recommended"), (r.limits[1], "invalid", "not permitted")):
            if lim is None or not vmin <= lim <= vmax:
                continue
            col = QColor(pal(key))
            p.setPen(QPen(col, 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(area.left(), y(lim)), QPointF(area.right(), y(lim)))
            p.drawText(QRectF(area.left() + 4, y(lim) - 15, 260, 14), Qt.AlignmentFlag.AlignLeft,
                       f"{lim:g}° {label} at or below" if key == "cond" else f"below {lim:g}° {label}")
        # model line
        if len(series) > 1:
            path = QPainterPath(QPointF(x(series[0][0]), y(series[0][1])))
            for t, v in series[1:]:
                path.lineTo(QPointF(x(t), y(v)))
            p.setPen(QPen(QColor(pal("accent")), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        # METAR / TAF points
        for pt in pts:
            cx, cy = x(pt.time), y(pt.temp_c)
            p.setPen(QPen(text, 1))
            if pt.source == "METAR":
                p.setBrush(QColor(pal("text")))
                p.drawEllipse(QPointF(cx, cy), 4, 4)
                tag = f"METAR {pt.temp_c:g}°"
            else:
                up = pt.source == "TAF max"
                d = -6 if up else 6
                p.setBrush(QColor(pal("muted")))
                p.drawPolygon(QPolygonF([QPointF(cx, cy + d), QPointF(cx - 5, cy - d * 0.6),
                                         QPointF(cx + 5, cy - d * 0.6)]))
                tag = f"{'TX' if up else 'TN'} {pt.temp_c:g}°"
            p.setPen(text)
            p.drawText(QRectF(cx + 6, cy - 16, 90, 14), Qt.AlignmentFlag.AlignLeft, tag)
        # landing
        if r.landing_time and t0 <= r.landing_time <= t1:
            lx = x(r.landing_time)
            p.setPen(QPen(text, 1.5))
            p.drawLine(QPointF(lx, area.top()), QPointF(lx, area.bottom()))
            label = f"Landing {r.landing_time:%H%MZ}"
            if r.oat_c is not None:
                p.setBrush(QColor(pal("text")))
                p.drawEllipse(QPointF(lx, y(r.oat_c)), 5, 5)
                label += f"  {r.oat_c:g} °C"
            right = lx + 170 > area.right()
            box = QRectF(lx - 176 if right else lx + 6, area.top() + 2, 170, 16)
            p.drawText(box, (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter, label)
        # mouse: the temperature at that time
        tip = self.hover_text()
        if tip:
            hx = self.hover_x
            t = t0 + (t1 - t0) * ((hx - area.left()) / area.width())
            v = self.value_at(t)
            p.setPen(QPen(muted, 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(hx, area.top()), QPointF(hx, area.bottom()))
            if v is not None:
                p.setPen(QPen(QColor(pal("accent")), 2))
                p.setBrush(QColor(pal("panel")))
                p.drawEllipse(QPointF(hx, y(v)), 4.5, 4.5)
            w = p.fontMetrics().horizontalAdvance(tip) + 16
            bx = hx + 10 if hx + 10 + w <= area.right() else hx - 10 - w
            by = (y(v) if v is not None else area.center().y()) - 30
            by = min(max(by, area.top() + 20), area.bottom() - 24)
            rect = QRectF(bx, by, w, 22)
            p.setPen(QPen(border, 1))
            p.setBrush(QColor(pal("panel")))
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(text)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, tip)
        p.end()
