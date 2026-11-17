"""EDTO Map: 60-minute (IA) and 120-minute (EA) circles around airports.

Input:  IA: LLBG LGAV EDDB      (intermediate airports - 60 min circles)
        EA: LLBG LGAV EDDB      (extended airports - 120 min circles, drawn on top)

Radii (still air, ISA, OEI diversion speed):
  120 min - OM-A 10.5.2.3.4 Table 3 (rule OMA-10.5.2-01)
   60 min - FCOM maximum diversion distance table at the OM-A reference weight/speed (rules FCOM-<type>-LIM-01)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...data.geodata import airport_position, coastlines
from ...edto_map.geo import AzimuthalEquidistant, CIRCLE_TYPES, centre_of, circle, parse_spec
from ...palette import c as pal
from ..widgets import hbox, page_header

def _style(kind: str) -> dict:
    """Circle style in the current theme: IA (60 min) dashed, EA (120 min) solid; light translucent fill."""
    pen = QColor(pal("map_ia" if kind == "IA" else "map_ea"))
    fill = QColor(pen)
    fill.setAlpha(28 if kind == "IA" else 32)
    return {"pen": pen, "fill": fill, "dash": kind == "IA"}


class MapCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 300)
        self.circles: list[dict] = []  # {kind, icao, lat, lon, radius_nm}
        self.airports: list[dict] = []  # {icao, lat, lon}
        self.proj: Optional[AzimuthalEquidistant] = None
        self.bounds = QRectF(-1000, -1000, 2000, 2000)
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag: Optional[QPointF] = None

    def set_data(self, circles: list[dict], airports: list[dict]) -> None:
        self.circles, self.airports = circles, airports
        pts = [(a["lat"], a["lon"]) for a in airports]
        self.proj = AzimuthalEquidistant(*centre_of(pts)) if pts else None
        xs, ys = [], []
        if self.proj:
            for c in circles:
                for lat, lon in circle(c["lat"], c["lon"], c["radius_nm"], 72):
                    p = self.proj.project(lat, lon)
                    if p:
                        xs.append(p[0])
                        ys.append(p[1])
            for a in airports:
                p = self.proj.project(a["lat"], a["lon"])
                xs.append(p[0])
                ys.append(p[1])
        if xs:
            pad = 150.0
            self.bounds = QRectF(min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad,
                                 max(ys) - min(ys) + 2 * pad)
        self.fit()

    def fit(self) -> None:
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()

    # ---------------------------------------------------------------- transform

    def _scale(self) -> float:
        b = self.bounds
        return min(self.width() / max(b.width(), 1), self.height() / max(b.height(), 1)) * self.zoom

    def _to_screen(self, x: float, y: float) -> QPointF:
        s = self._scale()
        c = self.bounds.center()
        return QPointF(self.width() / 2 + (x - c.x()) * s + self.pan.x(),
                       self.height() / 2 - (y - c.y()) * s + self.pan.y())

    def _geo(self, lat: float, lon: float) -> Optional[QPointF]:
        p = self.proj.project(lat, lon) if self.proj else None
        return self._to_screen(*p) if p else None

    def _path(self, pts: list[tuple[float, float]], closed: bool = False) -> QPainterPath:
        path = QPainterPath()
        pen_down = False
        for lat, lon in pts:
            q = self._geo(lat, lon)
            if q is None:
                pen_down = False
                continue
            if pen_down:
                path.lineTo(q)
            else:
                path.moveTo(q)
                pen_down = True
        if closed:
            path.closeSubpath()
        return path

    # ---------------------------------------------------------------- painting

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(pal("map_bg")))
        if not self.proj:
            p.setPen(QColor(pal("muted")))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "Enter IA: / EA: lines with ICAO codes and press Draw")
            return
        # graticule
        p.setPen(QPen(QColor(pal("map_grid")), 1))
        for lat in range(-80, 81, 10):
            p.drawPath(self._path([(lat, lon) for lon in range(-180, 181, 2)]))
        for lon in range(-180, 180, 10):
            p.drawPath(self._path([(lat, lon) for lat in range(-80, 81, 2)]))
        # coastlines
        p.setPen(QPen(QColor(pal("map_coast")), 1))
        for line in coastlines():
            p.drawPath(self._path([(lat, lon) for lon, lat in line]))
        # circles: IA first, EA on top
        for kind in ("IA", "EA"):
            st = _style(kind)
            pen = QPen(st["pen"], 2)
            if st["dash"]:
                pen.setStyle(Qt.PenStyle.DashLine)
            for c in (c for c in self.circles if c["kind"] == kind):
                path = self._path(circle(c["lat"], c["lon"], c["radius_nm"]), closed=True)
                p.setPen(pen)
                p.setBrush(QBrush(st["fill"]))
                p.drawPath(path)
        # airports
        p.setBrush(QBrush(QColor(pal("map_marker"))))
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        for a in self.airports:
            q = self._geo(a["lat"], a["lon"])
            if q is None:
                continue
            p.setPen(QPen(QColor(pal("map_bg")), 1))
            p.drawEllipse(q, 4, 4)
            p.setPen(QColor(pal("map_label")))
            p.drawText(q + QPointF(7, -6), a["icao"])
        # scale bar (500 NM)
        s = self._scale()
        bar = 500 * s
        if 30 < bar < self.width() - 40:
            y = self.height() - 22
            p.setPen(QPen(QColor(pal("map_route")), 2))
            p.drawLine(QPointF(16, y), QPointF(16 + bar, y))
            p.drawText(QPointF(16, y - 6), "500 NM")
        p.end()

    # ---------------------------------------------------------------- interaction

    def wheelEvent(self, e) -> None:  # noqa: N802 - Qt API
        factor = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        pos = e.position()
        centre = QPointF(self.width() / 2, self.height() / 2)
        self.pan = (self.pan - (pos - centre)) * factor + (pos - centre)
        self.zoom *= factor
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt API
        self._drag = e.position()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802 - Qt API
        if self._drag is not None:
            self.pan += e.position() - self._drag
            self._drag = e.position()
            self.update()

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802 - Qt API
        self._drag = None

    def mouseDoubleClickEvent(self, _e) -> None:  # noqa: N802 - Qt API
        self.fit()


class EdtoMapPage(QWidget):
    def on_theme(self) -> None:
        self.canvas.update()

    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("EDTO Map", "IA = intermediate airports (60 min circles), EA = extended airports "
                                              "(120 min circles, drawn on top). Wheel = zoom, drag = pan, "
                                              "double-click = fit."))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("IA: LLBG LGAV EDDB\nEA: LLBG LGAV EDDB")
        self.input.setMaximumHeight(80)
        self.type = QComboBox()
        self.type.addItems(["A320", "A330"])
        draw = QPushButton("Draw")
        draw.setObjectName("Primary")
        draw.clicked.connect(self.draw)
        from_flight = QPushButton("EA from flight EDTO alternates")
        from_flight.setToolTip("Copy the EDTO alternates entered in Flight Assessment into an EA: line.")
        from_flight.clicked.connect(self._from_flight)
        fit = QPushButton("Fit")
        export = QPushButton("Export PNG…")
        export.clicked.connect(self._export)
        lay.addWidget(self.input)
        lay.addLayout(hbox(QLabel("Aircraft"), self.type, draw, from_flight, None, fit, export))
        self.info = QLabel("")
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.canvas = MapCanvas()
        fit.clicked.connect(self.canvas.fit)
        lay.addWidget(self.canvas, 1)

    def radii(self, fam: str) -> dict[str, Optional[float]]:
        rules = self.services.repo.load_ruleset()
        r60 = rules.param(f"FCOM-{fam}-LIM-01", "edto_distance_60_nm")
        r120 = ((rules.param("OMA-10.5.2-01", "max_diversion_distance_nm") or {}).get(fam) or {}).get("120")
        return {"IA": r60, "EA": r120}

    def draw(self) -> list[str]:
        spec = parse_spec(self.input.toPlainText())
        fam = self.type.currentText()
        radii = self.radii(fam)
        msgs = list(spec.errors)
        circles, airports, seen = [], [], {}
        for kind in ("IA", "EA"):
            if spec.kinds[kind] and radii[kind] is None:
                msgs.append(f"No {CIRCLE_TYPES[kind]} min distance configured for {fam} - {kind} circles not drawn.")
                continue
            for icao in spec.kinds[kind]:
                pos = seen.get(icao) or airport_position(icao, self.services.repo)
                if pos is None:
                    msgs.append(f"{icao}: coordinates unknown - not drawn (enter latitude/longitude in the airport "
                                "database).")
                    continue
                if icao not in seen:
                    seen[icao] = pos
                    airports.append({"icao": icao, "lat": pos[0], "lon": pos[1]})
                circles.append({"kind": kind, "icao": icao, "lat": pos[0], "lon": pos[1], "radius_nm": radii[kind]})
        self.canvas.set_data(circles, airports)
        legend = [f"{fam}: IA 60 min = {radii['IA'] or '?'} NM (FCOM, OM-A reference weight/speed); "
                  f"EA 120 min = {radii['EA'] or '?'} NM (OM-A 10.5.2.3.4). Still air, ISA - planning reference only."]
        self.info.setText("  ".join(legend + msgs))
        return msgs

    def _from_flight(self) -> None:
        fa = self.main.page("Flight Assessment")
        codes = [c for c, _ in fa._edto_alternates()] if fa else []
        if fa and fa.aircraft.currentText().upper() in ("A320", "A330"):
            self.type.setCurrentText(fa.aircraft.currentText().upper())
        lines = [ln for ln in self.input.toPlainText().splitlines() if not ln.strip().upper().startswith("EA")]
        lines.append("EA: " + " ".join(codes))
        self.input.setPlainText("\n".join(ln for ln in lines if ln.strip()))
        self.draw()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export map", "edto_map.png", "PNG (*.png)")
        if path:
            self.canvas.grab().save(path)
            self.main.status(f"Map exported to {Path(path).name}")
