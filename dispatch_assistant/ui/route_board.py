"""Route board widgets for the Dispatch Flow (operator 2026-11-17: layout concept 1).

The flight is shown as a strip of airport cards in route order; the selected airport opens below with gauges
(forecast against required) and the minima calculation. Display only - no operational logic here.
"""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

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
        self.set(status, text)

    def set(self, status: Status, text: str = "") -> None:
        self.status = status
        self.setText(text or CHIP.get(status, str(status)))
        self.restyle()

    def restyle(self) -> None:
        self.setStyleSheet(f"background:{status_bg(self.status)}; color:{status_color(self.status)}; font-size:8pt;"
                           "font-weight:700; padding:1px 7px; border-radius:2px;")


class AirportCard(QFrame):
    """One airport of the route: role, ICAO, window, required vs forecast, verdict. Click to select."""

    clicked = Signal(int)

    def __init__(self, index: int, row):
        super().__init__()
        self.index, self.row, self.selected = index, row, False
        self.setObjectName("StopCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(170)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(13, 10, 13, 11)
        lay.setSpacing(1)
        role = QLabel(ROLE_TITLE.get(row.role, row.role))
        role.setObjectName("StopRole")
        icao = QLabel(row.icao)
        icao.setObjectName("StopIcao")
        win = QLabel(row.window)
        win.setObjectName("StopWin")
        for w in (role, icao, win):
            lay.addWidget(w)
        lay.addSpacing(6)
        req_label = "T/O min" if row.role == "DEP" else "Required"
        req, fc = card_values(row)
        for label, value in ((req_label, req), ("Forecast", fc)):
            h = QHBoxLayout()
            k = QLabel(label)
            k.setObjectName("Muted")
            v = QLabel(value)
            v.setObjectName("StopValue")
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            h.addWidget(k)
            h.addWidget(v, 1)
            lay.addLayout(h)
        lay.addSpacing(6)
        h = QHBoxLayout()
        h.addStretch(1)
        self.chip = Chip(row.status)
        h.addWidget(self.chip)
        lay.addLayout(h)
        self.setToolTip(row.result + (f" - {row.final_minima}" if row.final_minima else ""))
        self.restyle()

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.restyle()

    def restyle(self) -> None:
        sel = pal("accent") if self.selected else pal("border")
        self.setStyleSheet(
            f"QFrame#StopCard {{ background:{pal('panel')}; border:1px solid {sel}; "
            f"border-top:3px solid {status_color(self.row.status)}; border-radius:3px; }}"
            + (f"QFrame#StopCard {{ border-left:2px solid {sel}; border-right:2px solid {sel}; "
               f"border-bottom:2px solid {sel}; }}" if self.selected else ""))
        self.chip.restyle()

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt API
        self.clicked.emit(self.index)
        super().mousePressEvent(e)


class Leg(QWidget):
    """Thin connector between two airport cards."""

    def __init__(self):
        super().__init__()
        self.setFixedWidth(22)

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setPen(QPen(QColor(pal("border")), 1))
        y = self.height() / 2
        p.drawLine(QPointF(0, y), QPointF(self.width(), y))
        p.end()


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
        col.setAlpha(80)
        p.fillRect(self.rect(), col)
        p.end()

    def mousePressEvent(self, _e) -> None:  # noqa: N802 - Qt API
        self.clicked.emit()
