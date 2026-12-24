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
        self.note = QLabel()  # e.g. the tankering temperature at the destination (operator 2026-12-20)
        self.note.setObjectName("StopWin")
        self.note.setTextFormat(Qt.TextFormat.RichText)
        self.note.hide()
        av.addWidget(self.note)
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

    def set_note(self, html: str, tip: str = "") -> None:
        """Extra line under the window (rich text); empty = hidden."""
        self.note.setText(html)
        self.note.setToolTip(tip)
        self.note.setVisible(bool(html))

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
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(8)
        lay = QHBoxLayout()
        lay.setSpacing(12)
        outer.addLayout(lay)
        self.icon = QLabel()
        self.icon.setFixedSize(22, 22)
        lay.addWidget(self.icon)
        self.text_box = QHBoxLayout()
        self.text_box.setSpacing(14)
        lay.addLayout(self.text_box, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        lay.addLayout(self.buttons)
        # what is left to resolve, one card each (redesign 2026-12-24)
        self.todo_box = QVBoxLayout()
        self.todo_box.setSpacing(8)
        outer.addLayout(self.todo_box)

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
        self.setStyleSheet(f"QFrame#VerdictBar {{ background:{bg}; border:1px solid {bd}; border-left:4px solid {bd}; "
                           f"border-radius:12px; }}"
                           f"QFrame#VerdictBar > QLabel {{ color:{fg}; background:transparent; }}"
                           f"QLabel#Verdict {{ color:{fg}; }}")
        self.icon.setPixmap(svg_icon(paths, fg))


def flow_badge(result: dict) -> tuple[str, Status]:
    """Short status of a saved flight for the flights list."""
    if not result:
        return "Draft", Status.NOT_APPLICABLE
    # flight package folder (operator 2026-12-24): not calculated yet / newer files arrived
    if result.get("package") == "new":
        return "New package", Status.CONDITIONAL
    if result.get("package_updated"):
        return "Package updated", Status.CONDITIONAL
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
                 forecast_text: str = "", required_text: str = "", note: str = "", reference: bool = False):
        super().__init__()
        self.label, self.forecast, self.required, self.unit, self.status = label, forecast, required, unit, status
        self.ftext = forecast_text or ("none" if forecast is None else f"{forecast:.0f} {unit}")
        self.rtext = required_text or f"{required:.0f} {unit}"
        self.note = note
        self.setMinimumHeight(22)  # one line: label | bar | values (operator 2026-12-04: more room for the tabs)
        self.setToolTip(note)

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, hgt = self.width(), self.height()
        p.setFont(self.font())
        fm = p.fontMetrics()
        lab_w = 76
        p.setPen(QColor(pal("text")))
        p.drawText(QRectF(0, 0, lab_w, hgt), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)
        txt = f"forecast {self.ftext}  ·  required {self.rtext}"
        txt_w = fm.horizontalAdvance(txt) + 4
        p.setPen(QColor(status_color(self.status) if self.status == Status.INVALID else pal("text")))
        p.drawText(QRectF(w - txt_w, 0, txt_w, hgt), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   txt)
        x0, bw = lab_w, max(40.0, w - lab_w - txt_w - 14)
        h = 8.0
        top = (hgt - h) / 2
        scale = max(self.required * 2.2, 1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal("panel2")))
        p.drawRoundedRect(QRectF(x0, top, bw, h), 3, 3)
        frac = 1.0 if self.forecast is None else max(0.0, min(self.forecast / scale, 1.0))
        p.setBrush(QColor(status_bg(self.status)))
        p.setPen(QPen(QColor(status_color(self.status)), 1))
        p.drawRoundedRect(QRectF(x0 + 0.5, top + 0.5, max(frac * bw - 1, 2), h - 1), 3, 3)
        x = x0 + min(self.required / scale, 1.0) * bw
        p.setPen(QPen(QColor(pal("text")), 2))
        p.drawLine(QPointF(x, top - 4), QPointF(x, top + h + 4))
        p.end()


def landing_height(a) -> Optional[tuple[int, str]]:
    """(height ft, 'DH' / 'MDH') of the landing minimum of the approach used, or None."""
    calc = a.flags.get("minima_calc") or []
    used = (a.flags.get("planning_min") or {}).get("approaches") or []
    chosen = next((c for c in calc if c["approach"] in used), calc[0] if calc else None)
    if not chosen:
        return None
    h = (chosen.get("landing") or [None])[0]
    if not h:
        return None
    pub = next((s for s in chosen.get("steps") or [] if s.get("layer") == "PUBLISHED"), {})
    m = re.search(r"\b(MDH|MDA|DH|DA)\b", pub.get("text", ""))
    if m:  # as printed on the chart
        kind = "MDH" if m[1].startswith("MD") else "DH"
    else:  # not printed: non-precision procedures have an MDH
        kind = "MDH" if re.search(r"\b(VOR|NDB|LOC|CIRCL)", chosen["approach"]) else "DH"
    return int(h), kind


def gauges_for(row) -> list:
    """Ceiling and visibility tiles for an arrival airport; the departure: worst RVR / visibility against the take-off
    minimum (none when no minima were determined)."""
    a = row.assessment
    if a is None:
        return []
    if row.role == "DEP":
        to = a.flags.get("takeoff") or {}
        if not to.get("required_m"):
            return []
        v = to.get("worst_m")
        return [MetricTile("Take-off RVR / VIS", v, to["required_m"], "m", row.wx_status,
                           forecast_text="-" if v is None else ("10 km+" if v >= 9999 else f"{v} m"),
                           required_text=f"{to['required_m']} m",
                           note=f"Worst value at ETD: {to.get('worst_label') or '-'}")]
    pm = a.flags.get("planning_min") or {}
    fw = (a.flags.get("forecast_worst") or {}).get("all")
    if not pm or not fw:
        return []
    out = []
    vis_f, ceil_f = fw[0], fw[1]
    if pm.get("ceiling_ft"):
        out.append(MetricTile("Ceiling", ceil_f, pm["ceiling_ft"], "ft", row.wx_status,
                         forecast_text="no BKN/OVC" if ceil_f is None else f"{ceil_f} ft"))
    else:  # no ceiling in the planning minimum (precision approach at the destination outside USA / Canada,
        # OMA-10.1.5.4-02): the DH / MDH of the approach is shown as the ceiling reference (operator 2026-12-24)
        dh = landing_height(a)
        if dh:
            out.append(MetricTile("Ceiling", ceil_f, dh[0], "ft", row.wx_status,
                                  forecast_text="no BKN/OVC" if ceil_f is None else f"{ceil_f} ft",
                                  required_text=f"{dh[1]} {dh[0]} ft", reference=dh[1] == "DH",
                                  note=f"{dh[1]} of the approach used (chart, after the company minimum and NOTAM "
                                       "steps). OM-A 10.1.5.4: the destination planning minimum for this approach "
                                       "is RVR / visibility only - the ceiling is shown against the "
                                       f"{dh[1]} for reference."))
    rvr = pm.get("vis_kind") == "RVR"
    out.append(MetricTile("Visibility", vis_f, pm["vis_m"], "m", row.wx_status,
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
        state = index.data(STEP_DONE)
        state = state if isinstance(state, str) else ("ok" if state else "todo")
        done = state == "ok"
        flag = state in ("warn", "error")
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if sel or hov:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal("side_sel" if sel else "hover")))
            p.drawRoundedRect(QRectF(r), 10, 10)
        circ = QRectF(r.left() + 12, r.top() + 10, 24, 24)
        accent, valid = QColor(pal("accent")), QColor(pal("valid"))
        if flag:  # something missing (red) or to check (amber): an exclamation mark, also on the current step
            col = QColor(pal("invalid" if state == "error" else "cond"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(circ)
            f = QFont(option.font)
            f.setPointSizeF(10)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(circ, Qt.AlignmentFlag.AlignCenter, "!")
        elif done and not sel:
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
            p.setPen(QColor(pal("invalid")) if state == "error" else QColor(pal("cond")) if state == "warn"
                     else accent if sel else QColor(pal("muted")))
            p.drawText(QRectF(tx, r.top() + 27, r.width() - 52, 18), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(sub, Qt.TextElideMode.ElideRight, int(r.width() - 56)))
        p.restore()


# ---------------------------------------------------------------- result panel 'Result 1 + checklist' and the route
# timeline (operator 2026-12-04). Display only: every value comes from the calculation.

LEVEL_STATUS = {"fail": Status.INVALID, "unknown": Status.UNKNOWN, "check": Status.CONDITIONAL, "ok": Status.VALID}


class MetricTile(QFrame):
    """Forecast against required for one value (ceiling / visibility) with the margin. Same arguments as Gauge."""

    def __init__(self, label: str, forecast: Optional[float], required: float, unit: str, status: Status,
                 forecast_text: str = "", required_text: str = "", note: str = "", reference: bool = False):
        super().__init__()
        self.setObjectName("MetricTile")
        self.label, self.forecast, self.required, self.unit, self.status = label, forecast, required, unit, status
        ftext = forecast_text or ("none" if forecast is None else f"{forecast:.0f} {unit}")
        rtext = required_text or f"{required:.0f} {unit}"
        rvr = rtext.startswith("RVR")
        info = required <= 0  # no requirement: forecast shown for information, no OK / BELOW
        if info:
            meets, margin = None, ""
        elif label == "Ceiling" and forecast is None:  # no BKN / OVC layer forecast
            meets, margin = True, ""
        elif forecast is None or rvr:  # RVR: the visibility is converted first - no plain difference shown
            meets, margin = None, ""
        else:
            meets = forecast >= required
            d = forecast - required
            margin = ("10 km+" if forecast >= 9999 else f"+{d:.0f} {unit}") if meets else f"short {-d:.0f} {unit}"
        if reference and meets is False:  # reference only (precision approach DH, Q57): never coloured as a fail
            meets, margin = None, f"below {rtext.split()[0]} - no effect (precision approach)"
        self.meets, self.margin = meets, margin
        if meets is True:
            st = Status.VALID
        elif meets is False:  # below: the colour of the weather result (red, or amber for a temporary group)
            st = status if status != Status.VALID else Status.CONDITIONAL
        else:
            st = status
        self.tile_status = st
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 9)
        lay.setSpacing(2)
        top = QHBoxLayout()
        name = QLabel(label.upper())
        name.setObjectName("TileLabel")
        top.addWidget(name)
        top.addStretch(1)
        if margin or meets is not None:
            self.chip = Chip(st, (("OK " if meets else "") + margin).strip() or ("OK" if meets else "BELOW"))
            top.addWidget(self.chip)
        lay.addLayout(top)
        val = QLabel(f"<span style='font-size:17px; font-weight:700; color:{status_color(st) if meets is False else pal('text')}'>"
                     f"{ftext}</span> <span style='color:{pal('muted')}'>/ {rtext}{'' if info else ' required'}"
                     "</span>")
        val.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(val)
        self.setToolTip(note)
        border = status_color(st) if meets is False else pal("border")
        bg = status_bg(st) if meets is False else pal("panel")
        self.setStyleSheet(f"QFrame#MetricTile {{ border:1px solid {border}; border-radius:10px; background:{bg}; }}")


class LadderStep(QFrame):
    """One step of 'how the required minimum was built' (chart -> company -> NOTAM -> purpose)."""

    def __init__(self, title: str, value: str, note: str = "", highlight: bool = False, final: bool = False):
        super().__init__()
        self.setObjectName("LadderStep")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 5, 9, 6)
        lay.setSpacing(0)
        t = QLabel(title)
        t.setStyleSheet(f"font-size:11px; color:{pal('accent') if final else pal('muted')};"
                        + ("font-weight:600;" if final else ""))
        v = QLabel(value)
        v.setStyleSheet("font-family:'JetBrains Mono','Consolas',monospace; font-size:12px; font-weight:"
                        + ("700;" if final else "600;") + (f"color:{pal('cond')};" if highlight else ""))
        lay.addWidget(t)
        lay.addWidget(v)
        self.setToolTip(note)
        self.setStyleSheet(f"QFrame#LadderStep {{ border:1px solid {pal('accent') if final else pal('border')};"
                           f" border-radius:8px; background:{pal('side_sel') if final else pal('panel')}; }}")


class CheckRow(QWidget):
    """One line of the airport checklist: coloured mark, name, result."""

    def __init__(self, level: str, name: str, text: str):
        super().__init__()
        self.level, self.name = level, name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(8)
        st = LEVEL_STATUS.get(level, Status.UNKNOWN)
        mark = {"fail": "✕", "unknown": "?", "check": "!", "ok": "✓"}.get(level, "?")
        dot = QLabel(mark)
        dot.setFixedSize(18, 18)
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setStyleSheet(f"background:{status_color(st)}; color:#FFFFFF; border-radius:9px; font-size:11px;"
                          "font-weight:700;")
        n = QLabel(f"<b>{name}</b>")
        t = QLabel(text if len(text) <= 110 else text[:107].rstrip() + "...")  # full text in the tooltip
        t.setWordWrap(True)
        t.setStyleSheet(f"color:{pal('muted') if level == 'ok' else pal('text')}; font-size:8.5pt;")
        col = QVBoxLayout()  # name above the text: the text gets the full width of the column
        col.setSpacing(0)
        col.addWidget(n)
        col.addWidget(t)
        lay.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(col, 1)
        self.setToolTip(text)


_ROLE_SHORT = {"DEP": "T/O", "DEST": "DEST", "ALTN": "ALTN", "EDTO": "EDTO", "60 MIN": "60 MIN", "T/O ALTN": "T/O ALTN"}


class RouteTimeline(QWidget):
    """The flight on a UTC time axis: departure to arrival, each airport's weather window as a bar coloured by its
    result (redesign 'Route timeline', operator 2026-12-04). Click a bar to open the airport."""

    clicked = Signal(int)
    LANE, TOP = 24, 42

    def __init__(self):
        super().__init__()
        self.setObjectName("RouteTimeline")
        self.rows: list = []
        self.std = self.sta = None
        self.sel = -1
        self._bars: list[tuple[int, QRectF]] = []
        self.setMinimumHeight(self.TOP + self.LANE + 8)
        self.setMouseTracking(True)

    def set_rows(self, rows: list, std=None, sta=None, sel: int = -1) -> None:
        self.rows, self.std, self.sta, self.sel = rows, std, sta, sel
        self._relayout()

    def set_selected(self, i: int) -> None:
        self.sel = i
        self.update()

    def windows(self) -> list[tuple[int, object, object]]:
        """(row index, start, end) of every airport with a weather window (departure: ETD + 20 min)."""
        from datetime import timedelta
        out = []
        for i, r in enumerate(self.rows):
            a = r.assessment
            s = a.window_start if a else None
            e = a.window_end if a else None
            if s is None:
                continue
            if r.role == "DEP" or e is None or e <= s:
                e = s + timedelta(minutes=20)
            out.append((i, s, e))
        return out

    def _range(self):
        from datetime import timedelta
        w = self.windows()
        times = [t for _i, s, e in w for t in (s, e)] + [t for t in (self.std, self.sta) if t]
        if not times:
            return None, None
        return min(times) - timedelta(minutes=30), max(times) + timedelta(minutes=30)

    def _x(self, t, t0, t1) -> float:
        span = max((t1 - t0).total_seconds(), 1)
        return 14 + (self.width() - 28) * (t - t0).total_seconds() / span

    def _label(self, r) -> str:
        return f"{r.icao}  {_ROLE_SHORT.get(r.role, r.role)}"

    def _relayout(self) -> None:
        t0, t1 = self._range()
        self._bars = []
        lanes: list[float] = []
        fm = self.fontMetrics()
        if t0 is not None:
            for i, s, e in sorted(self.windows(), key=lambda x: x[1]):
                x0, x1 = self._x(s, t0, t1), self._x(e, t0, t1)
                x1 = max(x1, x0 + fm.horizontalAdvance(self._label(self.rows[i])) + 18)
                if x1 > self.width() - 4:  # keep the label inside: shift left
                    x0, x1 = x0 - (x1 - self.width() + 4), self.width() - 4
                lane = next((k for k, end in enumerate(lanes) if end + 6 <= x0), len(lanes))
                if lane == len(lanes):
                    lanes.append(x1)
                else:
                    lanes[lane] = x1
                self._bars.append((i, QRectF(x0, self.TOP + lane * self.LANE, x1 - x0, self.LANE - 5)))
        h = self.TOP + max(1, len(lanes)) * self.LANE + 4
        if self.height() != h:
            self.setFixedHeight(h)
        self.update()

    def resizeEvent(self, e) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._relayout()

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        from datetime import timedelta
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t0, t1 = self._range()
        if t0 is None:
            p.setPen(QColor(pal("muted")))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No weather windows to show - calculate the flight.")
            p.end()
            return
        mono = QFont("JetBrains Mono")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(max(8.5, self.font().pointSizeF() - 0.5))
        p.setFont(mono)
        hours = (t1 - t0).total_seconds() / 3600
        step = 1 if hours <= 8 else 2 if hours <= 16 else 3
        t = t0.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while t.hour % step:
            t += timedelta(hours=1)
        grid = QColor(pal("border"))
        while t < t1:
            x = self._x(t, t0, t1)
            p.setPen(QColor(pal("muted")))
            p.drawText(QRectF(x - 30, 0, 60, 14), Qt.AlignmentFlag.AlignCenter, f"{t:%H}Z")
            p.setPen(QPen(grid, 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(x, 16), QPointF(x, self.height()))
            t += timedelta(hours=step)
        p.setFont(self.font())
        if self.std and self.sta:  # the flight: departure -> arrival
            acc = QColor(pal("accent"))
            xa, xb = self._x(self.std, t0, t1), self._x(self.sta, t0, t1)
            p.setPen(QPen(acc, 3))
            p.drawLine(QPointF(xa, 28), QPointF(xb, 28))
            p.setBrush(acc)
            p.setPen(Qt.PenStyle.NoPen)
            for x in (xa, xb):
                p.drawEllipse(QPointF(x, 28), 5.5, 5.5)
        f = QFont(self.font())
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        for i, rect in self._bars:
            r = self.rows[i]
            p.setBrush(QColor(status_bg(r.status)))
            p.setPen(QPen(QColor(status_color(r.status)), 1, Qt.PenStyle.DashLine if r.status == Status.UNKNOWN
                          else Qt.PenStyle.SolidLine))
            p.drawRoundedRect(rect, 6, 6)
            if i == self.sel:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(pal("accent")), 2))
                p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 7, 7)
            p.setPen(QColor(status_color(r.status)))
            p.drawText(rect.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       self._label(r))
        p.end()

    def bar_at(self, pos) -> Optional[int]:
        return next((i for i, rect in self._bars if rect.adjusted(-2, -2, 2, 2).contains(pos)), None)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802 - Qt API
        i = self.bar_at(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if i is not None else Qt.CursorShape.ArrowCursor)
        if i is not None:
            r = self.rows[i]
            self.setToolTip(f"{r.icao} - {ROLE_LONG.get(r.role, r.role)}\n{r.window}\n{r.result}")
        else:
            self.setToolTip("")

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt API
        i = self.bar_at(e.position())
        if i is not None:
            self.clicked.emit(i)
