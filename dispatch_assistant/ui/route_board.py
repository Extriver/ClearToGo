"""Route board widgets for the Dispatch Flow (redesign concept B "Clean Light", operator 2026-12-04).

The flight is shown as a table of its airports in route order (role, airport, approach, required, forecast, status,
chart); the selected airport opens below with gauges (forecast against required) and the minima calculation.
Display only - no operational logic here.
"""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from ..core.enums import AirportRole, Status
from ..palette import c as pal
from ..palette import status_bg, status_color

ROLE_TITLE = {"DEP": "DEPARTURE", "T/O ALTN": "T/O ALTERNATE", "EDTO": "EDTO 120", "60 MIN": "EN-ROUTE 60",
              "DEST": "DESTINATION", "ALTN": "ALTERNATE"}
ROLE_LONG = {"DEP": "departure", "T/O ALTN": "take-off alternate", "EDTO": "EDTO en-route alternate",
             "60 MIN": "60-min en-route airport (not EDTO)", "DEST": "destination", "ALTN": "destination alternate"}
CHIP = {Status.VALID: "SUITABLE", Status.CONDITIONAL: "SUITABLE · CHECK", Status.INVALID: "NOT SUITABLE",
        Status.UNKNOWN: "INSUFFICIENT DATA"}
_ORDER = {AirportRole.DEPARTURE: 0, AirportRole.TAKEOFF_ALTERNATE: 1, AirportRole.EDTO_ALTERNATE: 2,
          AirportRole.ENROUTE_ALTERNATE: 2, AirportRole.DESTINATION: 3, AirportRole.DESTINATION_ALTERNATE: 4}


def route_order(rows: list) -> list:
    """Rows in the order they are met along the route: departure, en-route by window start, destination,
    alternates."""
    def key(r):
        a = r.assessment
        role = a.role if a else None
        start = a.window_start.timestamp() if a and a.window_start else 0
        return (_ORDER.get(role, 9), start)
    return sorted(rows, key=key)


def verdict(rows: list) -> tuple[str, Status, str]:
    """(headline, status, counts) for the whole flight."""
    bad = [r for r in rows if r.status == Status.INVALID]
    unk = [r for r in rows if r.status == Status.UNKNOWN]
    ok = len(rows) - len(bad) - len(unk)
    counts = " · ".join(x for x in (f"{ok} suitable", f"{len(unk)} insufficient data" if unk else "",
                                          f"{len(bad)} not suitable" if bad else "") if x)
    edto = [r for r in rows if r.role == "EDTO"]
    if edto:
        if any(r.status == Status.INVALID for r in edto):
            return "EDTO: NO-GO", Status.INVALID, counts
        if any(r.status == Status.UNKNOWN for r in edto):
            return "EDTO: CANNOT BE CONFIRMED", Status.UNKNOWN, counts
        return "EDTO: GO", Status.VALID, counts
    if bad:
        return "NOT ALL SUITABLE", Status.INVALID, counts
    if unk:
        return "CANNOT BE CONFIRMED", Status.UNKNOWN, counts
    return "ALL SUITABLE", Status.VALID, counts


def short_minima(text: str) -> str:
    """'600 ft / VIS 2405 m (USA table)' -> '600 ft / VIS 2405 m'."""
    return re.sub(r"\s*\(.*\)\s*$", "", text or "") or "-"


def card_values(row) -> tuple[str, str]:
    """Compact (required, forecast) for a card: '400 ft · R1350' / '1609 m · 400 ft'."""
    a = row.assessment
    if row.role == "DEP":
        m = re.search(r"(\d+)\s*m", row.final_minima or "")
        req = f"RVR {m.group(1)}" if m else "-"
    else:
        pm = (a.flags.get("planning_min") if a else None) or {}
        if pm:
            v = f"{'R' if pm.get('vis_kind') == 'RVR' else ''}{pm['vis_m']}"
            req = f"{pm['ceiling_ft']} ft · {v}" if pm.get("ceiling_ft") else v
        else:
            req = "-"
    fw = ((a.flags.get("forecast_worst") if a else None) or {}).get("all")
    if fw:
        vis = "10 km+" if fw[0] and fw[0] >= 9999 else (f"{fw[0]} m" if fw[0] else "-")
        cig = "no ceiling" if fw[1] is None else f"{fw[1]} ft"
        fc = f"{vis} · {cig}"
    else:
        fc = "no TAF" if a and not a.taf_raw.strip() else "-"
    return req, fc


def short_forecast(text: str) -> str:
    """'vis 1609 m, ceiling 400 ft' -> '1609 m / 400 ft'."""
    m = re.match(r"vis (.+?), ceiling (.+)$", text or "")
    return f"{m.group(1)} / {m.group(2)}" if m else (text or "-")


class Chip(QLabel):
    def __init__(self, status: Status = Status.UNKNOWN, text: str = ""):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(20)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set(status, text)

    def set(self, status: Status, text: str = "") -> None:
        self.status = status
        self.setText(text or CHIP.get(status, str(status)))
        self.restyle()

    def restyle(self) -> None:
        self.setStyleSheet(f"background:{status_bg(self.status)}; color:{status_color(self.status)}; font-size:8pt;"
                           "font-weight:600; padding:0 10px; border-radius:10px;")


# route table columns: (title, width; 0 = stretch)
COLUMNS = [("Role", 104), ("Airport", 64), ("Approach / window", 0), ("Required", 118), ("Forecast", 118),
           ("Status", 128), ("", 62)]


def _cell(lay: QHBoxLayout, w: QWidget, width: int) -> None:
    if width:
        w.setFixedWidth(width)
        lay.addWidget(w)
    else:
        w.setMinimumWidth(120)
        lay.addWidget(w, 1)


class RouteHeader(QFrame):
    """Column titles of the route table."""

    def __init__(self):
        super().__init__()
        self.setObjectName("RouteHead")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)
        for title, width in COLUMNS:
            lab = QLabel(title)
            lab.setObjectName("ColHead")
            _cell(lay, lab, width)


class AirportCard(QFrame):
    """One airport of the route as a table line: role, ICAO, approach and window, required, forecast, verdict and a
    Chart button. Click to select."""

    clicked = Signal(int)
    chart = Signal(int)

    def __init__(self, index: int, row, last: bool = False):
        super().__init__()
        self.index, self.row, self.selected, self.last = index, row, False, last
        self.setObjectName("StopCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 7, 16, 7)
        lay.setSpacing(10)
        role = QLabel(ROLE_TITLE.get(row.role, row.role).title().replace("Edto", "EDTO").replace("T/O", "T/O"))
        role.setObjectName("StopRole")
        icao = QLabel(row.icao)
        icao.setObjectName("StopIcao")
        ap = QWidget()
        av = QVBoxLayout(ap)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(0)
        a1 = QLabel("Take-off" if row.role == "DEP" else (row.approach or "-"))
        a1.setToolTip(a1.text())
        win = QLabel(row.window)
        win.setObjectName("StopWin")
        av.addWidget(a1)
        av.addWidget(win)
        req, fc = card_values(row)
        req_l, fc_l = QLabel(("T/O " if row.role == "DEP" else "") + req), QLabel(fc)
        for v in (req_l, fc_l):
            v.setObjectName("StopValue")
        req_l.setToolTip("Required (planning) minimum" + (f": {row.final_minima}" if row.final_minima else ""))
        fc_l.setToolTip("Worst forecast in the window")
        chip_box = QWidget()
        ch = QHBoxLayout(chip_box)
        ch.setContentsMargins(0, 0, 0, 0)
        self.chip = Chip(row.status)
        ch.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        ch.addStretch(1)
        self.chart_btn = QPushButton("Chart")
        self.chart_btn.setObjectName("RowButton")
        self.chart_btn.setToolTip(f"Show the Jeppesen chart of {row.icao} (approach chosen or used).")
        self.chart_btn.clicked.connect(lambda: self.chart.emit(self.index))
        self.chart_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for w, (_t, width) in zip((role, icao, ap, req_l, fc_l, chip_box, self.chart_btn), COLUMNS):
            _cell(lay, w, width)
        self.setToolTip(row.result + (f" - {row.final_minima}" if row.final_minima else ""))
        self.restyle()

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.restyle()

    def restyle(self) -> None:
        bg = pal("accent_soft") if self.selected else "transparent"
        bar = pal("accent") if self.selected else "transparent"
        line = "none" if self.last else f"1px solid {pal('border')}"
        rad = f"border-bottom-left-radius:11px; border-bottom-right-radius:11px;" if self.last else ""
        self.setStyleSheet(f"QFrame#StopCard {{ background:{bg}; border:none; border-bottom:{line}; "
                           f"border-left:3px solid {bar}; {rad} }}"
                           f"QFrame#StopCard:hover {{ background:{pal('accent_soft') if self.selected else pal('hover')}; }}")
        self.chip.restyle()

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt API
        self.clicked.emit(self.index)
        super().mousePressEvent(e)


class VerdictBar(QFrame):
    """Whole-flight verdict across the page, tinted by its status, with the next action."""

    def __init__(self):
        super().__init__()
        self.setObjectName("VerdictBar")
        self.status: Optional[Status] = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 12, 10)
        lay.setSpacing(12)
        self.icon = QLabel()
        self.icon.setFixedSize(22, 22)
        lay.addWidget(self.icon)
        self.text_box = QHBoxLayout()
        self.text_box.setSpacing(10)
        lay.addLayout(self.text_box, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        lay.addLayout(self.buttons)

    def set_status(self, status: Optional[Status]) -> None:
        self.status = status
        self.restyle()

    def restyle(self) -> None:
        from .main_window import svg_icon
        st = self.status
        if st is None:
            fg, bg, bd = pal("muted"), pal("panel"), pal("border")
            paths = '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>'
        else:
            fg, bg, bd = status_color(st), status_bg(st), status_color(st)
            paths = ('<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>' if st == Status.VALID else
                     '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17v.5"/>')
        self.setStyleSheet(f"QFrame#VerdictBar {{ background:{bg}; border:1px solid {bd}; border-radius:12px; }}"
                           f"QFrame#VerdictBar QLabel {{ color:{fg}; background:transparent; }}")
        self.icon.setPixmap(svg_icon(paths, fg))


def flow_badge(result: dict) -> tuple[str, Status]:
    """Short status of a saved flight for the flights list."""
    if not result:
        return "Draft", Status.NOT_APPLICABLE
    edto = result.get("edto", "")
    if edto:
        return {"GO": ("EDTO GO", Status.VALID), "NO-GO": ("EDTO NO-GO", Status.INVALID)}.get(
            edto, ("Review", Status.UNKNOWN))
    if result.get("not_suitable"):
        return "Review", Status.INVALID
    if result.get("insufficient"):
        return "Review", Status.UNKNOWN
    return "Valid", Status.VALID


class FlightItem(QWidget):
    """One saved flight in the flights list: number and status, route, STD."""

    def __init__(self, flow: dict):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(2)
        top = QHBoxLayout()
        no = QLabel(f"<b>{flow.get('flight_number') or 'No flight no.'}</b>")
        top.addWidget(no)
        top.addStretch(1)
        text, st = flow_badge(flow.get("result") or {})
        self.chip = Chip(st, text)
        top.addWidget(self.chip)
        lay.addLayout(top)
        route = QLabel(flow.get("route") or "-")
        route.setObjectName("StopRole")
        lay.addWidget(route)
        std = flow.get("std")
        t = QLabel(f"STD {std:%d %b %H%MZ}" if std else "STD -")
        t.setObjectName("StopWin")
        lay.addWidget(t)


class Gauge(QWidget):
    """Forecast against required: a filled bar (forecast) and a tick (requirement)."""

    def __init__(self, label: str, forecast: Optional[float], required: float, unit: str, status: Status,
                 forecast_text: str = "", required_text: str = "", note: str = ""):
        super().__init__()
        self.label, self.forecast, self.required, self.unit, self.status = label, forecast, required, unit, status
        self.ftext = forecast_text or ("none" if forecast is None else f"{forecast:.0f} {unit}")
        self.rtext = required_text or f"{required:.0f} {unit}"
        self.note = note
        self.setMinimumHeight(38)
        self.setToolTip(note)

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        f = self.font()
        p.setFont(f)
        p.setPen(QColor(pal("text")))
        p.drawText(QRectF(0, 0, w / 2, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)
        txt = f"forecast {self.ftext}  ·  required {self.rtext}"
        p.setPen(QColor(status_color(self.status) if self.status == Status.INVALID else pal("text")))
        p.drawText(QRectF(w / 2, 0, w / 2, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, txt)
        top, h = 22.0, 10.0
        scale = max(self.required * 2.2, 1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal("panel2")))
        p.drawRoundedRect(QRectF(0, top, w, h), 2, 2)
        frac = 1.0 if self.forecast is None else max(0.0, min(self.forecast / scale, 1.0))
        p.setBrush(QColor(status_bg(self.status)))
        p.setPen(QPen(QColor(status_color(self.status)), 1))
        p.drawRoundedRect(QRectF(0.5, top + 0.5, max(frac * w - 1, 2), h - 1), 2, 2)
        x = min(self.required / scale, 1.0) * w
        p.setPen(QPen(QColor(pal("text")), 2))
        p.drawLine(QPointF(x, top - 4), QPointF(x, top + h + 4))
        p.end()


def gauges_for(row) -> list[Gauge]:
    """Ceiling and visibility gauges for an arrival airport (none when no minima were determined)."""
    a = row.assessment
    if a is None or row.role == "DEP":
        return []
    pm = a.flags.get("planning_min") or {}
    fw = (a.flags.get("forecast_worst") or {}).get("all")
    if not pm or not fw:
        return []
    out = []
    vis_f, ceil_f = fw[0], fw[1]
    if pm.get("ceiling_ft"):
        out.append(Gauge("Ceiling", ceil_f, pm["ceiling_ft"], "ft", row.wx_status,
                         forecast_text="none" if ceil_f is None else f"{ceil_f} ft"))
    rvr = pm.get("vis_kind") == "RVR"
    out.append(Gauge("Visibility", vis_f, pm["vis_m"], "m", row.wx_status,
                     forecast_text=("10 km+" if vis_f and vis_f >= 9999 else f"{vis_f} m") if vis_f else "-",
                     required_text=f"{'RVR' if rvr else 'VIS'} {pm['vis_m']} m",
                     note=("Required value is an RVR: the forecast visibility is converted per OM-A 10.1.5.2.8 "
                           "before the comparison (see the calculation).") if rvr else ""))
    return out


class Shade(QWidget):
    """Dimmed layer behind the drawer; a click closes the drawer."""

    clicked = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Shade")
        self.setStyleSheet("QWidget#Shade { background: transparent; }")

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        col = QColor(pal("shade"))
        col.setAlpha(115)
        p.fillRect(self.rect(), col)
        p.end()

    def mousePressEvent(self, _e) -> None:  # noqa: N802 - Qt API
        self.clicked.emit()


STEP_NO, STEP_SUB, STEP_DONE = (Qt.ItemDataRole.UserRole + k for k in (10, 11, 12))


class StepDelegate(QStyledItemDelegate):
    """Flight entry step: number (or a tick when complete), title and a one-line summary; current = blue tint."""

    def sizeHint(self, option, index):  # noqa: N802 - Qt API
        return QSize(220, 54)

    def paint(self, p, option, index):
        r = option.rect.adjusted(0, 2, 0, -2)
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        done = bool(index.data(STEP_DONE))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if sel or hov:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal("side_sel" if sel else "hover")))
            p.drawRoundedRect(QRectF(r), 10, 10)
        circ = QRectF(r.left() + 12, r.top() + 10, 24, 24)
        accent, valid = QColor(pal("accent")), QColor(pal("valid"))
        if done and not sel:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(valid)
            p.drawEllipse(circ)
            p.setPen(QPen(QColor("#FFFFFF"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            c = circ.center()
            p.drawPolyline([QPointF(c.x() - 5, c.y()), QPointF(c.x() - 1.5, c.y() + 3.5),
                            QPointF(c.x() + 5, c.y() - 4)])
        else:
            p.setPen(QPen(accent if sel else QColor(pal("border")), 1.6))
            p.setBrush(QColor(pal("panel")))
            p.drawEllipse(circ)
            f = QFont(option.font)
            f.setPointSizeF(8.5)
            f.setBold(True)
            p.setFont(f)
            p.setPen(accent if sel else QColor(pal("muted")))
            p.drawText(circ, Qt.AlignmentFlag.AlignCenter, str(index.data(STEP_NO) or ""))
        tx = r.left() + 48
        f = QFont(option.font)
        f.setPointSizeF(9.5)
        f.setWeight(QFont.Weight.Bold if sel else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(accent if sel else QColor(pal("text")))
        p.drawText(QRectF(tx, r.top() + 7, r.width() - 52, 20), Qt.AlignmentFlag.AlignVCenter,
                   index.data(Qt.ItemDataRole.DisplayRole) or "")
        sub = index.data(STEP_SUB) or ""
        if sub:
            f.setPointSizeF(8)
            f.setWeight(QFont.Weight.Normal)
            p.setFont(f)
            p.setPen(accent if sel else QColor(pal("muted")))
            p.drawText(QRectF(tx, r.top() + 27, r.width() - 52, 18), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(sub, Qt.TextElideMode.ElideRight, int(r.width() - 56)))
        p.restore()
