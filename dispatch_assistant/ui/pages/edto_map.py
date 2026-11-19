"""EDTO Map: 60-minute (IA) and 120-minute (EA) circles around airports.

Input:  IA: LLBG LGAV EDDB      (intermediate airports - 60 min circles)
        EA: LLBG LGAV EDDB      (extended airports - 120 min circles, drawn on top)

Route (operator 2026-11-18): paste the ATC flight plan (FPL). Points are placed from coordinates in the route,
the bundled airport / navaid lists and waypoints learned from EFB package flight plans; unknown points are listed and
bridged with a dashed line (edto_map/route.py). RALT airports get 120 min circles.

Radii (still air, ISA, OEI diversion speed):
  120 min - OM-A 10.5.2.3.4 Table 3 (rule OMA-10.5.2-01)
   60 min - FCOM maximum diversion distance table at the OM-A reference weight/speed (rules FCOM-<type>-LIM-01)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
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
from ...edto_map.geo import AzimuthalEquidistant, CIRCLE_TYPES, centre_of, circle, great_circle, parse_spec
from ...edto_map.route import (RoutePoint, WaypointStore, aircraft_family, fir_eets, fmt_eet, is_fpl, parse_fpl,
                               parse_route_only, resolve)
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
        self.route: list[RoutePoint] = []  # flight route (FPL), placed and unplaced points
        self.proj: Optional[AzimuthalEquidistant] = None
        self.bounds = QRectF(-1000, -1000, 2000, 2000)
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag: Optional[QPointF] = None

    def set_data(self, circles: list[dict], airports: list[dict], route: Optional[list[RoutePoint]] = None) -> None:
        self.circles, self.airports, self.route = circles, airports, list(route or [])
        placed = [r for r in self.route if r.placed]
        pts = [(a["lat"], a["lon"]) for a in airports] + [(r.lat, r.lon) for r in placed]
        self.proj = AzimuthalEquidistant(*centre_of(pts)) if pts else None
        xs, ys = [], []
        if self.proj:
            for c in circles:
                for lat, lon in circle(c["lat"], c["lon"], c["radius_nm"], 72):
                    p = self.proj.project(lat, lon)
                    if p:
                        xs.append(p[0])
                        ys.append(p[1])
            for lat, lon in pts:
                p = self.proj.project(lat, lon)
                if p:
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
                       "Paste the flight plan (FPL) or enter IA: / EA: lines, then press Draw")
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
        self._paint_route(p)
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

    def _paint_route(self, p: QPainter) -> None:
        """Great-circle legs between placed points; dashed where unknown points are bridged."""
        placed = [(i, r) for i, r in enumerate(self.route) if r.placed]
        if len(placed) < 2:
            return
        col = QColor(pal("map_route"))
        solid, dashed = QPen(col, 2.2), QPen(col, 1.6, Qt.PenStyle.DashLine)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for (i, a), (j, b) in zip(placed, placed[1:]):
            p.setPen(solid if j == i + 1 else dashed)
            p.drawPath(self._path(great_circle(a.lat, a.lon, b.lat, b.lon)))
        # waypoints: clear markers and readable names (operator 2026-11-18: "bigger, I can barely see them")
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() + 0.5)
        f.setWeight(QFont.Weight.DemiBold)
        names = {a["icao"] for a in self.airports}
        halo = QPen(QColor(pal("map_bg")), 3.5)
        halo.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        # labels must not overlap each other or the airport labels: try four positions around the marker; if none
        # is free the marker is drawn without its name (zoom in to see it)
        taken = [QRectF(q.x() - 6, q.y() - 22, 60, 26) for a in self.airports
                 if (q := self._geo(a["lat"], a["lon"])) is not None]
        marks = []
        for _, r in placed:
            q = self._geo(r.lat, r.lon)
            if q is None or r.name in names:
                continue
            marks.append(q)
            p.setPen(QPen(col, 1.8))
            p.setBrush(QBrush(QColor(pal("map_bg"))))
            p.drawRect(QRectF(q.x() - 4.5, q.y() - 4.5, 9, 9))
            for dx, dy in ((8, 15), (8, -7), (-8, 15), (-8, -7)):
                text = QPainterPath()
                text.addText(QPointF(0, 0), f, r.name + (f"  {fmt_eet(r.eet)}" if r.eet else ""))
                w = text.boundingRect().width()
                origin = q + QPointF(dx if dx > 0 else dx - w, dy)
                text.translate(origin)
                box = text.boundingRect().adjusted(-3, -3, 3, 3)
                if not any(box.intersects(t) for t in taken) and not any(
                        box.contains(m) for m in marks[:-1]):
                    taken.append(box)
                    p.strokePath(text, halo)  # outline in the map colour so the name stands out from lines and coasts
                    p.fillPath(text, QBrush(QColor(pal("map_label"))))
                    break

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
        self.input.setMaximumHeight(96)
        self.fpl = QPlainTextEdit()
        self.fpl.setPlaceholderText("Paste the ATC flight plan - (FPL-ISR971-IS -A332/H ... -LLBG2230 -N0459F340 "
                                    "DAFNA ... -KJFK1139 KBOS -... RALT/BIKF CYYT) - or only the route "
                                    "(SUVAS DCT TEZAK N128 ...). Drawn automatically.")
        self.fpl.setMaximumHeight(96)
        # redraw shortly after pasting / typing (operator 2026-11-20: "I pasted it and it doesn't draw the route")
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(700)
        self._redraw.timeout.connect(self.draw)
        self.fpl.textChanged.connect(self._redraw.start)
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
        clear_route = QPushButton("Clear route")
        clear_route.clicked.connect(lambda: (self.fpl.clear(), self.draw()))
        lay.addLayout(hbox(self.input, self.fpl))
        lay.addLayout(hbox(QLabel("Aircraft"), self.type, draw, from_flight, clear_route, None, fit, export))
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

    def _route(self) -> tuple[list[RoutePoint], list[str], list[str]]:
        """Route points from the pasted FPL, extra EA airports (RALT) and messages."""
        text = self.fpl.toPlainText().strip()
        if not text:
            return [], [], []
        route_only = not is_fpl(text)
        if route_only:
            dep, dest = self._flight_ends()
            fpl = parse_route_only(text, dep, dest)
        else:
            fpl = parse_fpl(text)
        if fpl.errors:
            return [], [], fpl.errors
        fam = aircraft_family(fpl.aircraft)
        if fam:
            self.type.setCurrentText(fam)
        from ...config import data_dir
        from ...edto_map.navdata import cached
        nav = cached(data_dir() / "navdata")  # the dispatcher's Navigraph data (X-Plane 12 format), if installed
        store = WaypointStore(data_dir() / "waypoints.json")
        folder = Path.home() / "Downloads"
        store.scan_folder(folder)
        pts = resolve(fpl, lambda c: airport_position(c, self.services.repo), store, nav)
        missing = [r.name for r in pts if not r.placed]
        placed = len(pts) - len(missing)
        if route_only:
            ends = f"{fpl.departure or '?'}-{fpl.destination or '?'}"
            msg = [f"Route only ({ends}): {placed} of {len(pts)} points placed."]
            if not (fpl.departure and fpl.destination):
                msg.append("Departure / destination unknown - write them at the start / end of the route "
                           "(LLBG ... KJFK), enter them in Dispatch Flow, or paste the whole flight plan.")
        else:
            msg = [f"Route {fpl.callsign} {fpl.departure}-{fpl.destination} ({fpl.aircraft}): {placed} of {len(pts)} "
                   "points placed."]
        msg.append(f"Navigation data: {nav.label()}." if nav else
                   "No navigation database installed (data/navdata) - named waypoints only from EFB packages.")
        if missing:
            msg.append("Not placed (no position known): " + ", ".join(missing) + ". Bridged with a dashed line. "
                       f"Positions come from coordinates in the route, the airport / navaid lists and "
                       f"{len(store.points)} waypoints learned from EFB packages in {folder}.")
        if not nav:
            msg.append("Airways drawn straight between their entry and exit points.")
        if fpl.eet:
            firs = fir_eets(fpl, {r.name for r in pts})
            msg.append("EET from take-off shown at the route points (FPL item 18)"
                       + (f"; FIR boundaries: {', '.join(firs)}." if firs else "."))
        return pts, fpl.enroute_alternates, msg

    def _flight_ends(self) -> tuple[str, str]:
        """Departure / destination of the flight open in Dispatch Flow (for a route pasted without the FPL)."""
        flow = self.main.page("Dispatch Flow") if hasattr(self.main, "page") else None
        if flow is None or not hasattr(flow, "dep"):
            return "", ""
        return flow.dep.text().strip().upper(), flow.dest.text().strip().upper()

    def refresh(self) -> None:
        """Opening the page draws what is pasted (e.g. the route sent from Dispatch Flow 'Paste AFP')."""
        self._redraw.stop()
        if self.fpl.toPlainText().strip() or self.input.toPlainText().strip():
            self.draw()

    def draw(self) -> list[str]:
        self._redraw.stop()
        route, ralt, route_msgs = self._route()
        spec = parse_spec(self.input.toPlainText())
        for icao in ralt:  # en-route alternates from the flight plan -> 120 min circles
            if icao not in spec.kinds["EA"]:
                spec.kinds["EA"].append(icao)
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
        for r in (route[:1] + route[-1:]) if route else []:  # departure / destination markers
            if r.placed and r.name not in seen:
                seen[r.name] = (r.lat, r.lon)
                airports.append({"icao": r.name, "lat": r.lat, "lon": r.lon})
        self.canvas.set_data(circles, airports, route)
        legend = [f"{fam}: IA 60 min = {radii['IA'] or '?'} NM (FCOM, OM-A reference weight/speed); "
                  f"EA 120 min = {radii['EA'] or '?'} NM (OM-A 10.5.2.3.4). Still air, ISA - planning reference only."]
        if ralt:
            legend.append("EA circles include the flight plan en-route alternates (RALT): " + " ".join(ralt) + ".")
        self.info.setText("  ".join(route_msgs + legend + msgs))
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
