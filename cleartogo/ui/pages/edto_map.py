"""EDTO Map: 60-minute (IA) and 120-minute (EA) circles around airports.

Input:  IA: XDMA XDMB XDMC      (intermediate airports - 60 min circles)
        EA: XDMA XDMB XDMC      (extended airports - 120 min circles, drawn on top)

Route (operator 2026-11-18): paste the ATC flight plan (FPL). Points are placed from coordinates in the route,
the bundled airport / navaid lists and waypoints learned from EFB package flight plans; unknown points are listed and
bridged with a dashed line (edto_map/route.py). RALT airports get 120 min circles.

Radii (still air, ISA, OEI diversion speed):
  120 min - OM-A 10.5.2.3.4 Table 3 (rule OMA-10.5.2-01)
  180 min - EA circles for aircraft approved for 180 min (operator 2026-12-06, OPR-EDTO180-001): OM-A Table 3 where
            given, else the operator value in OPR-EDTO180-001 (unknown until entered - not drawn)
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
from ...edto_map.route import (RoutePoint, WaypointStore, fir_eets, fmt_eet, is_fpl, parse_fpl,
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
        self.nat: list[dict] = []  # NAT tracks: {ident, colour, points [(name, lat, lon)]} (operator 2026-12-04)
        self.nat_message = ""  # 'NATS UNAVAILABLE' when no track could be shown (operator 2026-12-04)
        self.proj: Optional[AzimuthalEquidistant] = None
        self.bounds = QRectF(-1000, -1000, 2000, 2000)
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag: Optional[QPointF] = None

    def set_nat(self, tracks: list[dict]) -> None:
        """NAT tracks to draw (empty list = none); the view is fitted to the route, circles and tracks."""
        self.nat = list(tracks or [])
        self.set_data(self.circles, self.airports, self.route)

    def set_data(self, circles: list[dict], airports: list[dict], route: Optional[list[RoutePoint]] = None) -> None:
        self.circles, self.airports, self.route = circles, airports, list(route or [])
        placed = [r for r in self.route if r.placed]
        pts = [(a["lat"], a["lon"]) for a in airports] + [(r.lat, r.lon) for r in placed]
        pts += [(la, lo) for t in self.nat for _n, la, lo in t["points"] if la is not None]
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
            self._paint_nat_message(p)
            p.end()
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
        self._paint_nat(p)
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
        self._paint_nat_message(p)
        p.end()

    def _paint_nat_message(self, p: QPainter) -> None:
        """'NATS UNAVAILABLE' banner at the top of the map - no track is drawn."""
        if not self.nat_message:
            return
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 6)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(self.nat_message) + 40
        box = QRectF((self.width() - w) / 2, 16, w, 40)
        p.setPen(QPen(QColor(pal("invalid")), 1.5))
        p.setBrush(QBrush(QColor(pal("invalid_bg"))))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(pal("invalid")))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.nat_message)

    def _paint_nat(self, p: QPainter) -> None:
        """NAT tracks: one colour per track, the track letter at both ends (operator 2026-12-04)."""
        if not self.nat:
            return
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        taken: list[QRectF] = []  # letter tags fan out sideways so close tracks stay readable
        for t in self.nat:
            col = QColor(t["colour"])
            pts = [(la, lo) for _n, la, lo in t["points"] if la is not None]
            if len(pts) < 2:
                continue
            path = QPainterPath()
            for a, b in zip(pts, pts[1:]):
                path.addPath(self._path(great_circle(a[0], a[1], b[0], b[1])))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, 2.4))
            p.drawPath(path)
            p.setBrush(QBrush(col))
            p.setPen(Qt.PenStyle.NoPen)
            for la, lo in pts:
                q = self._geo(la, lo)
                if q is not None:
                    p.drawEllipse(q, 2.6, 2.6)
            ends = [self._geo(*pts[0]), self._geo(*pts[-1])]
            if None in ends:
                continue
            west_first = ends[0].x() <= ends[1].x()
            for q, outward in ((ends[0], -1 if west_first else 1), (ends[1], 1 if west_first else -1)):
                # track letter in a coloured tag beyond each end; first free place outwards
                box = None
                for k in range(12):
                    x = q.x() + outward * (8 + 22 * k) - (18 if outward < 0 else 0)
                    cand = QRectF(x, q.y() - 8, 18, 16)
                    if not any(cand.intersects(o) for o in taken):
                        box = cand
                        break
                if box is None:
                    continue
                taken.append(box)
                p.setPen(QPen(col, 1))
                p.drawLine(q, QPointF(box.right() if outward < 0 else box.left(), box.center().y()))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col))
                p.drawRoundedRect(box, 4, 4)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, t["ident"])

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
        self.ofp_route = None  # (dep, dest, points) from the flight package OFP (Dispatch Flow)
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("EDTO Map", "IA = intermediate airports (60 min circles), EA = extended airports "
                                              "(120 / 180 min circles, drawn on top). Wheel = zoom, drag = pan, "
                                              "double-click = fit."))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("IA: XDMA XDMB XDMC\nEA: XDMA XDMB XDMC")
        self.input.setMaximumHeight(96)
        self.fpl = QPlainTextEdit()
        self.fpl.setPlaceholderText("Paste the ATC flight plan - (FPL-XY123-IS -XY10/H ... -XDMA2230 -N0470F350 "
                                    "ABCDE ... -XDMB1139 XDMC -... RALT/XDMD) - or only the route "
                                    "(ABCDE DCT FGHIJ UL123 ...). Drawn automatically.")
        self.fpl.setMaximumHeight(96)
        # redraw shortly after pasting / typing (operator 2026-11-20: "I pasted it and it doesn't draw the route")
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(700)
        self._redraw.timeout.connect(self.draw)
        self.fpl.textChanged.connect(self._redraw.start)
        self.type = QComboBox()
        self._fill_types()  # the fleet comes from the OM-A pack, never from the program
        # EA circle time: 120 min, or 180 min for the aircraft approved for it (operator 2026-12-06)
        self.ea_min = QComboBox()
        self.ea_min.addItem("EA 120 min", 120)
        self.ea_min.addItem("EA 180 min", 180)
        self.ea_min.setToolTip("Time of the EA circles. 180 min only for the aircraft approved for EDTO 180 (rule "
                               "OPR-EDTO180-001); set from the flight's EDTO airports.")
        self.ea_min.currentIndexChanged.connect(lambda _i: self.draw())
        draw = QPushButton("Draw")
        draw.setObjectName("Primary")
        draw.clicked.connect(self.draw)
        from_flight = QPushButton("EA from flight EDTO alternates")
        from_flight.setToolTip("Copy the EDTO alternates entered in Flight Assessment into an EA: line.")
        from_flight.clicked.connect(self._from_flight)
        fit = QPushButton("Fit")
        export = QPushButton("Export PNG…")
        export.clicked.connect(self._export)
        # operator 2026-12-04: the published NAT tracks on the map (FAA NMS, rule OPR-NAT-001 - information only)
        self.nat_btn = QPushButton("Show NAT tracks")
        self.nat_btn.setCheckable(True)
        self.nat_btn.setToolTip("Download the current North Atlantic tracks (FAA NMS) and draw them, one colour per "
                                "track. Information only.")
        self.nat_btn.toggled.connect(lambda on: self.show_nat() if on else self.hide_nat())
        clear_route = QPushButton("Clear route")
        clear_route.clicked.connect(lambda: (self.fpl.clear(), self.draw()))
        lay.addLayout(hbox(self.input, self.fpl))
        lay.addLayout(hbox(QLabel("Aircraft"), self.type, self.ea_min, draw, from_flight, clear_route, self.nat_btn, None, fit,
                           export))
        self.info = QLabel("")
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.nat_legend = QLabel("")
        self.nat_legend.setWordWrap(True)
        self.nat_legend.setTextFormat(Qt.TextFormat.RichText)
        self.nat_legend.hide()
        lay.addWidget(self.nat_legend)
        self.canvas = MapCanvas()
        fit.clicked.connect(self.canvas.fit)
        lay.addWidget(self.canvas, 1)

    def ea_minutes(self) -> int:
        return int(self.ea_min.currentData() or 120)

    def set_ea_minutes(self, minutes: int) -> None:
        i = self.ea_min.findData(int(minutes))
        if i >= 0 and i != self.ea_min.currentIndex():
            self.ea_min.setCurrentIndex(i)

    def radii(self, fam: str, ea_minutes: Optional[int] = None) -> dict[str, Optional[float]]:
        """IA = 60 min distance; EA = EDTO distance for ``ea_minutes`` (default: the map's EA choice)."""
        from ...engine.edto_approval import diversion_distance
        rules = self.services.repo.load_ruleset()
        r60 = rules.param(f"FCOM-{fam}-LIM-01", "edto_distance_60_nm")
        rea, _src = diversion_distance(rules, fam, int(ea_minutes or self.ea_minutes()))
        return {"IA": r60, "EA": rea}

    def set_ofp_route(self, dep: str, dest: str, points: list) -> None:
        """Route log of the flight package OFP: [(name, airway, lat, lon)] - drawn for this departure / destination."""
        self.ofp_route = (dep, dest, [tuple(p) for p in points]) if points else None

    def _package_route(self, fpl):
        """The flight's package in the packages folder (Settings > Flight packages): its OFP route log, cached."""
        key = (fpl.callsign, fpl.departure, fpl.destination)
        cache = self.__dict__.setdefault("_pkg_routes", {})
        if key not in cache:
            try:
                from ...data.package_inbox import ofp_route_for
                from .dispatch_flow import packages_folder
                folder = packages_folder(auto_only=False)
                pts = ofp_route_for(folder, *key) if folder else []
            except (OSError, ValueError):
                pts = []
            cache[key] = (fpl.departure, fpl.destination, pts) if pts else None
        return cache[key]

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
        from ..edto_suggest_dialog import family_for
        fam = family_for(self.services.repo, fpl.aircraft) if fpl.aircraft else ""
        if fam and self.type.findText(fam) >= 0:
            self.type.setCurrentText(fam)
        from ...config import data_dir
        from ...edto_map.navdata import cached
        nav = cached(data_dir() / "navdata")  # the dispatcher's Navigraph data (X-Plane 12 format), if installed
        store = WaypointStore(data_dir() / "waypoints.json")
        folder = Path.home() / "Downloads"
        store.scan_folder(folder)
        pts = resolve(fpl, lambda c: airport_position(c, self.services.repo), store, nav)
        ofp = getattr(self, "ofp_route", None)
        if not (ofp and ofp[2] and (ofp[0], ofp[1]) == (fpl.departure, fpl.destination)):
            ofp = self._package_route(fpl)
        if ofp and ofp[2] and (ofp[0], ofp[1]) == (fpl.departure, fpl.destination):
            # the real route: every point of the OFP route log at its printed position (EET from the plan)
            eets = {r.name: r.eet for r in pts if r.eet}
            ends = [r for r in pts if r.name in (fpl.departure, fpl.destination)]
            mid = [RoutePoint(n, via, lat, lon, "OFP route log", eets.get(n, "")) for n, via, lat, lon in ofp[2]]
            pts = ends[:1] + mid + ends[-1:] if len(ends) >= 2 else mid
            msg = [f"Route {fpl.callsign} {fpl.departure}-{fpl.destination}: {len(mid)} points from the OFP route log "
                   "(positions as printed in the OFP)."]
            if fpl.eet:
                firs = fir_eets(fpl, {r.name for r in pts})
                msg.append("EET from take-off shown at the route points (FPL item 18)"
                           + (f"; FIR boundaries: {', '.join(firs)}." if firs else "."))
            return pts, fpl.enroute_alternates, msg
        missing = [r.name for r in pts if not r.placed]
        placed = len(pts) - len(missing)
        if route_only:
            ends = f"{fpl.departure or '?'}-{fpl.destination or '?'}"
            msg = [f"Route only ({ends}): {placed} of {len(pts)} points placed."]
            if not (fpl.departure and fpl.destination):
                msg.append("Departure / destination unknown - write them at the start / end of the route "
                           "(XDMA ... XDMB), enter them in Dispatch Flow, or paste the whole flight plan.")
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

    def _fill_types(self) -> None:
        """Aircraft drop-down = the OM-A families on this computer (pack fleet, aircraft types, imported lists)."""
        from ...data.fleet import fleet_families
        cur = self.type.currentText()
        self.type.blockSignals(True)
        self.type.clear()
        self.type.addItems(fleet_families(self.services.repo))
        if cur and self.type.findText(cur) >= 0:
            self.type.setCurrentText(cur)
        self.type.blockSignals(False)

    def refresh(self) -> None:
        """Opening the page draws what is pasted (e.g. the route sent from Dispatch Flow 'Paste AFP')."""
        self._redraw.stop()
        self._fill_types()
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
        ea_min = self.ea_minutes()
        msgs = list(spec.errors)
        circles, airports, seen = [], [], {}
        for kind in ("IA", "EA"):
            if spec.kinds[kind] and radii[kind] is None:
                mins = ea_min if kind == "EA" else CIRCLE_TYPES[kind]
                msgs.append(f"No {mins} min distance configured for {fam}"
                            + (" (not in the OM-A - enter it in rule OPR-EDTO180-001)" if kind == "EA" and mins != 120
                               else "") + f" - {kind} circles not drawn.")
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
                  f"EA {ea_min} min = {radii['EA'] or '?'} NM ("
                  + ("OM-A 10.5.2.3.4" if ea_min == 120 else "OM-A Table 3 / OPR-EDTO180-001, operator 2026-12-06")
                  + "). Still air, ISA - planning reference only."]
        if ralt:
            legend.append("EA circles include the flight plan en-route alternates (RALT): " + " ".join(ralt) + ".")
        self.info.setText("  ".join(route_msgs + legend + msgs))
        return msgs

    def _nat_lookup(self):
        """Position of a named NAT point: Navigraph data (if installed), waypoints learned from EFB packages, navaids."""
        from ...config import data_dir
        from ...edto_map.navdata import cached
        from ...edto_map.route import navaids
        nav = cached(data_dir() / "navdata")
        store = WaypointStore(data_dir() / "waypoints.json")
        nv = navaids()

        def lookup(ident: str):
            if nav:
                c = nav.candidates(ident)
                if c:
                    return c
            if ident in store.points:
                return [tuple(store.points[ident][:2])]
            return nv.get(ident, [])
        return lookup, nav

    def show_nat(self, fetcher=None, now=None) -> list[dict]:
        """Download the published NAT tracks (OPR-NAT-001) and draw them, a different colour per track."""
        from datetime import datetime, timezone
        from html import escape
        from PySide6.QtWidgets import QApplication
        from ...engine.nat import R_NAT, parse_nat_items, track_colour, track_geometry
        rules = self.services.repo.load_ruleset()
        url = rules.param(R_NAT, "source_url", "https://nms.aim.faa.gov/datanat/nat.json")
        timeout = float(rules.param(R_NAT, "timeout_s", 15) or 15)
        if fetcher is None:
            from ...online.nat_fetch import fetch_nat
            fetcher = lambda u, t: fetch_nat(u, t)  # noqa: E731
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            fetch = fetcher(url, timeout)
        finally:
            QApplication.restoreOverrideCursor()
        tracks, notes = parse_nat_items(fetch.items)
        lookup, nav = self._nat_lookup()
        drawn, missing = [], []
        for i, t in enumerate(tracks):
            pts, miss = track_geometry(t, lookup)
            missing += [f"{t.ident}: {m}" for m in miss]
            drawn.append({"ident": t.ident, "colour": track_colour(i), "points": pts, "track": t})
        now = now or datetime.now(timezone.utc)
        # operator 2026-12-04: only tracks valid now are drawn; none -> 'NATS UNAVAILABLE' on the map, nothing drawn
        drawable = [d for d in drawn if sum(1 for _n, la, _lo in d["points"] if la is not None) >= 2
                    and d["track"].valid_from and d["track"].valid_to
                    and d["track"].valid_from <= now <= d["track"].valid_to]
        self.canvas.nat_message = "" if drawable else "NATS UNAVAILABLE"
        self.canvas.set_nat(drawable)
        rows = []
        for d in drawn:  # compact: two tracks per line
            t = d["track"]
            lv = (f"E {' '.join(map(str, t.east_levels))}" if t.east_levels else "") + \
                 ("  " if t.east_levels and t.west_levels else "") + \
                 (f"W {' '.join(map(str, t.west_levels))}" if t.west_levels else "")
            when = (f"{t.valid_from:%d %H%MZ}-{t.valid_to:%d %H%MZ}" if t.valid_from and t.valid_to else "validity ?")
            valid_now = bool(t.valid_from and t.valid_to and t.valid_from <= now <= t.valid_to)
            rows.append(f"<span style='background:{d['colour']};color:#FFFFFF;font-weight:700;padding:0 5px'>"
                        f"&nbsp;{escape(t.ident)}&nbsp;</span> {escape(' '.join(t.points))} &middot; "
                        f"{escape(t.direction.lower() or '?')} {escape(lv)} &middot; {when}"
                        + ("" if valid_now else " <i>(not valid now - not drawn)</i>"))
        host = url.split("/")[2] if "//" in url else url
        head = (f"<b>NAT tracks</b> - {len(drawn)} published, downloaded {fetch.fetched_at:%d %H%MZ} from {escape(host)}"
                f" (FAA NMS). Information only - check the current track message." if fetch.fetched_at else "")
        extra = [escape(e) for e in fetch.errors + notes]
        if missing:
            extra.append("Named point(s) not placed: " + escape(", ".join(missing)) + " - only the coordinate points "
                         "of those tracks are drawn" + ("" if nav else " (no Navigraph data installed)") + ".")
        if not drawn and not fetch.errors:
            extra.append("No NAT track in the current message.")
        cells = "".join(f"<td style='padding:1px 14px 1px 0'>{r}</td>" + ("</tr><tr>" if i % 2 else "")
                        for i, r in enumerate(rows))
        table = f"<table cellspacing='0'><tr>{cells}</tr></table>" if rows else ""
        self.nat_legend.setText(head + table + ("<br>" if extra and not table else "") + "<br>".join(extra))
        self.nat_legend.show()
        self.nat_btn.blockSignals(True)
        self.nat_btn.setChecked(True)  # stays pressed while the tracks (or 'NATS UNAVAILABLE') are shown
        self.nat_btn.blockSignals(False)
        if hasattr(self.main, "status"):
            self.main.status(f"NAT tracks: {len(drawn)} drawn" + (f", {len(fetch.errors)} problem(s)" if fetch.errors
                                                                  else "") + ".")
        return drawable

    def hide_nat(self) -> None:
        self.canvas.nat_message = ""
        self.canvas.set_nat([])
        self.nat_legend.hide()

    def _from_flight(self) -> None:
        fa = self.main.page("Flight Assessment")
        codes = [c for c, _ in fa._edto_alternates()] if fa else []
        if fa and fa.aircraft.currentText().strip():
            from ..edto_suggest_dialog import family_for
            fam = family_for(self.services.repo, fa.aircraft.currentText().strip().upper())
            if fam and self.type.findText(fam) >= 0:
                self.type.setCurrentText(fam)
        lines = [ln for ln in self.input.toPlainText().splitlines() if not ln.strip().upper().startswith("EA")]
        lines.append("EA: " + " ".join(codes))
        self.input.setPlainText("\n".join(ln for ln in lines if ln.strip()))
        self.draw()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export map", "edto_map.png", "PNG (*.png)")
        if path:
            self.canvas.grab().save(path)
            self.main.status(f"Map exported to {Path(path).name}")
