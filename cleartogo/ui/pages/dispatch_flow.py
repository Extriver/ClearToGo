"""Dispatch Flow - step-by-step minima flow (operator request 2026-11-17).

1 Flight -> 2 destination alternates -> 3 EDTO? (airports + WX windows) -> 4 paste weather / NOTAMs ->
5 approach per airport (saved, or entered as printed on the chart and saved) -> one result line per airport:
chart minima -> conversion -> OM-A floors / NOTAM penalties -> planning minima for the purpose -> forecast ->
SUITABLE / NOT SUITABLE / INSUFFICIENT DATA. Only the minima flow and NOTAM closures decide the result (RFF removed for now).
All calculations are done by the engine (engine/flow.py); this page only collects input and displays results.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QGridLayout,
    QRadioButton,
    QStackedWidget,
    QFileDialog,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import AirportRole, Status
from ...palette import c as pal
from ...palette import resolve, status_bg, status_color, status_var
from ...core.models import AirportDataInput, AirportInfo, ApproachChart, ChartMinima, Flight
from ..route_board import (ROLE_LONG, STEP_DONE, STEP_NO, STEP_SUB, AirportCard, CheckRow, FlightItem, LadderStep,
                           RouteHeader, RouteTimeline, Shade,
                           StepDelegate, VerdictBar, gauges_for, route_order, verdict)
from ..theme import MONO
from ..widgets import FormScrollArea, page_header

UTC = timezone.utc

APPROACH_TYPES = ["ILS", "LOC", "RNP", "RNAV", "LPV", "VOR", "VOR/DME", "NDB", "GLS", "CIRCLING"]


def _hhmm_after(text: str, ref: datetime) -> Optional[datetime]:
    t = text.strip().replace(":", "")
    if len(t) != 4 or not t.isdigit() or int(t[:2]) > 23 or int(t[2:]) > 59:
        return None
    d = ref.replace(hour=int(t[:2]), minute=int(t[2:]), second=0, microsecond=0)
    return d if d >= ref else d + timedelta(days=1)


def window_times(start: str, end: str, etd: datetime) -> tuple[Optional[datetime], Optional[datetime]]:
    """WX window HHMM-HHMM -> UTC times. Normally the first occurrence at / after the departure (a window can cross
    midnight). A window that starts BEFORE the departure but is still open at departure is taken on the same day
    (e.g. departure 1010Z, departure-area EDTO alternate 0825-1437Z)."""
    t = start.strip().replace(":", "")
    if len(t) == 4 and t.isdigit() and int(t[:2]) <= 23 and int(t[2:]) <= 59:
        same = etd.replace(hour=int(t[:2]), minute=int(t[2:]), second=0, microsecond=0)
        if same < etd:
            e_same = _hhmm_after(end, same)
            if e_same and e_same > etd:
                return same, e_same
    s = _hhmm_after(start, etd)
    return s, (_hhmm_after(end, s) if s else None)


def _dt_edit(h: int) -> QDateTimeEdit:
    w = QDateTimeEdit(QDateTime(QDate.currentDate(), QTime(h, 0)))
    w.setDisplayFormat("dd MMM HH:mm 'Z'")
    w.setCalendarPopup(True)
    return w


def _field(label: str, w: QWidget) -> QWidget:
    """A form field with its label above it (flight entry steps)."""
    box = QWidget()
    box.setObjectName("FieldBox")
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(5)
    lab = QLabel(label)
    lab.setObjectName("FieldLabel")
    v.addWidget(lab)
    v.addWidget(w)
    return box


def _norm_kind(kind) -> str:
    """Step 3 type: 'EDTO' (120 min), 'EDTO 180' or '60 MIN'."""
    k = str(kind or "").upper()
    if k.startswith("60"):
        return "60 MIN"
    return "EDTO 180" if "180" in k else "EDTO"


def _from_qdt(q: QDateTime) -> datetime:
    d, t = q.date(), q.time()
    return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=UTC)


class ApproachEntryDialog(QDialog):
    """Enter one approach as printed on the chart (category C line), or edit a saved one (``chart``). Saved to the
    Approach Minima Database."""

    def __init__(self, icao: str, vis_unit: str, parent=None, rvr_unit: str = "M",
                 chart: Optional[ApproachChart] = None):
        super().__init__(parent)
        self.setWindowTitle(f"{'Edit' if chart else 'Enter'} approach - {icao}")
        self.original = chart
        self.vis_unit = vis_unit or "M"
        self.rvr_unit = rvr_unit or "M"
        f = QFormLayout(self)
        self.rwy = QLineEdit()
        self.rwy.setMaxLength(3)
        self.type = QComboBox()
        self.type.setEditable(True)
        self.type.addItems(APPROACH_TYPES)
        self.oma = QComboBox()
        self.oma.addItems(["CAT I", "NPA", "CIRCLING", "CAT II", "CAT III"])
        from .approach_db import default_oma_category  # LPV, LNAV/VNAV = NPA (operator 2026-12-04, Q20)
        self.type.currentTextChanged.connect(lambda t: self.oma.setCurrentText(default_oma_category(t)))
        self.height = QLineEdit()
        self.height.setPlaceholderText("DH / MDH ft, e.g. 200 - or as printed: DA(H) 213'(200')")
        # visibility / RVR: the KIND is chosen in a drop-down (operator 2026-11-28 - '550M' typed for a chart RVR 550
        # was saved as a visibility); a second line for charts that print both (USA / Canada: 'RVR 18 or 1/2')
        self.kind1, self.val1, self.unit1 = self._min_row("- choose -")
        self.kind2, self.val2, self.unit2 = self._min_row("- none -")
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.units = QLabel(f"<b>{icao}</b> - choose RVR or Visibility, then the value as printed on the chart; the "
                            f"unit starts with this airport's usual unit (RVR {self._unit_name(self.rvr_unit)}, "
                            f"visibility {self._unit_name(self.vis_unit)}).")
        self.units.setWordWrap(True)
        self.height.textChanged.connect(self._preview)
        self.lights = QComboBox()
        for code, text in (("", "not entered (full assumed unless NOTAM)"), ("FULL", "Full - ALS 720 m+"),
                           ("INTERMEDIATE", "Intermediate - ALS 420-719 m"), ("BASIC", "Basic - ALS < 420 m"),
                           ("NIL", "Nil approach lights")):
            self.lights.addItem(text, code)
        self.hi = QCheckBox("HI approach + runway lighting (VIS->RVR factor 1.5 by day)")
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("chart ref, e.g. 11-1 (optional)")
        self.date = QLineEdit()
        self.date.setPlaceholderText("chart date (optional)")
        f.addRow("", self.units)
        for label, w in (("Runway", self.rwy), ("Approach", self.type), ("OM-A row", self.oma),
                         ("DH / MDH ft", self.height),
                         ("Visibility / RVR", self._hrow(self.kind1, self.val1, self.unit1)),
                         ("or (both printed)", self._hrow(self.kind2, self.val2, self.unit2)),
                         ("", self.preview), ("Approach lights", self.lights),
                         ("", self.hi), ("Chart", self.ref), ("Chart date", self.date)):
            f.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.chart: Optional[ApproachChart] = None
        self.icao = icao
        if chart is not None:
            self._fill(chart)

    @staticmethod
    def _unit_name(u: str) -> str:
        return {"M": "metres", "FT": "feet", "SM": "statute miles", "KM": "km"}.get(u, u)

    def _min_row(self, blank: str) -> tuple[QComboBox, QLineEdit, QComboBox]:
        kind = QComboBox()
        kind.addItem(blank, "")
        kind.addItem("RVR", "RVR")
        kind.addItem("Visibility", "VIS")
        val = QLineEdit()
        val.setPlaceholderText("value as printed, e.g. 550 / 1800 / 1/2")
        unit = QComboBox()
        kind.currentIndexChanged.connect(lambda _i, k=kind, u=unit: self._set_units(k, u))
        val.textChanged.connect(self._preview)
        unit.currentIndexChanged.connect(self._preview)
        self._set_units(kind, unit)
        return kind, val, unit

    def _set_units(self, kind: QComboBox, unit: QComboBox, keep: str = "") -> None:
        """Unit choices for the kind (RVR: M / FT; visibility: M / SM / KM), starting with the airport's usual one."""
        k = kind.currentData()
        units = ["M", "FT"] if k == "RVR" else ["M", "SM", "KM"] if k == "VIS" else []
        default = keep or (self.rvr_unit if k == "RVR" else self.vis_unit if k == "VIS" else "")
        unit.blockSignals(True)
        unit.clear()
        unit.addItems(units)
        if default in units:
            unit.setCurrentText(default)
        unit.setEnabled(bool(units))
        unit.blockSignals(False)
        self._preview()

    @staticmethod
    def _hrow(*widgets) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            lay.addWidget(x, 1 if isinstance(x, QLineEdit) else 0)
        return w

    def _set_row(self, row: int, kind: str, value: str, unit: str) -> None:
        k, v, u = (self.kind1, self.val1, self.unit1) if row == 1 else (self.kind2, self.val2, self.unit2)
        k.setCurrentIndex(max(k.findData(kind), 0))
        self._set_units(k, u, keep=unit)
        v.setText(value)

    def set_minimum_text(self, text: str) -> None:
        """Fill the drop-downs from a minimum written as on the chart ('RVR 26 or 1/2', 'RVR 550M', '1/2SM')."""
        from ...core.units import split_minimum
        mins = split_minimum(text, self.vis_unit, self.rvr_unit) or {}
        rows = [(k, *mins[k]) for k in ("RVR", "VIS") if k in mins]
        for i in (1, 2):
            self._set_row(i, *(rows[i - 1] if i <= len(rows) else ("", "", "")))

    def _fill(self, ch: ApproachChart) -> None:
        """Show a saved approach (category C line)."""
        self.rwy.setText(ch.runway)
        self.type.setCurrentText(ch.approach_type)
        self.oma.setCurrentText(ch.oma_category)  # after the type (the type suggests a row)
        m = ch.minima_for("C")
        if m is not None:
            h = m.dh_ft if m.dh_ft is not None else m.mdh_ft
            a = m.da_ft if m.dh_ft is not None else m.mda_ft
            if h is not None:
                self.height.setText(f"{a} ({h})" if a is not None else str(h))
            rows = ([("RVR", m.rvr_value, m.rvr_unit)] if m.rvr_value else []) + \
                   ([("VIS", m.vis_value, m.vis_unit)] if m.vis_value else [])
            for i in (1, 2):
                self._set_row(i, *(rows[i - 1] if i <= len(rows) else ("", "", "")))
        i = self.lights.findData(ch.approach_lighting or "")
        self.lights.setCurrentIndex(max(i, 0))
        self.hi.setChecked(ch.lighting_class == "HI")
        self.ref.setText(ch.chart_ref)
        self.date.setText(ch.chart_date)

    def _minimum(self) -> Optional[dict[str, tuple[str, str]]]:
        """{'RVR' / 'VIS': (value, unit)} from the two lines; None if a line is not understood or both are the same
        kind; {} if nothing chosen."""
        from ...core.units import split_entry
        out: dict[str, tuple[str, str]] = {}
        for k, v, u in ((self.kind1, self.val1, self.unit1), (self.kind2, self.val2, self.unit2)):
            kind, val, unit = k.currentData(), v.text().strip().upper(), u.currentText()
            if not kind and not val:
                continue
            if not kind or not val or kind in out:
                return None
            val = val.replace(" ", "") if "/" in val else val
            text = f"RVR {val}{unit}" if kind == "RVR" else f"{val}{unit}"
            s = split_entry(text, self.vis_unit, self.rvr_unit)
            if s is None or s[0] != kind:
                return None
            out[kind] = (s[1], s[2])
        return out

    def _preview(self) -> None:
        """Show how the entry is read (units converted), so a wrong unit is seen before saving."""
        if not hasattr(self, "preview"):
            return
        from ...core.units import make_visibility, parse_height
        out = []
        if self.height.text().strip():
            h = parse_height(self.height.text())
            out.append("height ?" if h is None else f"height {h[0]} ft"
                       + (f" (altitude {h[1]} ft kept for the record)" if h[1] is not None else ""))
        if any(x.text().strip() for x in (self.val1, self.val2)) or self.kind1.currentData():
            mins = self._minimum()
            if mins is None:
                out.append("visibility / RVR not complete - choose RVR or Visibility and type the value")
            else:
                for kind, (val, unit) in mins.items():
                    v = make_visibility(kind, val, unit)
                    out.append(("" if kind == "RVR" else "VISIBILITY ") + (v.label if v else "?"))
        self.preview.setText(("Read as: " + "; ".join(out)) if out else "")

    def build(self) -> ApproachChart:
        from ...core.units import parse_height
        h = parse_height(self.height.text())
        if h is None:
            raise ValueError("Enter the DH / MDH in feet, e.g. 200 (or as printed: 213'(200')).")
        mins = self._minimum()
        if not mins:
            raise ValueError("Visibility / RVR: choose RVR or Visibility in the drop-down and type the value as "
                             "printed (e.g. RVR 550 M, visibility 1/2 SM).")
        cat = self.oma.currentText()
        prec = cat in ("CAT I", "CAT II", "CAT III")
        vis, rvr = mins.get("VIS", ("", "")), mins.get("RVR", ("", ""))
        m = ChartMinima("C", dh_ft=h[0] if prec else None, mdh_ft=None if prec else h[0],
                        da_ft=h[1] if prec else None, mda_ft=None if prec else h[1],
                        vis_value=vis[0], vis_unit=vis[1], rvr_value=rvr[0], rvr_unit=rvr[1])
        rwy = self.rwy.text().strip().upper()
        if not rwy and cat != "CIRCLING":
            raise ValueError("Enter the runway.")
        new = ApproachChart(self.icao, rwy, self.type.currentText(), cat, chart_ref=self.ref.text().strip(),
                            chart_date=self.date.text().strip(), approach_lighting=self.lights.currentData() or "",
                            lighting_class="HI" if self.hi.isChecked() else "", minima=[m])
        o = self.original
        if o is None:
            return new
        # edit: same chart id; keep what this dialog does not show (other aircraft categories, TDZE, remarks...)
        from dataclasses import replace
        others = [x for x in o.minima if x.aircraft_cat != "C"]
        old_c = o.minima_for("C")
        if old_c is not None:
            m = replace(m, remarks=old_c.remarks)
        changed = (o.minima_for("C") != m or o.runway != rwy or o.oma_category != cat)
        return replace(o, runway=rwy, approach_type=new.approach_type, oma_category=cat, chart_ref=new.chart_ref,
                       chart_date=new.chart_date, approach_lighting=new.approach_lighting,
                       lighting_class=new.lighting_class, minima=others + [m],
                       # changed published values are no longer the verified ones
                       last_verified=None if changed else o.last_verified)

    def _ok(self) -> None:
        try:
            self.chart = self.build()
        except ValueError as exc:
            QMessageBox.warning(self, "Approach", str(exc))
            return
        self.accept()


class _ClickFrame(QFrame):
    """A line of the left column that opens its airport when clicked (layout A, 2026-12-25)."""
    clicked = Signal()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802 - Qt API
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


def _clear_layout(layout) -> None:
    """Remove every item now (hidden and detached at once, deleted later)."""
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()



# name put in the Dispatcher field of a new flight: always empty in the program (the dispatcher must type it,
# operator 2026-12-13); tests set it so that flights can be calculated
DEFAULT_DISPATCHER = ""


IMPORT_ICON = '<path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/>'
REFRESH_ICON = '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>'
# header toolbar (operator 2026-12-25: option A 'segmented toolbar')
EDIT_ICON = '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>'
RECHECK_ICON = ('<path d="M20 11a8 8 0 0 0-14.6-4.5L4 8"/><path d="M4 3v5h5"/>'
                '<path d="M4 13a8 8 0 0 0 14.6 4.5L20 16"/><path d="M20 21v-5h-5"/>')
NAT_ICON = '<path d="M3 8c3-3 6 3 9 0s6 3 9 0"/><path d="M3 16c3-3 6 3 9 0s6 3 9 0"/>'
CHEVRON_ICON = '<path d="M7 10l5 5 5-5"/>'
PLAY_ICON = '<path d="M7 4l12 8-12 8z" fill="{c}"/>'

PACKAGES_FOLDER_KEY = "packages/folder"
PACKAGES_AUTO_KEY = "packages/auto"
ARCHIVE_FOLDER_KEY = "packages/archive_folder"


def archive_folder() -> Optional[Path]:
    """Settings > Flight packages > Archive folder: where the packages of archived flights are moved (operator
    2026-12-25). None = not set (packages stay in the packages folder)."""
    from ..theme import app_settings
    v = str(app_settings().value(ARCHIVE_FOLDER_KEY, "") or "").strip()
    return Path(v) if v else None


def packages_folder(auto_only: bool = True) -> Optional[Path]:
    """Flight packages folder (Settings > Flight packages; default '<data folder>/flight_packages'). With
    ``auto_only``: None when automatic import is off."""
    from ...data.package_inbox import default_folder
    from ..theme import app_settings
    st = app_settings()
    if auto_only and str(st.value(PACKAGES_AUTO_KEY, "true")).lower() not in ("true", "1"):
        return None
    return Path(str(st.value(PACKAGES_FOLDER_KEY, "") or "") or default_folder())

class DispatchFlowPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.rows, self.last, self.sel = [], None, -1
        self.acks: dict[str, dict[str, str]] = {}  # 'ICAO|ROLE' -> {checked item text: time (UTC)}
        self.flow_id: Optional[int] = None  # saved Dispatch Flow flight being edited (None = new)
        self._restore: dict[str, str] = {}  # approach selections to restore when a saved flight is opened
        self.cards: list[AirportCard] = []
        # redesign concept B (operator 2026-12-04): flights list | header, verdict bar, airport table, detail
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)

        # ---- saved flights (also on the Dashboard)
        fp = QFrame()
        fp.setObjectName("FlightsPanel")
        fp.setFixedWidth(236)
        fv = QVBoxLayout(fp)
        fv.setContentsMargins(12, 14, 12, 12)
        fv.setSpacing(8)
        th = QHBoxLayout()
        ft = QLabel("Flights")
        ft.setObjectName("PanelTitle")
        th.addWidget(ft)
        th.addStretch(1)
        self.new_btn = QPushButton("New flight")
        self.new_btn.setObjectName("Primary")
        self.new_btn.setToolTip("Clear the current flight and start a new one (saved approaches are kept).")
        self.new_btn.clicked.connect(lambda: self.new_flight())  # clicked(bool) would pass False as confirm
        th.addWidget(self.new_btn)
        # operator 2026-12-04: hide the flights list to give the result panel more room
        self.hide_flights_btn = QPushButton("«")
        self.hide_flights_btn.setObjectName("RowButton")
        self.hide_flights_btn.setFixedWidth(30)
        self.hide_flights_btn.setToolTip("Hide the flights list (more room for the result)")
        self.hide_flights_btn.clicked.connect(lambda: self._toggle_flights(False))
        th.addWidget(self.hide_flights_btn)
        fv.addLayout(th)
        self.package_btn = QPushButton("Import flight package")  # icon: drawn (_button_icons), not a font glyph
        self.package_btn.setObjectName("Import")
        self.package_btn.setToolTip("Open the flight package folder (OFP, ATC plan, EDTO page, MET, NOTAM, ...): the "
                                    "flight, alternates, EDTO airports, TAFs and NOTAMs are filled in, you choose the "
                                    "captain, and the flight is calculated. Files can also be dropped on this page.")
        self.package_btn.clicked.connect(self._import_package_dialog)
        fv.addWidget(self.package_btn)
        self.flight_search = QLineEdit()
        self.flight_search.setPlaceholderText("Search flight or airport")
        self.flight_search.setClearButtonEnabled(True)
        self.flight_search.textChanged.connect(self._filter_flights)
        fv.addWidget(self.flight_search)
        # operator 2026-12-24: a flight moves to the archive once its STA has passed (never a future flight)
        self.active_btn, self.archive_btn = QPushButton("Active"), QPushButton("Archive")
        self._list_group = QButtonGroup(self)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        for b_ in (self.active_btn, self.archive_btn):
            b_.setObjectName("Segment")
            b_.setCheckable(True)
            self._list_group.addButton(b_)
            seg.addWidget(b_, 1)
        self.active_btn.setChecked(True)
        self.active_btn.setToolTip("Flights until their STA has passed.")
        self.archive_btn.setToolTip("Flights whose STA has passed (still open / re-check / delete).")
        self._list_group.buttonClicked.connect(lambda _b: self.refresh_flights())
        self.refresh_list_btn = QPushButton()
        self.refresh_list_btn.setAccessibleName("Refresh")
        self.refresh_list_btn.setObjectName("RowButton")
        self.refresh_list_btn.setFixedWidth(30)
        self.refresh_list_btn.setToolTip("Refresh: look in the flight packages folder now (new / updated packages) "
                                         "and move flights to the archive. Also done every minute.")
        self.refresh_list_btn.clicked.connect(lambda: self.refresh_now())
        seg.addSpacing(6)
        seg.addWidget(self.refresh_list_btn)
        fv.addLayout(seg)
        self._button_icons()
        self.flight_list = QListWidget()
        self.flight_list.setObjectName("FlightList")
        self.flight_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.flight_list.itemClicked.connect(self._open_listed)
        # operator 2026-12-04: delete a saved flight here (right-click or the Delete key)
        self.flight_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.flight_list.customContextMenuRequested.connect(self._flight_menu)
        del_sc = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.flight_list)
        del_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        del_sc.activated.connect(lambda: self.delete_listed(self.flight_list.currentItem()))
        fv.addWidget(self.flight_list, 1)
        hint = QLabel("Click a flight to reopen and recalculate it. Right-click (or Delete key) to delete it.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        fv.addWidget(hint)
        outer.addWidget(fp)
        self.flights_panel = fp
        fp.hide()  # redesign 2026-12-24: the flights board (Home) is the list of flights

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        outer.addWidget(body, 1)

        # ---- header: flight, route, times, actions
        head = QFrame()
        head.setObjectName("BoardHead")
        head_v = QVBoxLayout(head)
        head_v.setContentsMargins(2, 0, 0, 0)
        head_v.setSpacing(6)
        hl = QHBoxLayout()
        hl.setSpacing(8)
        self.board_btn = QPushButton("\u2039  Today's flights")
        self.board_btn.setObjectName("BackLink")
        self.board_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.board_btn.setToolTip("Back to the flights board")
        self.board_btn.clicked.connect(lambda: self.main.navigate("Dashboard"))
        hl.addWidget(self.board_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addStretch(1)
        self.show_flights_btn = QPushButton("»  Flights")
        self.show_flights_btn.setToolTip("Show the flights list")
        self.show_flights_btn.clicked.connect(lambda: self._toggle_flights(True))
        self.show_flights_btn.hide()
        tv = QVBoxLayout()
        tv.setSpacing(1)
        self.sub_lbl = QLabel("No flight open")
        self.sub_lbl.setObjectName("BoardSub")
        self.route_lbl = QLabel("Dispatch Flow")
        self.route_lbl.setObjectName("BoardRoute")
        # header design B (operator 2026-12-26): route strip (STD / block / STA), aircraft card, tankering card
        from ..flight_header import InfoCard, RouteStrip
        kv_row = QHBoxLayout()
        kv_row.setSpacing(10)
        self.route_strip = RouteStrip()
        self.ac_card = InfoCard("AIRCRAFT")
        # tankering at the destination, always visible after Calculate (operator 2026-12-20); click = Temperature tab
        self.tank_card = InfoCard("TANKERING", "TankCard")
        self.tank_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tank_card.setMinimumWidth(210)
        self.tank_card.clicked.connect(lambda: self.info_tabs.setCurrentIndex(self._temp_tab_index))
        self.tank_card.hide()
        kv_row.addWidget(self.route_strip, 1)
        kv_row.addWidget(self.ac_card)
        kv_row.addWidget(self.tank_card)
        self.route_strip.hide()
        self.ac_card.hide()
        tv.addWidget(self.route_lbl)
        tv.addWidget(self.sub_lbl)
        tv.addSpacing(8)
        tv.addLayout(kv_row)
        head_v.addLayout(hl)
        head_v.addLayout(tv)
        self.edit_btn = QPushButton("Edit flight")
        self.edit_btn.clicked.connect(lambda: self.open_drawer())
        self.paste_btn = QPushButton("TAF / NOTAM...")
        self.paste_btn.setToolTip("Paste or edit the TAFs, NOTAMs and SNOWTAMs of the flight.")
        self.paste_btn.clicked.connect(lambda: self.open_drawer(self.wx))
        # operator 2026-11-30: are North Atlantic tracks available for this flight? (FAA NMS, OPR-NAT-001)
        self.nat_btn = QPushButton("NAT tracks")
        self.nat_btn.setToolTip("Download the current North Atlantic tracks (FAA) and check them for this flight.")
        self.nat_btn.clicked.connect(self.show_nat)
        self.calc_btn = QPushButton("Calculate")
        self.calc_btn.setObjectName("Primary")
        self.calc_btn.setToolTip("Download the latest TAFs of the flight airports into the TAF box, then calculate "
                                 "(opens the flight entry if empty).")
        self.calc_btn.clicked.connect(lambda: self.calculate_latest() if self._has_flight() else self.open_drawer())
        # operator 2026-12-14: re-check with the latest TAFs / NOTAMs, and the airports on one time axis
        self.recheck_btn = QPushButton("Re-check...")
        self.recheck_btn.setToolTip("Paste the latest TAFs / NOTAMs / SNOWTAMs and see what changes for this flight "
                                    "before you apply them.")
        self.recheck_btn.clicked.connect(lambda: self.open_recheck())
        self.timeline_btn = QPushButton("Timeline")
        self.timeline_btn.setToolTip("Every airport on one UTC time axis: when the flight needs it, the TAF periods "
                                     "and the NOTAMs, coloured by their effect.")
        self.timeline_btn.clicked.connect(lambda: self.open_timeline())
        # operator 2026-12-24: the flight package of the flight planning system (folder / files, or dropped here)
        self.summary_btn = QPushButton("Flight Summary")
        self.summary_btn.setToolTip("Weather, SIGMETs, SIGWX charts, winds, closures, NAT tracks and the dispatcher's "
                                    "message of the imported flight package.")
        self.summary_btn.clicked.connect(lambda: self.open_summary())
        self.summary_btn.setEnabled(False)
        self._package = None
        self._package_paths: list[str] = []
        self._package_key, self._package_mtime = "", 0.0   # identity in the packages folder (no double import)
        self._inbox_skip: dict = {}
        self.setAcceptDrops(True)
        # packages folder + archive move, every minute (operator 2026-12-24); first look shortly after start
        self._inbox_timer = QTimer(self)
        self._inbox_timer.setInterval(60_000)
        self._inbox_timer.timeout.connect(self._tick)
        self._inbox_timer.start()
        self._inbox_job = None
        self._inbox_poll = QTimer(self)                 # collects the packages read in the background
        self._inbox_poll.setInterval(500)
        self._inbox_poll.timeout.connect(self._poll_background_scan)
        QTimer.singleShot(1500, self._tick)
        for b_ in (self.recheck_btn, self.timeline_btn):
            b_.setEnabled(False)
        # redesign 2026-12-24: Edit / Re-check / NAT / More / Calculate; the timeline is on the page, the package
        # summary is a tab below; TAF / NOTAM, Flight Summary window and Timeline window are under 'More'
        self.more_btn = QPushButton("More")
        self.more_btn.setToolTip("TAF / NOTAM entry, the Flight Summary and Timeline windows, What would make it valid")
        more = QMenu(self.more_btn)
        self.more_btn.setMenu(more)
        self._more_actions = {
            "paste": more.addAction("TAF / NOTAM...", self.paste_btn.click),
            "summary": more.addAction("Flight Summary window", self.summary_btn.click),
            "timeline": more.addAction("Timeline window", self.timeline_btn.click),
            "whatif": more.addAction("What would make it valid...", lambda: self.open_whatif()),
        }
        more.aboutToShow.connect(self._update_more)
        # one grouped bar for the secondary actions, Calculate on its own (operator 2026-12-25, option A)
        self.seg_bar = QFrame()
        self.seg_bar.setObjectName("SegBar")
        sl = QHBoxLayout(self.seg_bar)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        segs = (self.edit_btn, self.recheck_btn, self.nat_btn, self.more_btn)
        for i, b_ in enumerate(segs):
            b_.setObjectName("SegButton")
            sl.addWidget(b_)
            if i < len(segs) - 1:
                d_ = QFrame()
                d_.setObjectName("SegDivider")
                d_.setFixedWidth(1)
                sl.addWidget(d_)
        self.more_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)   # chevron after the word
        self.recheck_btn.setText("Re-check")
        hl.addWidget(self.seg_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addSpacing(4)
        hl.addWidget(self.calc_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._button_icons()
        for b_ in (self.summary_btn, self.paste_btn, self.timeline_btn):
            b_.setParent(self)
            b_.hide()
        root.addWidget(head)

        # ---- verdict of the whole flight, with the next action
        self.verdict_bar = VerdictBar()
        self.verdict_lbl = QLabel("")
        self.verdict_lbl.setObjectName("Verdict")
        self.summary = QLabel("Press Edit flight to enter the flight.")
        self.summary.setWordWrap(True)
        self.verdict_bar.text_box.addWidget(self.verdict_lbl)
        self.verdict_bar.text_box.addWidget(self.summary, 1)
        self.verdict_find = QPushButton("Find EDTO airport...")
        self.verdict_find.setToolTip("Suggestions to replace the airport that is not suitable / not confirmed.")
        self.verdict_find.clicked.connect(self._verdict_action)
        self.verdict_bar.buttons.addWidget(self.verdict_find)
        self.verdict_find.hide()
        self.verdict_bar.set_status(None)
        # result of the last TAF download (Calculate / Generate TAFs), shown under the verdict (operator 2026-12-26)
        self._taf_state: Optional[dict] = None
        self.taf_note = QLabel("")
        self.taf_note.setObjectName("TafNote")
        self.taf_note.setWordWrap(True)
        self.taf_note.setTextFormat(Qt.TextFormat.RichText)
        self.taf_note.hide()
        self.verdict_bar.layout().insertWidget(1, self.taf_note)

        # ---- airports of the route: timeline (operator 2026-12-04, 'Route timeline') or table, switchable
        table = QFrame()
        table.setObjectName("RouteTable")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        tl.addWidget(RouteHeader())
        self.strip = QWidget()
        self.strip.setStyleSheet("background: transparent;")
        self.strip_lay = QVBoxLayout(self.strip)
        self.strip_lay.setContentsMargins(0, 0, 0, 0)
        self.strip_lay.setSpacing(0)
        self.strip_sa = QScrollArea()
        self.strip_sa.setWidgetResizable(True)
        self.strip_sa.setWidget(self.strip)
        self.strip_sa.setFrameShape(QFrame.Shape.NoFrame)
        self.strip_sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.strip_sa.setStyleSheet("QScrollArea { background: transparent; }")
        tl.addWidget(self.strip_sa, 1)
        self.route_table = table
        tframe = QFrame()
        tframe.setObjectName("RouteTable")
        tfl = QVBoxLayout(tframe)
        tfl.setContentsMargins(14, 8, 14, 8)
        # route view: the compact route timeline (operator 2026-12-24: the airport timeline on the page was not
        # clear - back to this one; the detailed airport timeline stays in More > Timeline window)
        self.timeline = RouteTimeline()
        self.timeline.clicked.connect(self.select_airport)
        tfl.addWidget(self.timeline)
        from ..flight_timeline import FlightTimeline
        self.flight_tl = FlightTimeline()  # not shown (kept for 'Show on timeline' / tests of the airport lanes)
        self.flight_tl.setParent(self)
        self.flight_tl.hide()
        self.tl_empty = QLabel("")
        self.tl_empty.hide()
        self.timeline_frame = tframe
        self.route_stack = QStackedWidget()
        self.route_stack.addWidget(tframe)
        self.route_stack.addWidget(table)
        route_box = QWidget()
        rb = QVBoxLayout(route_box)
        rb.setContentsMargins(0, 0, 0, 0)
        rb.setSpacing(6)
        rh = QHBoxLayout()
        rh.setSpacing(0)
        self.route_title = QLabel("ROUTE TIMELINE (UTC)  ·  click an airport for its weather, NOTAMs and minima")
        self.route_title.setObjectName("ListHead")
        rh.addWidget(self.route_title)
        rh.addStretch(1)
        self.view_timeline = QPushButton("Timeline")
        self.view_table = QPushButton("Table")
        self.view_group = QButtonGroup(self)
        for k, b_ in enumerate((self.view_timeline, self.view_table)):
            b_.setObjectName("Segment")
            b_.setCheckable(True)
            self.view_group.addButton(b_, k)
            rh.addWidget(b_)
        self.view_timeline.setToolTip("Weather windows of the airports on a UTC time axis (click a bar)")
        self.view_table.setToolTip("Airports as a table with required / forecast values")
        self.view_group.idClicked.connect(lambda k: self.set_route_view("timeline" if k == 0 else "table"))
        rb.addLayout(rh)
        rb.addWidget(self.route_stack, 1)
        self.route_box = route_box

        # ---- detail of the selected airport (operator 2026-12-04, 'Result 1 + checklist'): verdict, value tiles and
        #      the steps of the minimum | the checklist; TAF / NOTAMs / Checks / Approaches / Calculation tabs below
        det = QFrame()
        det.setObjectName("DetailPane")
        dv = QVBoxLayout(det)
        dv.setContentsMargins(18, 12, 18, 10)
        dv.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(18)
        left = QWidget()
        left.setObjectName("DetailLeft")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        self.d_title = QLabel("")
        self.d_title.setObjectName("DetailTitle")
        self.d_title.setTextFormat(Qt.TextFormat.RichText)
        self.d_title.setWordWrap(True)
        self.d_sub = QLabel("")
        self.d_sub.setObjectName("Muted")
        self.d_sub.setWordWrap(True)
        self.gauge_box = QHBoxLayout()  # value tiles: forecast against required
        self.gauge_box.setSpacing(10)
        self.ladder_box = QHBoxLayout()  # steps of the required minimum
        self.ladder_box.setSpacing(6)
        self.d_action = QLabel("")
        self.d_action.setObjectName("Action")
        self.d_action.setTextFormat(Qt.TextFormat.RichText)
        self.d_action.setWordWrap(True)
        self.d_action.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                              | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.d_action.linkActivated.connect(self._toggle_action)
        self._action_expanded = False
        # operator 2026-12-04: choose another saved approach for this airport straight from the result
        self.d_use = QPushButton("Change approach ▾")
        self.d_use.setToolTip("Use another saved approach for this airport (or back to the recommended one), "
                              "then recalculate. Not usable approaches are listed greyed with the reason.")
        self.d_use_menu = QMenu(self.d_use)
        self.d_use.setMenu(self.d_use_menu)
        # operator 2026-12-04: the Jeppesen chart of the approach used, from the result panel
        self.d_chart = QPushButton("Show chart")
        self.d_chart.setToolTip("Jeppesen chart of the approach used for this airport (trip kit on this PC)")
        self.d_chart.clicked.connect(self._chart_for_selected)
        self.d_enter = QPushButton("Enter approach...")
        self.d_enter.clicked.connect(lambda: self._approach_for_selected("enter"))
        self.d_edit = QPushButton("Edit approach...")
        self.d_edit.clicked.connect(lambda: self._approach_for_selected("edit"))
        # operator 2026-11-30: from the result, find a replacement for the selected EDTO airport / alternate
        self.d_find = QPushButton("Find a new EDTO airport...")
        self.d_find.setToolTip("Authorised airports that can replace this one (same suggestions as in the flight "
                               "entry); the one you choose takes its place.")
        self.d_find.clicked.connect(self.find_replacement)
        ll.addWidget(self.d_title)
        ll.addWidget(self.d_sub)
        ll.addWidget(self.d_action)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        for b_ in (self.d_use, self.d_chart, self.d_enter, self.d_edit, self.d_find):
            b_.setObjectName("RowButton")
            btn_row.addWidget(b_)
        btn_row.addStretch(1)
        self.d_calc = QPushButton("Full calculation")
        self.d_calc.setObjectName("LinkButton")
        self.d_calc.setToolTip("How the required minimum was built, step by step (Calculation tab)")
        self.d_calc.clicked.connect(lambda: self.info_tabs.setCurrentWidget(self.detail))
        btn_row.addWidget(self.d_calc)
        ll.addLayout(btn_row)
        ll.addLayout(self.gauge_box)
        ll.addLayout(self.ladder_box)
        ll.addStretch(1)
        right = QFrame()
        right.setObjectName("CheckPanel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(16, 0, 0, 0)
        rl.setSpacing(0)
        ch = QHBoxLayout()
        cl = QLabel("CHECKS")
        cl.setObjectName("ListHead")
        ch.addWidget(cl)
        ch.addStretch(1)
        self.check_count = QLabel("")
        self.check_count.setObjectName("Muted")
        ch.addWidget(self.check_count)
        rl.addLayout(ch)
        self.check_box = QVBoxLayout()
        self.check_box.setSpacing(0)
        rl.addLayout(self.check_box)
        self.passed_btn = QPushButton("")
        self.passed_btn.setObjectName("LinkButton")
        self.passed_btn.setCheckable(True)
        self.passed_btn.setChecked(True)  # operator 2026-12-04: the whole checklist is shown, passed items too
        self.passed_btn.toggled.connect(lambda _on: self._fill_checklist(self.rows[self.sel])
                                        if 0 <= self.sel < len(self.rows) else None)
        rl.addWidget(self.passed_btn, 0, Qt.AlignmentFlag.AlignLeft)
        rl.addStretch(1)
        self.check_panel = right
        top.addWidget(left, 3)
        top.addWidget(right, 2)
        dv.addLayout(top)
        # TAF of the selected airport, groups in force during its window highlighted (operator 2026-11-17)
        # TAF / NOTAMs / Checks as tabs: each list gets the full height (operator 2026-11-18)
        self.info_tabs = QTabWidget()
        self.taf_view = QTextBrowser()
        self.taf_view.setPlaceholderText("Select an airport to see its TAF.")
        self.notam_view = QTextBrowser()
        self.notam_view.setPlaceholderText("Select an airport to see the NOTAMs relevant for dispatch.")
        self.notam_view.setOpenLinks(False)
        # compact list (operator 2026-12-26): the lines are links - no underline (Qt ignores it on the <a> itself)
        self.notam_view.document().setDefaultStyleSheet("a { text-decoration: none; }")
        self.notam_view.anchorClicked.connect(self._notam_link)
        self.checks_view = QTextBrowser()
        self.checks_view.setOpenLinks(False)
        self.checks_view.anchorClicked.connect(self._check_link)
        self.checks_view.setPlaceholderText("Select an airport to see why it got its result and what to check.")
        self.approaches_view = QTextBrowser()
        self.approaches_view.setPlaceholderText("Select an airport to see all its approaches and which are usable.")
        self.approaches_view.setOpenLinks(False)
        self.approaches_view.anchorClicked.connect(self._approach_link)
        self.detail = QTextBrowser()
        self.detail.setPlaceholderText("Select an airport to see how its minima were built.")
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self._detail_link)
        self.full_calc = False  # summary by default; 'Show full calculation' switches to the audit table
        # NOTAMs tab: the list with a filter of the kinds to show above it (operator 2026-12-25)
        self.notam_tab = QWidget()
        ntv = QVBoxLayout(self.notam_tab)
        ntv.setContentsMargins(0, 4, 0, 0)
        ntv.setSpacing(4)
        nrow = QHBoxLayout()
        nrow.setContentsMargins(6, 0, 6, 0)
        self.notam_filter_btn = QPushButton()
        self.notam_filter_btn.setToolTip("Tick the kinds of NOTAMs to list. CAUTION NOTAMs are always listed; the "
                                         "checks and the items to review are not changed by the filter.")
        self.notam_filter_menu = QMenu(self.notam_filter_btn)
        self.notam_filter_btn.setMenu(self.notam_filter_menu)
        self._build_notam_filter()
        nrow.addWidget(self.notam_filter_btn)
        nrow.addStretch(1)
        ntv.addLayout(nrow)
        ntv.addWidget(self.notam_view, 1)
        for w, title in ((self.taf_view, "TAF"), (self.notam_view, "NOTAMs"), (self.checks_view, "Checks"),
                         (self.approaches_view, "Approaches"), (self.detail, "Calculation")):
            w.setObjectName("DetailCalc")
            self.info_tabs.addTab(self.notam_tab if w is self.notam_view else w, title)
        self._temp_tab = self._build_temp_tab()
        self.info_tabs.addTab(self._temp_tab, "Temperature")
        # the flight package summary (SIGWX, winds, closures, ...) as a tab of the flight (redesign 2026-12-24);
        # read when the tab is opened (a package takes seconds to read)
        self._pkg_holder = QWidget()
        QVBoxLayout(self._pkg_holder).setContentsMargins(0, 0, 0, 0)
        self._pkg_view_for: tuple = ()
        # the first tab (operator 2026-12-25); shown only when the flight has a package
        self.info_tabs.insertTab(0, self._pkg_holder, "Flight package")
        self.info_tabs.setTabVisible(0, False)
        self.info_tabs.setCurrentWidget(self.taf_view)
        self.info_tabs.currentChanged.connect(self._tab_shown)
        # 'Larger view': hide the timeline / table so the tabs get the full height (operator 2026-12-04)
        self.expand_btn = QPushButton("Larger view")
        self.expand_btn.setObjectName("RowButton")
        self.expand_btn.setCheckable(True)
        self.expand_btn.setToolTip("Hide the route timeline and the left column to give the airport the whole screen. "
                                   "Click again to show them.")
        self.expand_btn.toggled.connect(self._toggle_large)
        self.info_tabs.setCornerWidget(self.expand_btn, Qt.Corner.TopRightCorner)
        dv.addWidget(self.info_tabs, 1)
        # layout A (operator 2026-12-25): the route timeline across the top; below it the LEFT column (verdict with
        # the NO-GO reasons, the airports of the flight, advice) and on the RIGHT the chosen airport with its tabs -
        # always on screen, no page scrolling to reach the TAF / NOTAMs
        det.setMinimumHeight(420)
        self.det_frame = det
        left_col = QWidget()
        left_col.setObjectName("FlowContent")
        cl_ = QVBoxLayout(left_col)
        cl_.setContentsMargins(0, 0, 6, 0)
        cl_.setSpacing(10)
        cl_.addWidget(self.verdict_bar)
        # the airports of the flight, each once, with the items to review and a 'Reviewed' tick
        self.review_frame = QFrame()
        self.review_frame.setObjectName("Card")
        rv_ = QVBoxLayout(self.review_frame)
        rv_.setContentsMargins(12, 10, 12, 8)
        rv_.setSpacing(0)
        self.review_frame.hide()
        self.review_ticks: dict = {}
        self._airport_rows: dict = {}
        cl_.addWidget(self.review_frame)
        cl_.addStretch(1)
        self.body_sa = QScrollArea()
        self.body_sa.setObjectName("FlowScroll")
        self.body_sa.setWidgetResizable(True)
        self.body_sa.setFrameShape(QFrame.Shape.NoFrame)
        self.body_sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_sa.setWidget(left_col)
        self.body_sa.setStyleSheet("QScrollArea#FlowScroll, QWidget#FlowContent { background: transparent; }")
        self.body_sa.setMinimumWidth(330)
        self.flow_split = QSplitter(Qt.Orientation.Horizontal)
        self.flow_split.setChildrenCollapsible(False)
        self.flow_split.addWidget(self.body_sa)
        self.flow_split.addWidget(det)
        self.flow_split.setStretchFactor(0, 0)
        self.flow_split.setStretchFactor(1, 1)
        self.flow_split.setSizes([400, 900])
        content = QWidget()
        content.setObjectName("FlowContent")
        content.setStyleSheet("QWidget#FlowContent { background: transparent; }")
        vl_ = QVBoxLayout(content)
        vl_.setContentsMargins(0, 0, 0, 0)
        vl_.setSpacing(10)
        vl_.addWidget(route_box)
        vl_.addWidget(self.flow_split, 1)
        root.addWidget(content, 1)
        self.d_use.hide()
        self.d_chart.hide()
        self.d_enter.hide()
        self.d_edit.hide()
        self.d_find.hide()
        self.check_panel.hide()

        # ---- drawer with every input (the previous form)
        form = QWidget()
        fl = QVBoxLayout(form)
        # 0 ATC flight plan (operator 2026-11-18): fills the flight; times stay for the dispatcher
        g0 = QGroupBox("AFP - paste the ATC flight plan to fill the flight (optional)")
        v0 = QVBoxLayout(g0)
        self.afp = QPlainTextEdit()
        self.afp.setPlaceholderText("(FPL-XY123-IS -XY10/H-... -XDMA2230 -N0470F350 ABCDE ... -XDMB1139 XDMC "
                                    "-... REG/XXABC RALT/XDMD) - fictional example - drawn on the EDTO Map as soon as it is pasted.")
        self.afp.setMinimumHeight(170)  # its own step (redesign 2026-12-04): room for a whole AFP
        # a pasted AFP goes to the EDTO Map and is drawn there at once (operator 2026-11-20)
        self._afp_timer = QTimer(self)
        self._afp_timer.setSingleShot(True)
        self._afp_timer.setInterval(700)
        self._afp_timer.timeout.connect(self.send_afp_to_map)
        self.afp.textChanged.connect(self._afp_timer.start)
        fill = QPushButton("Fill from AFP")
        fill.setToolTip("Fills flight number, departure, destination, STD (off-blocks, item 13 + DOF) and STA "
                        "(STD + EET, no taxi time), registration (aircraft type), destination alternates and RALT "
                        "EDTO airports, and sends the route to the EDTO Map. The EDTO WX windows are not filled.")
        fill.clicked.connect(self.fill_from_afp)
        self.afp_note = QLabel("")
        self.afp_note.setObjectName("Muted")
        self.afp_note.setWordWrap(True)
        v0.addWidget(self.afp)
        v0.addLayout(self._hl(fill, self.afp_note))
        fl.addWidget(g0)
        # 1 flight
        g1 = QGroupBox("1  Flight")
        self.dep = QLineEdit()
        self.dest = QLineEdit()
        for w in (self.dep, self.dest):
            w.setMaxLength(4)
            w.setPlaceholderText("ICAO")
            w.editingFinished.connect(self._refresh_airports)
        # destination row in step 5 as soon as 4 letters are typed (or removed) - not only when the field is left
        self.dest.textChanged.connect(lambda t: self._refresh_airports() if len(t.strip()) in (0, 4) else None)
        self.aircraft = QComboBox()
        self.reg = QLineEdit()
        self.reg.setPlaceholderText("e.g. ZZ-AAA")
        self.reg.editingFinished.connect(self._reg_entered)
        self.reg.editingFinished.connect(self._refresh_edto_choices)
        self.std = _dt_edit(10)
        self.sta = _dt_edit(14)
        self.std.setToolTip("Departure time used (ETD if known, otherwise STD), UTC.")
        self.sta.setToolTip("Arrival time used (ETA if known, otherwise STA), UTC. Destination alternates: +/- 1 h.")
        # captain: an explicit choice, no default (operator 2026-11-21, Q37 - a forgotten tick gave the lower minima)
        self.captain = QComboBox()
        self.captain.addItem("- select -", "")
        self.captain.addItem("Experienced", "EXPERIENCED")
        self.captain.addItem("Inexperienced (OM-A 6.1.4)", "INEXPERIENCED")
        self.captain.setToolTip("Required. Inexperienced captain (OM-A 6.1.4): higher minima, crosswind 25 kt, "
                                "no CAT II/III and no VIS/RVR conversion (OM-A 10.1.5.2.10).")
        self.flight_no = QLineEdit()
        self.flight_no.setMaxLength(12)
        self.flight_no.setPlaceholderText("e.g. XY123 (optional)")
        # step layout (redesign 'New flight 1', 2026-12-04): labels above the fields, three columns
        f1 = QGridLayout()
        f1.setHorizontalSpacing(16)
        f1.setVerticalSpacing(14)
        g1.setLayout(f1)
        self.flight_time = QLabel("-")
        self.flight_time.setObjectName("ReadOnlyField")
        self.std.dateTimeChanged.connect(self._show_flight_time)
        self.sta.dateTimeChanged.connect(self._show_flight_time)
        for k, (label, w) in enumerate((("Flight number", self.flight_no), ("Departure", self.dep),
                                        ("Destination", self.dest), ("Aircraft type", self.aircraft),
                                        ("Registration", self.reg), (None, None),
                                        ("STD / ETD (UTC)", self.std), ("STA / ETA (UTC)", self.sta),
                                        ("Flight time", self.flight_time))):
            if w is not None:
                f1.addWidget(_field(label, w), k // 3, k % 3)
        for col in range(3):
            f1.setColumnStretch(col, 1)
        # captain: two large choices; the (hidden) combo keeps the value - no default (Q37)
        self.captain_lbl = QLabel("Captain")
        self.captain_lbl.setObjectName("FieldLabel")
        f1.addWidget(self.captain_lbl, 3, 0, 1, 3)
        self.cap_exp = QRadioButton("Experienced\nStandard company minima")
        self.cap_inexp = QRadioButton("Inexperienced (OM-A 6.1.4)\nHigher minima, crosswind 25 kt, no CAT II/III")
        self.cap_group = QButtonGroup(self)
        for k, b_ in enumerate((self.cap_exp, self.cap_inexp)):
            b_.setObjectName("ChoiceCard")
            b_.setToolTip(self.captain.toolTip())
            self.cap_group.addButton(b_, k + 1)
        self.cap_group.idToggled.connect(lambda i, on: on and self.captain.setCurrentIndex(i))
        f1.addLayout(self._hl(self.cap_exp, self.cap_inexp), 4, 0, 1, 3)
        # dispatcher: required on every flight (operator 2026-12-13)
        self.dispatcher_lbl = QLabel("Dispatcher")
        self.dispatcher_lbl.setObjectName("FieldLabel")
        f1.addWidget(self.dispatcher_lbl, 5, 0, 1, 3)
        self.dispatcher = QLineEdit()
        self.dispatcher.setMaxLength(60)
        self.dispatcher.setPlaceholderText("Your name (required)")
        self.dispatcher.setToolTip("Required: the dispatcher who prepares this flight. Saved with the flight and "
                                   "shown on the report.")
        self.dispatcher.setText(DEFAULT_DISPATCHER)
        self.dispatcher.textChanged.connect(self._style_dispatcher)
        f1.addWidget(self.dispatcher, 6, 0, 1, 1)
        # Vref: USA / Canada approach category (operator sheet OPR-USCAN-001, 2026-12-16)
        self.vref = QLineEdit()
        self.vref.setMaxLength(3)
        self.vref.setPlaceholderText("kt - USA / Canada flights")
        self.vref.setValidator(QIntValidator(60, 250, self))
        self.vref.setToolTip("Planned landing Vref (kt). USA / Canada airports: Vref up to 140 kt = approach "
                             "category C, above 140 kt = category D (operator USA / Canada sheet). Not entered: "
                             "the aircraft category is used and the flight shows an item to check.")
        vref_lbl = QLabel("Vref (kt)")
        vref_lbl.setObjectName("FieldLabel")
        f1.addWidget(vref_lbl, 5, 1, 1, 1)
        f1.addWidget(self.vref, 6, 1, 1, 1)
        self._style_dispatcher()
        self.captain.hide()
        self.captain.currentIndexChanged.connect(self._style_captain)
        self._style_captain()
        self._show_flight_time()
        fl.addWidget(g1)
        # 2 destination alternates
        g2 = QGroupBox("2  Destination alternates (window = arrival +/- 1 h)")
        v2 = QVBoxLayout(g2)
        self.alt_in = QLineEdit()
        self.alt_in.setMaxLength(4)
        self.alt_in.setPlaceholderText("ICAO")
        self.alt_in.returnPressed.connect(self._add_alt)
        add_a, rem_a = QPushButton("+ Add"), QPushButton("Remove selected")
        add_a.setObjectName("Primary")
        add_a.clicked.connect(self._add_alt)
        rem_a.clicked.connect(self._rem_alt)
        self.suggest_alt_btn = QPushButton("Suggest alternates...")
        self.suggest_alt_btn.setToolTip("Authorised airports near the destination, checked with TAFs downloaded "
                                        "online (aviationweather.gov). You choose which to add.")
        self.suggest_alt_btn.clicked.connect(lambda: self.suggest_edto(roles=("ALTN",)))
        v2.addWidget(self._add_row("Add an alternate:", self.alt_in, add_a, rem_a))
        self.alt_list = QListWidget()
        self.alt_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v2.addWidget(self.alt_list)
        v2.addLayout(self._hl(self.suggest_alt_btn, None))
        fl.addWidget(g2)
        # 3 en-route airports: EDTO 120 min (180 min for the registrations of OPR-EDTO180-001, operator 2026-12-06);
        # 60 min circles are NOT EDTO
        g3 = QGroupBox("3  En-route airports (EDTO 120 / 180 min; 60 min = not EDTO)")
        e3 = QVBoxLayout(g3)
        self.edto_in = QLineEdit()
        self.edto_in.setMaxLength(4)
        self.edto_in.setPlaceholderText("ICAO")
        self.edto_kind = QComboBox()
        self._kind_chosen = False  # the dispatcher picked the type by hand: kept (default 180 min, 2026-12-19)
        self._fill_kinds(self.edto_kind, "EDTO")
        self.edto_kind.activated.connect(lambda _i: setattr(self, "_kind_chosen", True))
        self.edto_from, self.edto_to = QLineEdit(), QLineEdit()
        for w in (self.edto_from, self.edto_to):
            w.setPlaceholderText("HHMM")
            w.setMaxLength(4)
            w.setMaximumWidth(60)
        add_e = QPushButton("+ Add")
        add_e.setObjectName("Primary")
        add_e.clicked.connect(self._add_edto)
        self.edto_in.returnPressed.connect(self._add_edto)
        # operator 2026-12-13: 'Remove selected' was off the right edge and a row was hard to select - each row has
        # its own remove button; 'Clear all' empties the list
        self.clear_edto_btn = QPushButton("Clear all")
        self.clear_edto_btn.setToolTip("Remove every en-route / EDTO airport of this flight")
        self.clear_edto_btn.clicked.connect(self.clear_edto)
        # operator 2026-11-29: suggest other EDTO airports from the authorised list, with downloaded TAFs (OPR-WXN-001)
        self.suggest_btn = QPushButton("Suggest EDTO airports...")
        self.suggest_btn.setToolTip("Authorised airports within the 120 min distance of the route, checked with TAFs "
                                    "downloaded online (aviationweather.gov). You choose which to add.")
        self.suggest_btn.clicked.connect(lambda: self.suggest_edto())
        # operator 2026-12-05: 60-min en-route airports (not EDTO) from the authorised list as well
        self.suggest60_btn = QPushButton("Suggest 60-min airports...")
        self.suggest60_btn.setToolTip("Authorised airports within the 60 min distance of the route (en-route "
                                      "airports, not EDTO), checked with TAFs downloaded online (aviationweather.gov). "
                                      "You choose which to add.")
        self.suggest60_btn.clicked.connect(lambda: self.suggest_edto(roles=("60 MIN",)))
        e3.addWidget(self._add_row("Add an airport:", self.edto_in, self.edto_kind, QLabel("WX"), self.edto_from,
                                   QLabel("-"), self.edto_to, add_e, None))
        self.edto_table = QTableWidget(0, 5)
        self.edto_table.setHorizontalHeaderLabels(["Airport", "Type", "From (Z)", "To (Z)", ""])
        self.edto_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.edto_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.edto_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.edto_table.verticalHeader().setVisible(False)
        # rows tall enough for the type list and the Remove button (_fit_lists uses this height)
        vh = self.edto_table.verticalHeader()
        vh.setDefaultSectionSize(max(vh.defaultSectionSize(), self.edto_table.fontMetrics().height() + 18))
        # as tall as its rows - every airport visible without scrolling (operator 2026-11-29); see _fit_lists
        self.edto_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edto_table.itemChanged.connect(lambda _i: self._refresh_airports())
        e3.addWidget(self.edto_table)
        # operator 2026-12-24: the flight package's EDTO page ('CRITICAL FUEL SCENARIO') fills the airports + windows
        self.edto_page_btn = QPushButton("Import EDTO page...")
        self.edto_page_btn.setToolTip("Open the EDTO page of the flight package (PDF or text, or the whole package): "
                                      "the EDTO airports, their weather windows and the rule (120 / 180 min) are "
                                      "filled in. Airports already listed get the page's window.")
        self.edto_page_btn.clicked.connect(self._import_edto_page)
        self.edto_page_note = QLabel("")
        self.edto_page_note.setObjectName("Muted")
        self.edto_page_note.setWordWrap(True)
        self.edto_page_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.edto_page_note.hide()
        e3.addWidget(self.edto_page_note)
        e3.addLayout(self._hl(self.edto_page_btn, self.suggest_btn, self.suggest60_btn, None, self.clear_edto_btn))
        fl.addWidget(g3)
        # 4 TAF and NOTAM - separate boxes (operator 2026-11-17)
        g4 = QGroupBox("4  TAF and NOTAM (each box: all airports)")
        v4 = QVBoxLayout(g4)
        v4.addWidget(QLabel("TAF"))
        self.wx = QPlainTextEdit()
        self.wx.setPlaceholderText("TAFs - several airports, any order. Company format (header, runway line, FT) is "
                                   "understood. METARs (SA) are ignored - only the TAF is used.")
        self.wx.setMinimumHeight(200)
        v4.addWidget(self.wx)
        imp_taf = QPushButton("Import TAFs from .txt / .pdf file...")
        imp_taf.setToolTip("Load a text or PDF file with the TAFs (several airports). Added below what is already in "
                           "the box. Scanned PDFs (images) cannot be read.")
        imp_taf.clicked.connect(self._import_tafs)
        # operator 2026-11-30: download the latest TAFs of the flight's airports (aviationweather.gov, OPR-WXN-001)
        gen_taf = QPushButton("Generate TAFs (online)")
        gen_taf.setToolTip("Download the most recent TAF of every airport of this flight (departure, destination, "
                           "alternates, en-route) from aviationweather.gov and add them below, with their source line.")
        gen_taf.clicked.connect(lambda: self.generate_tafs())
        clr_taf = QPushButton("Clear TAFs")
        clr_taf.clicked.connect(self.wx.clear)
        v4.addLayout(self._hl(imp_taf, gen_taf, clr_taf))
        v4.addWidget(QLabel("NOTAM"))
        self.notam_box = QPlainTextEdit()
        self.notam_box.setPlaceholderText("NOTAMs - several airports, any order (assigned by their A) location). "
                                          "Leave empty if not checked; type NIL only if checked and none exist.")
        self.notam_box.setMinimumHeight(160)
        v4.addWidget(self.notam_box)
        imp = QPushButton("Import NOTAMs from .txt / .pdf file...")
        imp.setToolTip("Load a text or PDF file with the NOTAMs (several airports). Added below what is already in the "
                       "box. Scanned PDFs (images) cannot be read.")
        imp.clicked.connect(self._import_notams)
        clr = QPushButton("Clear NOTAMs")
        clr.clicked.connect(self.notam_box.clear)
        v4.addLayout(self._hl(imp, clr))
        # runway condition (operator 2026-12-14): SNOWTAMs pasted above are read; a code can also be entered
        v4.addWidget(QLabel("Runway condition (RWYCC)"))
        self.snowtam_lbl = QLabel("")
        self.snowtam_lbl.setWordWrap(True)
        v4.addWidget(self.snowtam_lbl)
        self.rwycc_icao = QLineEdit()
        self.rwycc_icao.setPlaceholderText("ICAO")
        self.rwycc_icao.setMaxLength(4)
        self.rwycc_icao.setFixedWidth(80)
        self.rwycc_rwy = QLineEdit()
        self.rwycc_rwy.setPlaceholderText("RWY e.g. 09L")
        self.rwycc_rwy.setMaxLength(3)
        self.rwycc_rwy.setFixedWidth(110)
        self.rwycc_codes = QLineEdit()
        self.rwycc_codes.setPlaceholderText("RWYCC e.g. 5/5/4")
        self.rwycc_codes.setFixedWidth(130)
        self.rwycc_codes.returnPressed.connect(self._add_rwycc)
        add_rc = QPushButton("+ Add")
        add_rc.clicked.connect(self._add_rwycc)
        v4.addWidget(self._add_row("Reported:", self.rwycc_icao, self.rwycc_rwy, self.rwycc_codes, add_rc, None))
        self.rwycc_table = QTableWidget(0, 4)
        self.rwycc_table.setHorizontalHeaderLabels(["Airport", "Runway", "RWYCC (thirds)", ""])
        self.rwycc_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rwycc_table.verticalHeader().setVisible(False)
        self.rwycc_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rwycc_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rwycc_table.setToolTip("Runway condition codes you received (e.g. from ATIS or the airport). Used "
                                    "instead of a SNOWTAM for that runway, and only when lower than the code "
                                    "assumed from the weather (crosswind limits).")
        self.rwycc_table.hide()
        v4.addWidget(self.rwycc_table)
        self.notam_box.textChanged.connect(self._show_snowtams)
        self.wx.textChanged.connect(self._show_snowtams)
        self._show_snowtams()
        fl.addWidget(g4)
        # 5 approaches
        g5 = QGroupBox("5  Approach per airport")
        v5 = QVBoxLayout(g5)
        self.ap_table = QTableWidget(0, 4)
        self.ap_table.setHorizontalHeaderLabels(["Airport", "Role", "Approach (chart minima)", ""])
        hh = self.ap_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.ap_table.verticalHeader().setVisible(False)
        self.ap_table.setMinimumHeight(220)
        v5.addWidget(self.ap_table)
        new_ap = QPushButton("Enter approach...")
        new_ap.setToolTip("Enter a new approach for the selected airport.")
        new_ap.clicked.connect(self._enter_approach)
        edit_ap = QPushButton("Edit approach...")
        edit_ap.setToolTip("Edit the approach chosen for the selected airport.")
        edit_ap.clicked.connect(self._edit_approach)
        del_ap = QPushButton("Delete approach")
        del_ap.setToolTip("Delete the approach chosen for the selected airport from the Approach Minima Database.")
        del_ap.clicked.connect(self._delete_approach)
        v5.addLayout(self._hl(new_ap, edit_ap, del_ap))
        # ---- flight entry: a step-by-step window over the whole application (redesign 'New flight 1',
        # operator 2026-12-04). Every field of the previous side panel, one section per step; any step can be opened.
        review = QWidget()
        rv = QVBoxLayout(review)
        rv.setContentsMargins(0, 0, 0, 0)
        self.review = QTextBrowser()
        self.review.setObjectName("Review")
        self.review.setOpenLinks(False)
        self.review.anchorClicked.connect(lambda u: self.go_step(int(u.toString().split(":")[1])))
        rv.addWidget(self.review)
        self.steps = [
            ("Flight plan (AFP)", "Optional - paste the ATC flight plan to fill the flight.", g0),
            ("Flight", "Route, aircraft, times, captain and dispatcher.", g1),
            ("Destination alternates", "Window = arrival +/- 1 h.", g2),
            ("En-route / EDTO airports", "EDTO 120 min (180 min for approved aircraft); 60 min = not EDTO. WX window "
                                         "in UTC (HHMM).", g3),
            ("TAF and NOTAM", "Each box takes all airports, in any order. The raw text is kept.", g4),
            ("Approaches", "Approach per airport - the chart minima used for the calculation.", g5),
            ("Review and calculate", "Check the flight, then press Calculate.", review),
        ]
        host = self.main if isinstance(self.main, QWidget) else self
        self.shade = Shade(host)
        self.shade.clicked.connect(self.close_drawer)
        self.drawer = QFrame(host)
        self.drawer.setObjectName("FlightDialog")
        dlay = QHBoxLayout(self.drawer)
        dlay.setContentsMargins(0, 0, 0, 0)
        dlay.setSpacing(0)
        nav = QFrame()
        nav.setObjectName("StepNav")
        nav.setFixedWidth(258)
        nv = QVBoxLayout(nav)
        nv.setContentsMargins(14, 22, 14, 16)
        nv.setSpacing(6)
        self.dlg_kind = QLabel("NEW FLIGHT")
        self.dlg_kind.setObjectName("ListHead")
        self.dlg_kind.setContentsMargins(10, 0, 0, 6)
        nv.addWidget(self.dlg_kind)
        self.step_list = QListWidget()
        self.step_list.setObjectName("StepList")
        self.step_list.setItemDelegate(StepDelegate(self.step_list))
        self.step_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.step_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.step_list.setMouseTracking(True)
        for k, (title, _hint, _w) in enumerate(self.steps):
            it = QListWidgetItem(title)
            it.setData(STEP_NO, k + 1)
            self.step_list.addItem(it)
        nv.addWidget(self.step_list, 1)
        tip = QLabel("Any step can be opened at any time. Calculate when the flight is complete.")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        tip.setContentsMargins(10, 0, 6, 0)
        nv.addWidget(tip)
        dlay.addWidget(nav)
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(0)
        hdr = QFrame()
        hdr.setObjectName("DialogHead")
        dh = QHBoxLayout(hdr)
        dh.setContentsMargins(28, 18, 20, 16)
        dh.setSpacing(12)
        tvb = QVBoxLayout()
        tvb.setSpacing(1)
        self.step_count = QLabel("")
        self.step_count.setObjectName("Muted")
        self.step_title = QLabel("")
        self.step_title.setObjectName("DrawerTitle")
        self.step_hint = QLabel("")
        self.step_hint.setObjectName("Muted")
        self.step_hint.setWordWrap(True)
        tvb.addWidget(self.step_count)
        tvb.addWidget(self.step_title)
        tvb.addWidget(self.step_hint)
        dh.addLayout(tvb, 1)
        self.dlg_route = QLabel("")
        self.dlg_route.setObjectName("RouteChip")
        dh.addWidget(self.dlg_route, 0, Qt.AlignmentFlag.AlignTop)
        close = QPushButton("Close")
        close.setToolTip("Close (Esc). Everything entered is kept.")
        close.clicked.connect(self.close_drawer)
        dh.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        bv.addWidget(hdr)
        self.step_stack = QStackedWidget()
        for _t, _h, w in self.steps:
            if isinstance(w, QGroupBox):
                w.setTitle("")
                w.setObjectName("StepBox")
            holder = QWidget()
            hv = QVBoxLayout(holder)
            hv.setContentsMargins(28, 18, 28, 18)
            hv.addWidget(w, 1 if w is review else 0)
            if w is not review:
                hv.addStretch(1)
            sa = FormScrollArea()
            sa.setWidget(holder)
            self.step_stack.addWidget(sa)
        bv.addWidget(self.step_stack, 1)
        foot_w = QFrame()
        foot_w.setObjectName("DialogFoot")
        foot = QHBoxLayout(foot_w)
        foot.setContentsMargins(28, 12, 28, 14)
        foot.setSpacing(10)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close the window. Everything entered is kept.")
        cancel.clicked.connect(self.close_drawer)
        self.calc_now = QPushButton("Calculate now")
        self.calc_now.setToolTip("Calculate with what is entered so far.")
        self.calc_now.clicked.connect(lambda: self.calculate_latest())  # clicked(bool) must not reach fetcher
        self.back_btn = QPushButton("Back")
        self.back_btn.clicked.connect(lambda: self.go_step(self.step_stack.currentIndex() - 1))
        self.next_btn = QPushButton("Next")
        self.next_btn.setObjectName("Primary")
        self.next_btn.clicked.connect(self._next_step)
        foot.addWidget(cancel)
        foot.addStretch(1)
        foot.addWidget(self.calc_now)
        foot.addWidget(self.back_btn)
        foot.addWidget(self.next_btn)
        bv.addWidget(foot_w)
        dlay.addWidget(body, 1)
        self.step_list.currentRowChanged.connect(self.go_step)
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.drawer)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self.close_drawer)
        # step summaries are refreshed once the change is complete (a table row is filled after it is inserted)
        self._steps_timer = QTimer(self)
        self._steps_timer.setSingleShot(True)
        self._steps_timer.setInterval(0)
        self._steps_timer.timeout.connect(self._update_steps)
        for sig in (self.afp.textChanged, self.dep.textChanged, self.dest.textChanged, self.wx.textChanged,
                    self.notam_box.textChanged, self.captain.currentIndexChanged, self.flight_no.textChanged,
                    self.vref.textChanged,
                    self.reg.textChanged, self.aircraft.currentIndexChanged, self.std.dateTimeChanged,
                    self.sta.dateTimeChanged, self.edto_table.itemChanged):
            sig.connect(lambda *_a: self._steps_timer.start())  # (the signal value is not a delay)
        for m in (self.alt_list.model(), self.edto_table.model(), self.ap_table.model()):
            m.rowsInserted.connect(lambda *_a: self._steps_timer.start())
            m.rowsRemoved.connect(lambda *_a: self._steps_timer.start())
        self.go_step(0)
        self.shade.hide()
        self.drawer.hide()
        self._empty_state()
        self._restore_flights_panel()
        self._restore_route_view()
        self.refresh()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _hl(*ws) -> QHBoxLayout:
        h = QHBoxLayout()
        for w in ws:
            if w is None:
                h.addStretch(1)
            else:
                h.addWidget(w)
        return h

    def _add_row(self, title: str, *ws) -> QFrame:
        """The 'add an airport' strip: tinted, dashed frame with a title, so it does not read as part of the table
        below it (operator 2026-12-11: 'very easy to miss')."""
        f = QFrame()
        f.setObjectName("AddRow")
        label = QLabel(title)
        label.setObjectName("AddRowTitle")
        h = self._hl(label, *ws)
        h.setContentsMargins(10, 6, 10, 6)
        f.setLayout(h)
        return f

    def _hb(self, *ws) -> QWidget:
        w = QWidget()
        h = self._hl(*ws)
        h.setContentsMargins(0, 0, 0, 0)
        w.setLayout(h)
        return w

    def refresh(self) -> None:
        self.refresh_flights()
        cur = self.aircraft.currentText()
        self.aircraft.clear()
        for a in self.services.repo.list_aircraft():
            if a.is_demo:  # fictional demo types are never offered for a real flight
                continue
            self.aircraft.addItem(f"{a.code} - {a.name}", a.code)
        i = self.aircraft.findText(cur)
        if i >= 0:
            self.aircraft.setCurrentIndex(i)
        else:
            i = self.aircraft.findText("A3", Qt.MatchFlag.MatchContains)
            self.aircraft.setCurrentIndex(max(0, i))

    def _fleet_index(self, reg: str) -> int:
        """Index of the aircraft type of a registration in the OM-A fleet list (OM-A 2.3.3), or -1."""
        fleet = self.services.repo.load_ruleset().get("OMA-2.3.3-01")
        params = fleet.parameters if fleet else {}
        fam = next((f for f, regs in params.items() if isinstance(regs, list) and reg.upper() in regs), None)
        if not fam:
            return -1
        for i in range(self.aircraft.count()):
            ac = self.services.repo.get_aircraft(self.aircraft.itemData(i))
            if ac and ac.oma_family == fam:
                return i
        return -1

    def _reg_entered(self) -> bool:
        """Registration -> aircraft type from the Ops Specs fleet list (OM-A 2.3.3). True if the type changed."""
        i = self._fleet_index(self.reg.text().strip())
        self._refresh_edto_choices()
        if i >= 0 and i != self.aircraft.currentIndex():
            self.aircraft.setCurrentIndex(i)
            return True
        return False

    # ---- EDTO 120 / 180 min (operator 2026-12-06, OPR-EDTO180-001)
    def _kind_choices(self) -> list[tuple[str, str]]:
        """Step 3 types for the entered registration: EDTO 120 min, EDTO 180 min (approved registrations only) and
        60 min (not EDTO)."""
        from ...engine.edto_approval import edto_minutes_options
        try:
            mins = edto_minutes_options(self.services.repo.load_ruleset(), self.reg.text().strip())
        except Exception:  # noqa: BLE001 - rules not loaded: 120 min only
            mins = [120]
        out = [("EDTO (120 min)", "EDTO")]
        if 180 in mins:
            out.append(("EDTO (180 min)", "EDTO 180"))
        return out + [("60 min (not EDTO)", "60 MIN")]

    def _fill_kinds(self, combo: QComboBox, want: str) -> None:
        """(Re)fill a type drop-down; a 180 min choice the aircraft is not approved for stays visible, marked (the
        EDTO check reports it) - never changed silently."""
        want = _norm_kind(want)
        items = self._kind_choices() if hasattr(self, "reg") else [("EDTO (120 min)", "EDTO"),
                                                                   ("60 min (not EDTO)", "60 MIN")]
        if want == "EDTO 180" and not any(d == want for _l, d in items):
            items.insert(1, ("EDTO (180 min) - NOT approved for this aircraft", "EDTO 180"))
        was = combo.blockSignals(True)
        combo.clear()
        for label, data in items:
            combo.addItem(label, data)
        combo.setCurrentIndex(max(combo.findData(want), 0))
        combo.blockSignals(was)

    def _refresh_edto_choices(self) -> None:
        # default type: EDTO 180 min when the aircraft is approved for it (operator 2026-12-19), unless the
        # dispatcher chose the type by hand
        want = self.edto_kind.currentData() or "EDTO"
        if not getattr(self, "_kind_chosen", False):
            want = "EDTO 180" if any(d == "EDTO 180" for _l, d in self._kind_choices()) else "EDTO"
        self._fill_kinds(self.edto_kind, want)
        for r in range(self.edto_table.rowCount()):
            c = self.edto_table.cellWidget(r, 1)
            if isinstance(c, QComboBox):
                self._fill_kinds(c, c.currentData() or "EDTO")

    def _edto_minutes(self) -> dict[str, int]:
        """EDTO diversion time chosen per EDTO alternate (120 / 180)."""
        return {icao: (180 if kind == "EDTO 180" else 120) for icao, kind, _f, _t in self._edto_rows(raw=True)
                if kind.startswith("EDTO") and len(icao) == 4}

    @staticmethod
    def read_text_file(path: str) -> str:
        """Read a NOTAM text file (UTF-8 with or without BOM; falls back to Windows-1252 / Latin-1)."""
        raw = open(path, "rb").read()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace")

    @classmethod
    def read_import_file(cls, path: str) -> str:
        """Text of an imported briefing file: PDF (text layer only) or text file. Raises OSError / PdfTextError."""
        if str(path).lower().endswith(".pdf"):
            from ...parsers.pdf_text import pdf_text
            return pdf_text(path)
        return cls.read_text_file(path)

    def import_taf_file(self, path: str) -> int:
        """Add the file's text to the TAF box. Returns the number of TAFs recognised in the file."""
        from ...parsers.briefing import _blocks, normalize_briefing
        text = self.read_import_file(path).strip()
        if not text:
            return 0
        cur = self.wx.toPlainText().strip()
        self.wx.setPlainText(f"{cur}\n\n{text}" if cur else text)
        return sum(1 for k, _ in _blocks(normalize_briefing(text)) if k == "TAF")

    def calculate_latest(self, fetcher=None) -> None:
        """Calculate pressed (operator 2026-12-20): bring the TAFs up to date first, then calculate."""
        self._taf_msg = ""
        self.generate_tafs(fetcher, quiet=True)
        self.run()
        if self._taf_msg.startswith("TAFs NOT updated"):
            self.main.status(self._taf_msg)  # after the calculation's own messages: the dispatcher must see it

    def generate_tafs(self, fetcher=None, quiet: bool = False) -> tuple[list[str], list[str]]:
        """Download the latest TAF of every flight airport into the TAF box (operator 2026-11-30, OPR-WXN-001).
        The newest TAF of an airport is the one used, wherever it is in the box. Returns (loaded, missing).
        ``fetcher(codes, url, timeout_s)`` replaces the download in tests."""
        from ..edto_suggest_dialog import DOWNLOAD_MARK
        codes = list(dict.fromkeys(c for c in [self.dep.text().strip().upper()]
                                   + [a for a, _r in self._flight_airports()] if len(c) == 4))
        if not codes:
            if not quiet:
                QMessageBox.information(self, "Generate TAFs", "Enter the departure and destination first.")
            return [], []
        rules = self.services.repo.load_ruleset()
        url = rules.param("OPR-WXN-001", "source_url", "https://aviationweather.gov/api/data/taf")
        timeout = float(rules.param("OPR-WXN-001", "timeout_s", 15) or 15)
        if fetcher is None:
            from ...online.taf_fetch import fetch_tafs
            fetcher = lambda c, u, t: fetch_tafs(c, url=u, timeout_s=t)  # noqa: E731
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = fetcher(codes, url, timeout)
        finally:
            QApplication.restoreOverrideCursor()
        loaded = [c for c in codes if c in res.tafs]
        text = self.wx.toPlainText().rstrip()
        in_box = " ".join(text.replace("=", " ").split())
        # only TAFs not already in the box (Calculate downloads every time - no copies; operator 2026-12-20)
        new = [c for c in loaded if " ".join(res.tafs[c].replace("=", " ").split()) not in in_box]
        if new:
            host = url.split("//")[-1].split("/")[0]
            block = DOWNLOAD_MARK.format(src=host, at=res.fetched_at) + "\n" + "\n".join(res.tafs[c] for c in new)
            self.wx.setPlainText((text + "\n\n" if text else "") + block)
        same = [c for c in loaded if c not in new]
        if res.errors and not loaded:
            msg = "TAFs NOT updated - calculated with the TAFs in the box. " + " ".join(res.errors)
        else:
            msg = (f"TAFs downloaded ({res.fetched_at:%d %H%MZ}): {', '.join(new) or 'none new'}."
                   + (f" Already the latest: {', '.join(same)}." if same else "")
                   + (f" No TAF online for: {', '.join(res.missing)}." if res.missing else "")
                   + (" " + " ".join(res.errors) if res.errors else ""))
        self.main.status(msg)
        self._taf_msg = msg
        self._taf_state = {"ok": not (res.errors and not loaded), "at": res.fetched_at, "new": new, "same": same,
                           "missing": list(res.missing), "errors": list(res.errors)}
        self._show_taf_note()
        if not quiet and (res.errors or not loaded):
            QMessageBox.warning(self, "Generate TAFs", msg)
        return loaded, list(res.missing)

    def taf_note_html(self) -> str:
        """One line on the last TAF download: when, how many new / already the latest, or NOT updated (red)."""
        s_ = self._taf_state
        if not s_:
            return ""
        at = f"{s_['at']:%d %H%MZ}" if s_.get("at") else ""
        if not s_["ok"]:
            why = escape(" ".join(s_["errors"]))[:200]
            return (f"<span style='color:{status_color(Status.INVALID)}; font-weight:700;'>TAFs NOT updated"
                    f"{' (' + at + ')' if at else ''} - calculated with the older TAFs in the box.</span>"
                    + (f" <span style='color:{pal('muted')};'>{why}</span>" if why else ""))
        parts = [f"{len(s_['new'])} new" + (f" ({', '.join(s_['new'])})" if s_["new"] else ""),
                 f"{len(s_['same'])} already the latest"]
        if s_["missing"]:
            parts.append(f"no TAF online: {', '.join(s_['missing'])}")
        if s_["errors"]:
            parts.append(escape(" ".join(s_["errors"]))[:200])
        miss = s_["missing"] or s_["errors"]
        col = status_color(Status.CONDITIONAL) if miss else pal("muted")
        return (f"<span style='color:{col};'>&#8635; <b>TAFs updated {at}</b> &middot; "
                + " &middot; ".join(parts) + "</span>")

    def _show_taf_note(self) -> None:
        html = self.taf_note_html()
        self.taf_note.setText(html)
        self.taf_note.setStyleSheet("background:transparent;")
        self.taf_note.setVisible(bool(html))

    def _import_tafs(self) -> None:
        from ...parsers.pdf_text import PdfTextError
        path, _ = QFileDialog.getOpenFileName(self, "Import TAFs", "", "TAF files (*.txt *.pdf);;All files (*)")
        if not path:
            return
        try:
            n = self.import_taf_file(path)
        except (OSError, PdfTextError) as exc:
            QMessageBox.warning(self, "Import TAFs", f"Could not read the file:\n{exc}")
            return
        self.main.status(f"TAFs imported from {path}: {n} TAF(s) recognised.")
        if n == 0:
            QMessageBox.information(self, "Import TAFs", "The file was added to the TAF box, but no TAF was "
                                    "recognised - check the text.")

    def import_notam_file(self, path: str) -> int:
        """Add the file's text to the NOTAM box. Returns the number of NOTAMs recognised in the file."""
        from ...parsers.briefing import _blocks
        text = self.read_import_file(path).strip()
        if not text:
            return 0
        from ...parsers.briefing import convert_pilot_briefing, is_pilot_briefing
        cur = self.notam_box.toPlainText().strip()
        self.notam_box.setPlainText(f"{cur}\n\n{text}" if cur and cur.upper() != "NIL" else text)
        if is_pilot_briefing(text):  # company pilot briefing: aerodrome NOTAMs read per airport section
            return convert_pilot_briefing(text)[1]
        return sum(1 for k, _ in _blocks(text) if k == "NOTAM")

    def _import_notams(self) -> None:
        from ...parsers.pdf_text import PdfTextError
        path, _ = QFileDialog.getOpenFileName(self, "Import NOTAMs", "", "NOTAM files (*.txt *.pdf);;All files (*)")
        if not path:
            return
        try:
            n = self.import_notam_file(path)
        except (OSError, PdfTextError) as exc:
            QMessageBox.warning(self, "Import NOTAMs", f"Could not read the file:\n{exc}")
            return
        self.main.status(f"NOTAMs imported from {path}: {n} NOTAM(s) recognised.")
        if n == 0:
            QMessageBox.information(self, "Import NOTAMs", "The file was added to the NOTAM box, but no NOTAM in "
                                    "ICAO format (e.g. 'A1234/26 NOTAMN') was recognised - check the text.")

    def _alternates(self) -> list[str]:
        return [self.alt_list.item(i).text() for i in range(self.alt_list.count())]

    def _edto_rows(self, raw: bool = False) -> list[tuple[str, str, str, str]]:
        """Step 3 rows: (icao, type 'EDTO' or '60 MIN', WX from, WX to). ``raw``: the type as chosen ('EDTO',
        'EDTO 180' or '60 MIN')."""
        out = []
        for r in range(self.edto_table.rowCount()):
            cells = [self.edto_table.item(r, c).text().strip().upper() if self.edto_table.item(r, c) else ""
                     for c in range(4)]
            combo = self.edto_table.cellWidget(r, 1)
            kind = combo.currentData() if isinstance(combo, QComboBox) else cells[1]
            k = _norm_kind(kind)
            out.append((cells[0], k if raw else ("60 MIN" if k == "60 MIN" else "EDTO"), cells[2], cells[3]))
        return out

    def _put_edto_row(self, r: int, icao: str, kind: str, frm: str, to: str) -> None:
        """Fill step 3 row ``r``. The type is a drop-down in the row, so it can be changed after adding (operator
        2026-12-05) - e.g. a flight plan RALT airport that is a 60-min airport, not EDTO."""
        t = self.edto_table
        was = t.blockSignals(True)
        for col, val in ((0, icao), (1, _norm_kind(kind)), (2, frm), (3, to)):
            it = QTableWidgetItem(val)
            if col == 1:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            t.setItem(r, col, it)
        t.blockSignals(was)
        combo = QComboBox()
        self._fill_kinds(combo, kind)
        combo.setToolTip("EDTO alternate (120 min, or 180 min for approved aircraft) or 60-min en-route airport (not "
                         "EDTO) - changes the minima, the TAF rules and the circle used for this airport.")

        def changed(_i: int, c: QComboBox = combo) -> None:
            for row in range(t.rowCount()):
                if t.cellWidget(row, 1) is c and t.item(row, 1) is not None:
                    t.blockSignals(True)
                    t.item(row, 1).setText(c.currentData())
                    t.blockSignals(False)
            self._refresh_airports()

        combo.currentIndexChanged.connect(changed)
        t.setCellWidget(r, 1, combo)
        rm = QPushButton("Remove")
        rm.setToolTip(f"Remove {icao} from this flight")
        rm.clicked.connect(lambda _=False, b=rm: self._rem_edto_row(b))
        # compact so it fits the row (the theme's 6px padding made it taller than the row: text cut, 1.0.79);
        # sized from the text, not sizeHint (taken before the style sheet is applied)
        rm.setStyleSheet("QPushButton { padding: 1px 12px; margin: 2px 6px; }")
        t.setCellWidget(r, 4, rm)
        rm.ensurePolished()  # theme font and padding applied before measuring
        t.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        t.setColumnWidth(4, max(rm.sizeHint().width(), rm.fontMetrics().horizontalAdvance("Remove") + 36) + 16)

    # ------------------------------------------------------------------ runway condition (operator 2026-12-14)
    def _rwycc_rows(self) -> list[list[str]]:
        t = self.rwycc_table
        return [[t.item(r, 0).text(), t.item(r, 1).text(), t.item(r, 2).text()] for r in range(t.rowCount())]

    def _put_rwycc(self, icao: str, rwy: str, codes: str) -> None:
        t = self.rwycc_table
        for r in range(t.rowCount()):  # one entry per runway: the new one replaces it
            if t.item(r, 0).text() == icao and t.item(r, 1).text() == rwy:
                t.removeRow(r)
                break
        r = t.rowCount()
        t.insertRow(r)
        for col, val in enumerate((icao, rwy, codes)):
            t.setItem(r, col, QTableWidgetItem(val))
        rm = QPushButton("Remove")
        rm.setStyleSheet("QPushButton { padding: 1px 12px; margin: 2px 6px; }")
        rm.clicked.connect(lambda _=False, b=rm: self._rem_rwycc(b))
        t.setCellWidget(r, 3, rm)
        rm.ensurePolished()
        t.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        t.setColumnWidth(3, max(rm.sizeHint().width(), rm.fontMetrics().horizontalAdvance("Remove") + 36) + 16)
        t.verticalHeader().setDefaultSectionSize(max(t.verticalHeader().defaultSectionSize(),
                                                     t.fontMetrics().height() + 18))
        t.setVisible(True)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height() + t.rowCount() *
                         t.verticalHeader().defaultSectionSize() + 2 * t.frameWidth() + 2)

    def _add_rwycc(self) -> None:
        from ...parsers.snowtam import parse_codes
        icao = self.rwycc_icao.text().strip().upper()
        rwy = self.rwycc_rwy.text().strip().upper()
        codes = parse_codes(self.rwycc_codes.text())
        if len(icao) != 4 or not re.fullmatch(r"(0[1-9]|[12]\d|3[0-6])[LCR]?", rwy) or codes is None:
            QMessageBox.warning(self, "Runway condition", "Enter the airport (ICAO), the runway (e.g. 09L) and the "
                                "RWYCC: one code 0-6 for the whole runway, or three codes for the thirds (5/5/4).")
            return
        self._put_rwycc(icao, rwy, "/".join(str(c) for c in codes))
        for w in (self.rwycc_rwy, self.rwycc_codes):
            w.clear()

    def _rem_rwycc(self, button) -> None:
        t = self.rwycc_table
        for r in range(t.rowCount()):
            if t.cellWidget(r, 3) is button:
                t.removeRow(r)
                break
        t.setVisible(t.rowCount() > 0)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height() + t.rowCount() *
                         t.verticalHeader().defaultSectionSize() + 2 * t.frameWidth() + 2)

    def _runway_conditions(self) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for icao, rwy, codes in self._rwycc_rows():
            out.setdefault(icao, {})[rwy] = codes
        return out

    def _show_snowtams(self) -> None:
        from ...parsers.snowtam import parse_snowtams
        found = parse_snowtams(self.wx.toPlainText() + "\n\n" + self.notam_box.toPlainText())
        if not found:
            self.snowtam_lbl.setText(f"<span style='color:{pal('muted')};'>SNOWTAMs pasted above are read "
                                     "automatically. You can also enter a reported code below.</span>")
            return
        items = []
        for t in found:
            rw = ", ".join(f"RWY {r.runway} {r.codes_text}" for r in t.runways) or "runway condition not read"
            items.append(f"<b>{escape(t.location or '?')}</b> SNOWTAM {escape(t.number)}: {escape(rw)}")
        self.snowtam_lbl.setText(f"<span style='color:{pal('muted')};'>SNOWTAMs found:</span> " + " &middot; "
                                 .join(items))

    def _add_alt(self) -> None:
        c = self.alt_in.text().strip().upper()
        if len(c) == 4 and c not in self._alternates():
            self.alt_list.addItem(c)
        self.alt_in.clear()
        self._refresh_airports()

    def _rem_alt(self) -> None:
        for it in self.alt_list.selectedItems():
            self.alt_list.takeItem(self.alt_list.row(it))
        self._refresh_airports()

    def set_nat_status(self, answer) -> None:
        """Colour the 'NAT tracks' button (operator 2026-11-30): green = available, red = none, amber = possibly;
        normal = unknown / not a North Atlantic flight."""
        from ..nat_dialog import STATUS_COLOUR, STATUS_TEXT
        st = answer.status if answer is not None else ""
        col = STATUS_COLOUR.get(st)
        self.nat_btn.setProperty("nat_status", st)
        # in the toolbar the NAT segment shows the answer in its colour (text + icon), not a filled block
        self.nat_btn.setStyleSheet(f"QPushButton#SegButton {{ color: {col}; font-weight: 700; }}" if col else "")
        self._button_icons()
        self.nat_btn.setToolTip((STATUS_TEXT.get(st, "") + " - " + answer.summary) if answer is not None else
                                "Download the current North Atlantic tracks (FAA) and check them for this flight.")

    def auto_check_nat(self, fetcher=None) -> None:
        """After Calculate: North Atlantic flights get the NAT check so the button shows the answer."""
        from ..nat_dialog import check_nat, nat_direction
        if not nat_direction(self):
            self.set_nat_status(None)
            return
        try:
            answer = check_nat(self, fetcher)[0]
        except Exception as exc:  # the NAT check never stops the calculation
            self.main.status(f"NAT check failed: {exc}")
            return
        self.set_nat_status(answer)

    def show_nat(self) -> None:
        """NAT tracks window (not modal)."""
        from ..nat_dialog import NatDialog
        dlg = NatDialog(self)
        dlg.setModal(False)
        self._nat_dlg = dlg
        dlg.show()
        a = dlg.compute()
        if a is not None:
            self.main.status(f"NAT: {a.summary}")

    def _after_suggestion(self, added: list[str]) -> None:
        """A suggestion was used: recalculate at once so the board shows the new airport instead of the old one
        (operator 2026-11-30). A new airport without a WX window is reported by the calculation as usual."""
        if not added:
            return
        if self.rows:  # a result is on the board - bring it up to date
            self.run()
        self.main.status(f"Flight updated: {', '.join(added)} - recalculated. Check the WX windows and paste the "
                         "NOTAMs of the new airport.")

    def find_replacement(self) -> None:
        """Result panel button: suggestions to replace the selected EDTO airport / destination alternate."""
        if not (0 <= self.sel < len(self.rows)):
            return
        row = self.rows[self.sel]
        what = {"EDTO": "EDTO airport", "60 MIN": "60-min airport"}.get(row.role, "alternate")
        reason = f"Replace {what} {row.icao} ({escape(row.result or '')}). Relevant authorised airports:"
        if row.role in ("EDTO", "60 MIN"):
            self.suggest_edto(reason, roles=(row.role,), replace=(row.icao,))
        elif row.role == "ALTN":
            self.suggest_edto(reason, roles=("ALTN",), replace=(), replace_alt=(row.icao,))

    def suggest_edto(self, reason: str = "", roles: tuple = ("EDTO",), replace: Optional[tuple] = None,
                     replace_alt: Optional[tuple] = None) -> None:
        """Open the suggestion window for EDTO airports and / or destination alternates (downloads TAFs -
        OPR-WXN-001). Not modal: the board stays usable."""
        from ..edto_suggest_dialog import EdtoSuggestDialog
        old = getattr(self, "_suggest_dlg", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:  # already deleted
                pass
        # one kind of en-route airport per window (EDTO or 60 min): their route gaps are worked out separately
        if "EDTO" in roles and "60 MIN" in roles:
            roles = tuple(r for r in roles if r != "60 MIN")
        if replace is None:  # opened by hand: replace the step 3 airports of that type that failed last time
            replace = tuple(r.icao for r in self.rows if r.role in roles and r.role in ("EDTO", "60 MIN")
                            and r.status in (Status.INVALID, Status.UNKNOWN))
        if replace_alt is None:
            replace_alt = tuple(r.icao for r in self.rows if r.role == "ALTN" and r.status == Status.INVALID)
        dlg = EdtoSuggestDialog(self, reason=reason, roles=roles, replace=replace, replace_alt=replace_alt)
        dlg.setModal(False)
        self._suggest_dlg = dlg
        dlg.accepted.connect(lambda: self._after_suggestion(dlg.added))
        dlg.show()
        dlg.compute()

    def _add_edto(self) -> None:
        c = self.edto_in.text().strip().upper()
        if len(c) != 4 or c in [x[0] for x in self._edto_rows()]:
            return
        r = self.edto_table.rowCount()
        self.edto_table.blockSignals(True)
        self.edto_table.insertRow(r)
        self.edto_table.blockSignals(False)
        self._put_edto_row(r, c, self.edto_kind.currentData() or "EDTO", self.edto_from.text().strip(),
                           self.edto_to.text().strip())
        for w in (self.edto_in, self.edto_from, self.edto_to):
            w.clear()
        self._refresh_airports()

    def _send_route_to_map(self) -> None:
        """The OFP route log points of the flight package go to the Map (drawn instead of the airways, which need a
        navigation database) - operator 2026-12-24 'the Map does not show the real route / the waypoints'."""
        edto_map = self.main.page("EDTO Map") if hasattr(self.main, "page") else None
        if edto_map is not None and hasattr(edto_map, "set_ofp_route"):
            edto_map.set_ofp_route(self.dep.text().strip().upper(), self.dest.text().strip().upper(),
                                   getattr(self, "_ofp_route", []) or [])
            if edto_map.fpl.toPlainText().strip():
                edto_map.draw()  # the plan may already be drawn with straight airways

    def send_afp_to_map(self) -> bool:
        """Copy the pasted AFP to the EDTO Map and draw it (the flight fields are filled only by 'Fill from AFP')."""
        self._afp_timer.stop()
        text = self.afp.toPlainText().strip()
        edto_map = self.main.page("EDTO Map") if hasattr(self.main, "page") else None
        if not text or edto_map is None or not hasattr(edto_map, "fpl"):
            return False
        if edto_map.fpl.toPlainText().strip() != text:
            edto_map.fpl.setPlainText(text)
        edto_map.draw()
        return True

    def fill_from_afp(self) -> list[str]:
        """Fill the flight from the pasted ATC flight plan (operator 2026-11-18). STD = off-blocks time (item 13, DOF
        date); STA = STD + total EET (item 16) - airborne time, no taxi time. Returns the problems found."""
        from ...edto_map.route import fpl_times, parse_fpl
        text = self.afp.toPlainText().strip()
        fpl = parse_fpl(text)
        if fpl.errors:
            self.afp_note.setText(" ".join(fpl.errors))
            return fpl.errors
        self.flight_no.setText(fpl.callsign)
        self.dep.setText(fpl.departure)
        self.dest.setText(fpl.destination)
        reg = fpl.registration.replace("-", "")
        if reg:
            # ICAO item 18 REG/ has no hyphen: match it against the fleet list (OM-A 2.3.3), e.g. 4XBAK -> 4X-BAK
            fleet = self.services.repo.load_ruleset().get("OMA-2.3.3-01")
            regs = [r for v in (fleet.parameters.values() if fleet else []) if isinstance(v, list) for r in v]
            self.reg.setText(next((r for r in regs if r.replace("-", "") == reg),
                                  f"{reg[:2]}-{reg[2:]}" if reg.startswith("4X") else reg))
            self._reg_entered()
        self.alt_list.clear()
        for a in fpl.alternates:
            self.alt_list.addItem(a)
        edto_map = self.main.page("EDTO Map") if hasattr(self.main, "page") else None
        if edto_map is not None and hasattr(edto_map, "fpl"):
            edto_map.fpl.setPlainText(text)
        # RALT airports -> step 3 rows; the dispatcher's own rows (and their windows) are kept. Type (operator
        # 2026-12-05): 60 min (not EDTO) only when the route has no EDTO part (everywhere within 60 min of an
        # authorised airport); otherwise, or when that cannot be worked out, EDTO (stricter) - changeable in the row
        have = {x[0] for x in self._edto_rows()}
        kind = self.edto_kind.currentIndex()
        ralt_kind, ralt_note = self._ralt_kind(fpl) if fpl.enroute_alternates else ("EDTO", "")
        self.edto_kind.setCurrentIndex(max(self.edto_kind.findData(ralt_kind), 0))
        for icao in fpl.enroute_alternates:
            if icao not in have:
                self.edto_in.setText(icao)
                self.edto_from.clear()
                self.edto_to.clear()
                self._add_edto()
        self.edto_kind.setCurrentIndex(kind)
        off, arr, time_note = fpl_times(fpl)
        if off is not None:
            self.std.setDateTime(QDateTime(QDate(off.year, off.month, off.day), QTime(off.hour, off.minute)))
        if arr is not None:
            self.sta.setDateTime(QDateTime(QDate(arr.year, arr.month, arr.day), QTime(arr.hour, arr.minute)))
        self._refresh_airports()
        if edto_map is not None and hasattr(edto_map, "fpl"):
            edto_map.draw()
        what = "EDTO" if ralt_kind == "EDTO" else "60-min"
        todo = (["STD"] if off is None else []) + (["STA"] if arr is None else []) +             ([f"{what} WX windows"] if fpl.enroute_alternates else [])
        times = (f", STD {off:%d %H%MZ}" if off else "") + (f", STA {arr:%d %H%MZ}" if arr else "")
        self.afp_note.setText(
            f"Filled {fpl.callsign} {fpl.departure}-{fpl.destination}{times}"
            + (f", {self.reg.text()}" if reg else "")
            + (f", alternate {' '.join(fpl.alternates)}" if fpl.alternates else "")
            + (f", {what} {' '.join(fpl.enroute_alternates)}" if fpl.enroute_alternates else "")
            + f" ({time_note})." + (f" {ralt_note}" if ralt_note else "")
            + (f" Enter: {', '.join(todo)}." if todo else "") + " Route sent to the EDTO Map.")
        return []

    def _ralt_kind(self, fpl) -> tuple[str, str]:
        """Type for the flight plan's RALT airports: '60 MIN' when the route has no EDTO part, else 'EDTO'."""
        from ..edto_suggest_dialog import edto_part, family_for
        # the flight plan's own aircraft type first (item 9), else the type chosen in the flight
        fam = family_for(self.services.repo, fpl.aircraft) or             family_for(self.services.repo, self.aircraft.currentData() or "")
        try:
            area, why = edto_part(self, fam)
        except Exception as exc:  # noqa: BLE001 - never block the fill; EDTO is the stricter choice
            area, why = None, str(exc)
        if area is None:
            return "EDTO", (f"En-route airports set as EDTO: EDTO part of the route not checked ({why}) - change the "
                            "type in step 3 if they are 60-min airports.")
        if area:
            parts = ", ".join(f"{a:.0f}-{b:.0f} NM" for a, b in area)
            return "EDTO", f"En-route airports set as EDTO: the route has an EDTO part ({parts} from departure)."
        return "60 MIN", (f"En-route airports set as 60 min (not EDTO): the whole route is within {why} of an "
                          f"authorised {fam} airport - change the type in step 3 if this is an EDTO flight.")

    def _rem_edto(self) -> None:
        for r in sorted({i.row() for i in self.edto_table.selectedIndexes()}, reverse=True):
            self.edto_table.removeRow(r)
        self._refresh_airports()

    def _rem_edto_row(self, button) -> None:
        """The row's own 'Remove' button (operator 2026-12-13)."""
        t = self.edto_table
        for r in range(t.rowCount()):
            if t.cellWidget(r, 4) is button:
                t.removeRow(r)
                break
        self._refresh_airports()

    def _import_edto_page(self) -> None:
        from ...parsers.pdf_text import PdfTextError
        path, _ = QFileDialog.getOpenFileName(self, "Import EDTO page", "",
                                              "Flight package (*.pdf *.txt);;All files (*)")
        if not path:
            return
        try:
            problems = self.import_edto_page(path=path)
        except (OSError, PdfTextError) as exc:
            QMessageBox.warning(self, "Import EDTO page", f"Could not read the file:\n{exc}")
            return
        if problems:
            QMessageBox.warning(self, "Import EDTO page", "Check the EDTO airports:\n\n" + "\n".join(problems))

    def import_edto_page(self, path: str = "", text: str = "", name: str = "") -> list[str]:
        """Fill step 3 from the EDTO page (operator 2026-12-24): every airport of the page is added, or its window
        replaced when already listed; the other airports stay. Returns the problems (shown to the dispatcher)."""
        from pathlib import Path
        from ...parsers.edto_page import parse_edto_page
        from ...parsers.pdf_text import pdf_text
        name = name or (Path(path).name if path else "pasted text")
        if path:
            text = pdf_text(path) if path.lower().endswith(".pdf") else Path(path).read_text(encoding="utf-8",
                                                                                            errors="replace")
        page = parse_edto_page(text)
        problems = list(page.problems)
        if not page.airports:
            self.main.status(f"EDTO page ({name}): nothing read - " + "; ".join(problems))
            return problems
        kind = {180: "EDTO 180", 120: "EDTO"}.get(page.max_diversion_min or 0)
        if kind is None:
            problems.append(f"Rule {page.threshold_min}/{page.max_diversion_min} min: ClearToGo offers EDTO 120 or "
                            "180 min - choose the type of each airport.")
        elif kind == "EDTO 180" and not any(d == kind for _l, d in self._kind_choices()):
            problems.append("The page says EDTO 180 min, but this registration is not approved for 180 min (rule "
                            "OPR-EDTO180-001) - shown as 'NOT approved'; check the registration.")
        rows = {c: i for i, (c, *_r) in enumerate(self._edto_rows())}
        t = self.edto_table
        done = []
        for a in page.airports:
            r = rows.get(a.icao)
            if r is None:
                r = t.rowCount()
                was = t.blockSignals(True)
                t.insertRow(r)
                t.blockSignals(was)
                k = kind or (self.edto_kind.currentData() or "EDTO")
            else:
                combo = t.cellWidget(r, 1)
                k = kind or (combo.currentData() if isinstance(combo, QComboBox) else "EDTO")
            self._put_edto_row(r, a.icao, k, a.window_from, a.window_to)
            done.append(f"{a.icao} {a.window_from}-{a.window_to}")
        self._refresh_airports()
        rule = (f"EDTO {page.threshold_min}/{page.max_diversion_min} min" if page.max_diversion_min else "rule not read")
        info = [f"<b>From the EDTO page</b> ({escape(name)}): {escape(', '.join(done))} - {escape(rule)}"
                + (f", TAS {escape(page.tas)}" if page.tas else "") + "."]
        info += [f"Point: {escape(p)}" for p in page.points]
        info += [escape(a.info()) for a in page.airports]
        info += [f"RMK {escape(x)}" for x in page.remarks]
        info += [f"<span style='color:{pal('cond')};'>{escape(p)}</span>" for p in problems]
        self.edto_page_note.setText("<br>".join(info))
        self.edto_page_note.show()
        self.main.status(f"EDTO page imported ({name}): {', '.join(done)}." + (" Check the notes." if problems else ""))
        return problems

    # ------------------------------------------------------------------ flight package (operator 2026-12-24)
    def _import_package_dialog(self) -> None:
        start = packages_folder(auto_only=False)
        folder = QFileDialog.getExistingDirectory(self, "Flight package folder", str(start) if start else "")
        if folder:
            self.import_flight_package([folder])

    def scan_packages(self, folder=None) -> Optional[object]:
        """Packages folder, now (Settings 'Look now', tests): new packages become saved flights ('New package'),
        newer files mark a flight 'Package updated'. Nothing is calculated here (captain / dispatcher unknown)."""
        from ...data.package_inbox import scan
        if folder is None or not Path(folder).is_dir():
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = scan(self.services.repo, folder, flown_too=True)
        except Exception as exc:  # noqa: BLE001 - the folder is a convenience; never break the page
            self.main.status(f"Flight packages folder not read: {exc}")
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._packages_changed(res)
        return res

    def _packages_changed(self, res) -> None:
        if not res.changed:
            return
        self.refresh_flights()
        home = self.main.page("Dashboard") if hasattr(self.main, "page") else None
        if home is not None and hasattr(home, "refresh"):
            home.refresh()
        parts = ([f"new: {', '.join(res.added)}"] if res.added else []) + \
                ([f"updated: {', '.join(res.updated)}"] if res.updated else []) + \
                ([f"added to the Archive (STA passed): {', '.join(res.to_archive)}"]
                 if res.to_archive else [])
        self.main.status("Flight packages folder - " + "; ".join(parts) + ". Open a flight to calculate it.")
        # one notice place on the flights board (redesign 2026-12-24) instead of popups
        names = lambda xs: ", ".join(x.split()[0] for x in xs)  # noqa: E731
        notes = ([f"<b>{len(res.added)} new package{'s' if len(res.added) > 1 else ''}</b>: {escape(names(res.added))}"]
                 if res.added else []) + \
                ([f"<b>Package updated</b>: {escape(names(res.updated))} - open to re-import"] if res.updated else []) + \
                ([f"<b>Added to the Archive</b> (STA passed): {escape(names(res.to_archive))}"]
                 if res.to_archive else [])
        if notes and hasattr(self.main, "notify"):
            self.main.notify("  ·  ".join(notes))

    def refresh_now(self) -> None:
        """Refresh button (operator 2026-12-24): look in the packages folder now and update the lists."""
        self.refresh_flights()
        self._scan_in_background(manual=True)

    def _scan_in_background(self, manual: bool = False) -> None:
        """Look at the packages folder: file times here; the packages are read in a background thread (several
        seconds each) and saved here when read (the database stays on this thread). ``manual``: Refresh pressed -
        the folder is looked at even when automatic import is off, and the result is always reported."""
        from concurrent.futures import ThreadPoolExecutor
        from ...data.package_inbox import SETTLE, SETTLE_REFRESH, ScanResult, to_read
        from ...parsers.flight_package import read_package
        if getattr(self, "_inbox_job", None) is not None:
            if manual:
                self.main.status("Flight packages folder - still reading the packages found; the list updates when "
                                 "they are read.")
            return                                   # the previous look is still reading
        folder = packages_folder(auto_only=not manual)
        if folder is None:
            return
        if not folder.is_dir():
            if manual:
                self.main.status(f"Flight packages folder not found: {folder} (Settings > Flight packages).")
            return
        res = ScanResult()
        self._last_look = datetime.now(timezone.utc)
        try:
            refs, known = to_read(self.services.repo, folder, skip_cache=None if manual else self._inbox_skip,
                                  res=res, settle=SETTLE_REFRESH if manual else SETTLE)
        except Exception as exc:  # noqa: BLE001
            self.main.status(f"Flight packages folder not read: {exc}")
            return
        if not refs:
            if manual:
                self.main.status("Flight packages folder - no new package." + (
                    f" {res.waiting} still being copied: press Refresh again in a few seconds." if res.waiting else ""))
            return
        if manual:
            self.main.status(f"Flight packages folder - reading {len(refs)} package(s)...")
        pool = ThreadPoolExecutor(max_workers=1)
        futures = [(ref, pool.submit(read_package, ref.paths)) for ref in refs]
        pool.shutdown(wait=False)
        self._inbox_job = (futures, known, res, manual)
        self._inbox_poll.start()

    def _poll_background_scan(self) -> None:
        from ...data.package_inbox import apply
        job = getattr(self, "_inbox_job", None)
        if job is None:
            self._inbox_poll.stop()
            return
        futures, known, res, manual = job
        if not all(f.done() for _r, f in futures):
            return
        self._inbox_poll.stop()
        self._inbox_job = None
        for ref, f in futures:
            try:
                apply(self.services.repo, ref, f.result(), known, res, skip_cache=self._inbox_skip, flown_too=manual)
            except Exception as exc:  # noqa: BLE001 - one bad package never stops the others
                self._inbox_skip[ref.key] = ref.newest
                res.skipped.append(f"{Path(ref.key.split('|')[-1]).name}: {exc}")
        self._packages_changed(res)
        if manual and not res.changed:
            self.main.status("Flight packages folder - no new flight. " + "; ".join(res.skipped))

    def _tick(self) -> None:
        """Every minute: packages folder, and flights moving to the archive (STA passed)."""
        self._scan_in_background()
        self.refresh_flights()

    def _open_package_flight(self, flow_id: int, st: dict, calculate: bool) -> Optional[bool]:
        """Open a flight of the packages folder: a new one is filled in from its package (captain / dispatcher asked,
        then calculated); for an updated one the dispatcher chooses to re-import. None = open it as saved."""
        paths = list(st.get("package") or [])
        missing = [p for p in paths if not Path(p).exists()]
        if missing:
            QMessageBox.warning(self, "Flight package", "The flight package files are no longer there:\n"
                                + "\n".join(missing))
            return None if not st.get("package_pending") else False
        if st.get("package_pending"):
            self.import_flight_package(paths, ask=calculate, calculate=calculate, flow_id=flow_id)
            self.refresh_flights()
            return True
        if QMessageBox.question(
                self, "Package updated",
                f"Newer files arrived for {st.get('flight_no') or 'this flight'} (e.g. a revised OFP / MET / NOTAM).\n\n"
                "Re-import the package? The flight, EDTO airports, TAF and NOTAM boxes are filled again from the "
                "package; the captain and dispatcher are kept.\n\nNo = open the flight as it was saved.") \
                != QMessageBox.StandardButton.Yes:
            return None
        self.import_flight_package(paths, ask=calculate, calculate=calculate, flow_id=flow_id,
                                   keep={"captain": st.get("captain"), "dispatcher": st.get("dispatcher")})
        self.refresh_flights()
        return True

    def dragEnterEvent(self, e) -> None:  # noqa: N802 - Qt
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802 - Qt
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.import_flight_package(paths)

    def import_flight_package(self, paths: list[str], ask: bool = True, calculate: bool = True,
                              flow_id: Optional[int] = None, keep: Optional[dict] = None):
        """Fill the flight from a flight package: ATC plan (flight, times, alternates, RALT), EDTO page (airports +
        windows), MET (TAF box), NOTAM briefing (NOTAM box, SNOWTAMs included). The captain is asked (the package
        does not say), then the flight is calculated. Returns the package (also shown in the Flight Summary).
        ``flow_id``: the saved flight it becomes (a flight of the packages folder); ``keep``: captain / dispatcher of
        that flight (re-import of an updated package)."""
        from ...data.package_inbox import package_identity
        from ...parsers.flight_package import read_package
        pkg = read_package(paths)
        if not pkg.files:
            QMessageBox.warning(self, "Import package", "No flight package file found:\n" + "\n".join(pkg.problems))
            return pkg
        f = pkg.flight
        same = (self.flight_no.text().strip().upper() == (f.get("number") or "").upper() and self._has_flight())
        captain = self.captain.currentData() if same else None
        dispatcher = self.dispatcher.text().strip() if same else ""
        if keep:
            captain, dispatcher, same = keep.get("captain") or captain, keep.get("dispatcher") or dispatcher, True
        keep_id = self.flow_id if same and flow_id is None else flow_id
        self.new_flight(confirm=False, open_drawer=False)
        self.flow_id = keep_id  # the same saved flight is updated (packages folder / re-import of the same flight)
        self._package_key, self._package_mtime = package_identity(paths, packages_folder(auto_only=False))
        if captain:
            self.captain.setCurrentIndex(max(self.captain.findData(captain), 0))
        if pkg.fpl:
            self.afp.setPlainText(pkg.fpl)
            self.fill_from_afp()
        elif f:
            self.flight_no.setText(f.get("number", ""))
            self.dep.setText(f.get("dep", ""))
            self.dest.setText(f.get("dest", ""))
        if pkg.edto and pkg.edto.airports:
            src = next((x for x in pkg.files if x.name == pkg.edto_source), None)
            if src is not None:
                self.import_edto_page(text=src.text, name=src.name)
        if pkg.taf_text:
            self.wx.setPlainText(pkg.taf_text)
        if pkg.notam_text:
            self.notam_box.setPlainText(pkg.notam_text)
        self._package = pkg
        self._ofp_route = [list(x) for x in pkg.route_points]  # the real route for the Map (OFP route log)
        self._send_route_to_map()
        folders = sorted({str(Path(x.path).parent) for x in pkg.files})
        self._package_paths = folders if len(folders) == 1 else [x.path for x in pkg.files]
        self._refresh_package_tab()  # the 'Flight package' tab right away, before any calculation
        self.summary_btn.setEnabled(True)
        self._refresh_airports()
        kinds = ", ".join(sorted({x.kind for x in pkg.files if x.kind}))
        self.main.status(f"Flight package imported ({kinds})." + (f" Not read: {'; '.join(pkg.problems)}"
                                                                  if pkg.problems else ""))
        if same and dispatcher:
            self.dispatcher.setText(dispatcher)
        if ask and not (self.captain.currentData() and self.dispatcher.text().strip()):
            self._ask_captain(f"{f.get('number', 'Flight')} {f.get('dep', '')}-{f.get('dest', '')}")
        if calculate and self.captain.currentData() and self.dispatcher.text().strip():
            self.calculate_latest()
        elif calculate:
            self.main.status("Flight package imported - choose the captain (Experienced / Inexperienced), enter "
                             "your name and press Calculate.")
        return pkg

    def _ask_captain(self, flight: str) -> bool:
        """The two things the package does not give: captain category (OM-A 6.1.4) and the dispatcher's name."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Before calculating")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"<b>{escape(flight)}</b> - the flight package does not give these:"))
        exp, inexp = QRadioButton("Experienced captain"), QRadioButton("Inexperienced captain (OM-A 6.1.4)")
        cur = self.captain.currentData()
        exp.setChecked(cur == "EXPERIENCED")
        inexp.setChecked(cur == "INEXPERIENCED")
        lay.addWidget(exp)
        lay.addWidget(inexp)
        name = QLineEdit(self.dispatcher.text())
        name.setPlaceholderText("Your name (required)")
        lay.addWidget(QLabel("Dispatcher"))
        lay.addWidget(name)
        bb = QDialogButtonBox()
        ok = bb.addButton("Calculate", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton("Later", QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)

        def ready() -> None:
            ok.setEnabled((exp.isChecked() or inexp.isChecked()) and bool(name.text().strip()))
        for w in (exp, inexp):
            w.toggled.connect(lambda _c: ready())
        name.textChanged.connect(lambda _t: ready())
        ready()
        if not dlg.exec():
            return False
        self.captain.setCurrentIndex(max(self.captain.findData("EXPERIENCED" if exp.isChecked() else "INEXPERIENCED"),
                                         0))
        self.dispatcher.setText(" ".join(name.text().split()))
        return True

    def _summary_roles(self) -> dict[str, str]:
        roles = {}
        d = self.dep.text().strip().upper()
        if d:
            roles[d] = "DEP"
        for icao, role in self._flight_airports():
            roles.setdefault(icao, {"60 MIN": "60-min"}.get(role, role))
        return roles

    def open_summary(self):
        """Flight Summary window of the imported package (re-read from its folder after reopening a flight)."""
        from ...parsers.flight_package import read_package
        from ..flight_summary import FlightSummaryDialog
        if self._package is None and self._package_paths:
            missing = [p for p in self._package_paths if not Path(p).exists()]
            if missing:
                QMessageBox.warning(self, "Flight Summary", "The flight package files are no longer there:\n"
                                    + "\n".join(missing))
                return None
            self._package = read_package(self._package_paths)
        if self._package is None:
            return None
        dlg = FlightSummaryDialog(self._package, self._summary_roles(), self)
        dlg.setModal(False)
        dlg.show()
        self._summary_dialog = dlg
        return dlg

    def clear_edto(self) -> None:
        """'Clear all': every en-route / EDTO airport removed (operator 2026-12-13)."""
        self.edto_page_note.clear()
        self.edto_page_note.hide()
        if self.edto_table.rowCount():
            self.edto_table.setRowCount(0)
            self._refresh_airports()

    def _flight_airports(self) -> list[tuple[str, str]]:
        """(icao, role label) of every airport that needs an approach (not the departure)."""
        out = []
        d = self.dest.text().strip().upper()
        if len(d) == 4:
            out.append((d, "DEST"))
        out += [(a, "ALTN") for a in self._alternates()]
        out += [(e[0], e[1]) for e in self._edto_rows() if len(e[0]) == 4]
        return out

    def _sync_map_minutes(self) -> None:
        """EDTO Map EA circles: 180 min when an EDTO airport of the flight is planned with 180 min, else 120."""
        m = self.main.page("EDTO Map") if hasattr(self.main, "page") else None
        if m is not None and hasattr(m, "set_ea_minutes"):
            m.set_ea_minutes(max(self._edto_minutes().values(), default=120))

    def edto_search_minutes(self, replace: tuple = ()) -> int:
        """EDTO circle for the suggestions: the time of the airports being replaced, else of the flight's EDTO
        airports, else the type chosen in the add row (120 / 180)."""
        mins = self._edto_minutes()
        pick = [mins[i] for i in replace if i in mins] or list(mins.values())
        if pick:
            return max(pick)
        return 180 if self.edto_kind.currentData() == "EDTO 180" else 120

    def _refresh_airports(self, select: Optional[tuple[str, int]] = None) -> None:
        """Approach table: one row per airport; keep current selections."""
        self._fit_lists()
        self._sync_map_minutes()
        keep = {self.ap_table.item(r, 0).text() + self.ap_table.item(r, 1).text():
                self.ap_table.cellWidget(r, 2).currentData() for r in range(self.ap_table.rowCount())}
        self.ap_table.setRowCount(0)
        for icao, role in self._flight_airports():
            r = self.ap_table.rowCount()
            self.ap_table.insertRow(r)
            for c, v in ((0, icao), (1, role)):
                it = QTableWidgetItem(v)
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.ap_table.setItem(r, c, it)
            combo = QComboBox()
            a = self.services.repo.get_airport(icao)
            charts = a.charts if a and not a.reference_stub else []
            if charts:
                combo.addItem("All saved approaches (best)", "all")
                for ch in charts:
                    combo.addItem(self._chart_text(ch, self._cat_for(icao, role, a)), f"chart:{ch.id}")
                    # EDTO: category C minima (OM-A 10.5.1.7.2); 60-min airports: the aircraft category
            else:
                combo.addItem("No approach saved - use 'Enter approach...'", "none")
            want = select[1] if select and select[0] == icao else keep.get(icao + role,
                                                                           self._restore.get(icao + role))
            if want is not None:
                i = combo.findData(want if not isinstance(want, int) else f"chart:{want}")
                if i >= 0:
                    combo.setCurrentIndex(i)
            self.ap_table.setCellWidget(r, 2, combo)
            chart_b = QPushButton("Chart")
            chart_b.setToolTip(f"Show the Jeppesen chart of the chosen approach at {icao} (trip kit on this PC)")
            chart_b.clicked.connect(lambda _=False, i=icao, ro=role: self.show_chart(i, ro))
            self.ap_table.setCellWidget(r, 3, chart_b)
        self._fit_ap_table()

    def _fit_lists(self) -> None:
        """Step 2 alternates and step 3 en-route airports as tall as their rows (at least two) - nothing hidden
        behind a scroll bar (operator 2026-11-29)."""
        t = self.edto_table
        rh = t.verticalHeader().defaultSectionSize()
        h = t.horizontalHeader().sizeHint().height() + max(t.rowCount(), 2) * rh + 2 * t.frameWidth() + 2
        t.setFixedHeight(h)
        a = self.alt_list
        rh = a.sizeHintForRow(0) if a.count() else a.fontMetrics().height() + 6
        a.setFixedHeight(max(a.count(), 2) * rh + 2 * a.frameWidth() + 4)

    def show_chart(self, icao: str, role: str = ""):
        """Chart viewer at the approach chosen in step 5 (or the recommended / first one) - operator 2026-12-04."""
        from ..chart_viewer import show_chart
        a = self.services.repo.get_airport(icao)
        charts = a.charts if a and not a.reference_stub else []
        data = ""
        for r in range(self.ap_table.rowCount()):
            if self.ap_table.item(r, 0).text() == icao and (not role or self.ap_table.item(r, 1).text() == role):
                data = str(self.ap_table.cellWidget(r, 2).currentData() or "")
                break
        ch = next((c for c in charts if data == f"chart:{c.id}"), None)
        if ch is None:  # 'All saved approaches': the approach the calculation used, if any
            used = next((row for row in self.rows if row.icao == icao and row.assessment is not None), None)
            if used is not None:
                from ...engine.flow import approach_overview
                from ...engine.charts import chart_labels
                cat = self._cat_for(icao, used.role)
                by_label = {v: k for k, v in chart_labels(charts, cat).items()}
                cid = next((by_label.get(o["approach"]) for o in approach_overview(used.assessment)
                            if o["status"] == "USED"), None)
                ch = next((c for c in charts if c.id == cid), None)
        if ch is None:
            ch = next((c for c in charts if c.approach_type != "CIRCLING"), None)
        return show_chart(self, icao, ch)

    def _fit_ap_table(self) -> None:
        """Step 5 table as tall as its rows (the form scrolls, not the table) - operator 2026-11-28: 'very small'."""
        t = self.ap_table
        rows = max(t.rowCount(), 6)
        rh = t.verticalHeader().defaultSectionSize()
        h = t.horizontalHeader().height() + rows * rh + 2 * t.frameWidth() + 4
        t.setMinimumHeight(h)
        t.setMaximumHeight(max(h, t.horizontalHeader().height() + t.rowCount() * rh + 2 * t.frameWidth() + 4))

    def _cat(self) -> str:
        ac = self.services.repo.get_aircraft(self.aircraft.currentData() or "")
        return (ac.approach_category if ac else "") or "C"

    def _vref(self) -> Optional[int]:
        t = self.vref.text().strip()
        return int(t) if t.isdigit() and int(t) > 0 else None

    def _cat_for(self, icao: str, role: str, airport=None) -> str:
        """Approach category of the minima shown / used: EDTO category C; USA / Canada airports per the operator
        sheet (Vref up to 140 kt C, above D - OPR-USCAN-001)."""
        from ...engine.region_rules import approach_category
        base = "C" if role == "EDTO" else self._cat()
        a = airport if airport is not None else self.services.repo.get_airport(icao)
        region = a.region if a else ""
        if not region:
            return base
        try:
            rules = self.services.repo.load_ruleset()
        except Exception:
            return base
        vref = self._vref()
        if vref is None:                          # default Vref of the aircraft type (operator 2026-12-25)
            ac = self.services.repo.get_aircraft(self.aircraft.currentData() or "")
            vref = ac.default_vref_kt if ac else None
        return approach_category(base, region, vref, rules)[0]

    @staticmethod
    def _chart_text(ch: ApproachChart, cat: str) -> str:
        m = ch.minima_for(cat)
        if not m:
            return f"{ch.label} - no CAT {cat} minima"
        h = m.dh_ft if m.dh_ft is not None else m.mdh_ft
        v = m.visibility() or m.rvr()
        return f"{ch.label}  {('DH' if m.dh_ft is not None else 'MDH')} {h} / {v.original if v else '?'}"

    def _enter_approach(self, icao=None) -> None:
        if not isinstance(icao, str) or not icao:  # (a button's clicked(bool) also arrives here)
            r = self.ap_table.currentRow()
            if r < 0:
                QMessageBox.information(self, "Approach", "Select the airport in the table first.")
                return
            icao = self.ap_table.item(r, 0).text()
        repo = self.services.repo
        a = repo.get_airport(icao)
        if a is None or a.reference_stub:  # create the airport record (name / country from the reference list)
            from ...data.geodata import US_TERRITORIES, airport_reference
            ref = airport_reference(icao)
            iso = ref[0] if ref else ""
            repo.save_airport_header(AirportInfo(icao, ref[1] if ref else icao,
                                                 country="" if iso in US_TERRITORIES else iso))
            a = repo.get_airport(icao)
        vu, ru = a.unit_defaults if a else ("M", "M")
        dlg = ApproachEntryDialog(icao, vu, self, rvr_unit=ru)
        if not dlg.exec() or dlg.chart is None:
            return
        try:
            cid = repo.save_chart(dlg.chart)
        except ValueError as exc:
            QMessageBox.warning(self, "Approach", f"Not saved: {exc}")
            return
        self._refresh_airports(select=(icao, cid))
        self.main.status(f"{icao}: {dlg.chart.label} saved in the Approach Minima Database.")

    def _selected_chart(self, action: str, icao: Optional[str] = None) -> Optional[tuple[str, ApproachChart]]:
        """(icao, chart) chosen in step 5 for the selected airport (or for ``icao`` given by the airport panel). If
        'All saved approaches' is chosen and the airport has exactly one, that one; otherwise the dispatcher is asked
        to choose it."""
        if icao is None:
            r = self.ap_table.currentRow()
            if r < 0:
                QMessageBox.information(self, "Approach", "Select the airport in the table first.")
                return None
            icao = self.ap_table.item(r, 0).text()
        else:
            r = next((k for k in range(self.ap_table.rowCount()) if self.ap_table.item(k, 0).text() == icao), -1)
        a = self.services.repo.get_airport(icao)
        charts = a.charts if a and not a.reference_stub else []
        if not charts:
            QMessageBox.information(self, "Approach", f"{icao}: no saved approach - use 'Enter approach...'.")
            return None
        data = str(self.ap_table.cellWidget(r, 2).currentData() or "") if r >= 0 else ""
        if data.startswith("chart:"):
            ch = next((c for c in charts if str(c.id) == data.split(":")[1]), None)
        else:
            ch = charts[0] if len(charts) == 1 else None
        if ch is None:  # 'All saved approaches': ask which one (operator 2026-11-28)
            ch = self.choose_chart(icao, charts, action)
            if ch is None:
                return None
        return icao, ch

    def choose_chart(self, icao: str, charts: list, action: str):
        """Let the dispatcher pick one of the airport's saved approaches."""
        from PySide6.QtWidgets import QInputDialog
        labels = [self._chart_text(c, self._cat()) for c in charts]
        text, ok = QInputDialog.getItem(self, "Approach", f"{icao}: which approach do you want to {action}?",
                                        labels, 0, False)
        if not ok or text not in labels:
            return None
        return charts[labels.index(text)]

    def _edit_approach(self, icao=None) -> None:
        sel = self._selected_chart("edit", icao if isinstance(icao, str) else None)
        if sel is None:
            return
        icao, ch = sel
        a = self.services.repo.get_airport(icao)
        vu, ru = a.unit_defaults if a else ("M", "M")
        dlg = ApproachEntryDialog(icao, vu, self, rvr_unit=ru, chart=ch)
        if not dlg.exec() or dlg.chart is None:
            return
        try:
            cid = self.services.repo.save_chart(dlg.chart)
        except ValueError as exc:
            QMessageBox.warning(self, "Approach", f"Not saved: {exc}")
            return
        self._refresh_airports(select=(icao, cid))
        self.main.status(f"{icao}: {dlg.chart.label} updated in the Approach Minima Database.")

    def _delete_approach(self) -> None:
        sel = self._selected_chart("delete")
        if sel is None:
            return
        icao, ch = sel
        if QMessageBox.question(self, "Delete approach", f"Delete {icao} {ch.label} from the Approach Minima "
                                "Database?") != QMessageBox.StandardButton.Yes:
            return
        self.services.repo.delete_chart(ch.id)
        self._refresh_airports()
        self.main.status(f"{icao}: {ch.label} deleted.")

    # ------------------------------------------------------------------ run
    def build_flight(self) -> tuple[Flight, list[str]]:
        from ...engine.charts import chart_snapshot
        problems = []
        etd, eta = _from_qdt(self.std.dateTime()), _from_qdt(self.sta.dateTime())
        if eta <= etd:
            problems.append("STA / ETA must be after STD / ETD.")
        if not self.captain.currentData():
            problems.append("Choose the captain: Experienced or Inexperienced (OM-A 6.1.4) - it changes the minima.")
        if not self.dispatcher.text().strip():
            problems.append("Enter the dispatcher name (Flight step, under Captain).")
        windows, edto_alts, enr_windows, enr_alts = {}, [], {}, []
        for icao, kind, f, t in self._edto_rows():
            if len(icao) != 4:
                continue
            alts, wins = (edto_alts, windows) if kind == "EDTO" else (enr_alts, enr_windows)
            alts.append(icao)
            s, e = window_times(f, t, etd)
            if s and e and e > s:
                wins[icao] = [int((s - etd).total_seconds() // 60), int((e - etd).total_seconds() // 60)]
            else:
                problems.append(f"{icao}: WX window missing or invalid (HHMM-HHMM).")
        planned = {}
        repo = self.services.repo
        for r in range(self.ap_table.rowCount()):
            icao, role = self.ap_table.item(r, 0).text(), self.ap_table.item(r, 1).text()
            data = self.ap_table.cellWidget(r, 2).currentData() or ""
            if not str(data).startswith("chart:"):
                continue
            a = repo.get_airport(icao)
            ch = next((c for c in (a.charts if a else []) if str(c.id) == data.split(":")[1]), None)
            snap = chart_snapshot(ch, self._cat_for(icao, role, a), a.elevation_ft) if ch else None
            if snap and icao not in planned:
                planned[icao] = snap
        fl = Flight(flight_number=self.flight_no.text().strip().upper() or "FLOW", flight_date=etd.date(), departure=self.dep.text().strip().upper(),
                    destination=self.dest.text().strip().upper(), alternates=self._alternates(),
                    registration=self.reg.text().strip().upper(), aircraft_type=self.aircraft.currentData() or "",
                    etd=etd, eta=eta, std=etd, sta=eta, times_basis="STD/STA",
                    commander_category=self.captain.currentData() or "",
                    dispatcher_name=" ".join(self.dispatcher.text().split()), vref_kt=self._vref(),
                    edto=bool(edto_alts), edto_alternates=edto_alts, edto_alternate_windows=windows,
                    edto_alternate_minutes={k: v for k, v in self._edto_minutes().items() if k in edto_alts},
                    enroute_alternates=enr_alts, enroute_alternate_windows=enr_windows,
                    planned_approaches=planned, forecast_only=True,
                    runway_conditions=self._runway_conditions())
        if len(fl.departure) != 4 or len(fl.destination) != 4:
            problems.insert(0, "Enter departure and destination (ICAO).")
        return fl, problems

    def build_inputs(self, fl: Flight, wx_text: Optional[str] = None,
                     notam_text: Optional[str] = None) -> dict[str, AirportDataInput]:
        """Per-airport data from the TAF and NOTAM boxes (or the texts given, Re-check)."""
        wx_text = self.wx.toPlainText() if wx_text is None else wx_text
        notam_text = self.notam_box.toPlainText() if notam_text is None else notam_text
        from ...parsers.briefing import split_briefing
        codes = list(dict.fromkeys([fl.departure, fl.destination] + fl.alternates + fl.edto_alternates
                                   + fl.enroute_alternates))
        now = datetime.now(UTC)
        from ...parsers.snowtam import parse_snowtam, strip_snowtams
        # SNOWTAMs (either box) are runway condition reports, never NOTAMs (operator 2026-12-14)
        wx_text, sw1 = strip_snowtams(wx_text)
        nt_text, sw2 = strip_snowtams(notam_text)
        snow: dict[str, list[str]] = {}
        for b in dict.fromkeys(sw1 + sw2):
            loc = parse_snowtam(b, now).location
            if loc in codes:
                snow.setdefault(loc, []).append(b)
        from ...engine.windows import taf_periods
        repo = self.services.repo

        def _isolated(c: str) -> bool:
            info = repo.get_airport(c)
            return bool(info and info.isolated)
        try:  # several TAFs of one airport: the newest valid for its period (operator 2026-12-26)
            periods = taf_periods(fl, repo.load_ruleset(), _isolated)
        except Exception:  # noqa: BLE001 - without periods: the newest TAF, as before
            periods = {}
        wx = split_briefing(wx_text, codes, now, periods)  # TAF box (+ runway lines)
        nt = split_briefing(nt_text, codes, now)  # NOTAM box
        nil = notam_text.strip().upper() in ("NIL", "NIL NOTAM", "NO NOTAM", "NONE")
        out = {}
        for c in codes:
            w, n = wx.per_airport.get(c, {}), nt.per_airport.get(c, {})
            # NOTAMs come from the NOTAM box; one pasted into the TAF box by mistake is still used. The same
            # briefing package imported into both boxes gives every NOTAM twice - each is used once.
            from ...parsers.notam import split_notams
            seen: dict[str, str] = {}
            for chunk in split_notams("\n\n".join(x for x in (n.get("notam", ""), w.get("notam", "")) if x)):
                seen.setdefault(" ".join(chunk.split()), chunk)
            notams = "\n\n".join(seen.values()) or ("NIL" if nil else "")
            taf = w.get("taf", "")
            if taf or notams or w.get("runways") or snow.get(c):
                out[c] = AirportDataInput(c, metar_raw="", taf_raw=taf,  # TAF only - METARs ignored
                                          notam_raw=notams, runways_raw=w.get("runways", ""), entered_at=now,
                                          snowtam_raw="\n\n".join(snow.get(c, [])))
        return out

    def run(self) -> None:
        if hasattr(self, "steps"):
            self._seen = set(range(len(self.steps)))  # after Calculate every step shows its problems
        from ...engine import assess_flight
        from ...engine.flow import flow_summary
        reg = self.reg.text().strip().upper()
        if reg and self._reg_entered():  # the registration decides the type (OM-A 2.3.3 fleet list)
            self.main.status(f"Aircraft type set to {self.aircraft.currentData()} from registration {reg} "
                             "(OM-A 2.3.3 fleet list).")
        fl, problems = self.build_flight()
        if problems:
            QMessageBox.warning(self, "Dispatch Flow", "\n".join(problems))
            if not fl.departure or not fl.destination or not fl.commander_category or not fl.dispatcher_name:
                if not fl.commander_category:  # no calculation without the captain (Q37)
                    self.open_drawer(self.captain)
                elif not fl.dispatcher_name:  # nor without the dispatcher name (operator 2026-12-13)
                    self.open_drawer(self.dispatcher)
                return
        repo = self.services.repo
        aircraft = repo.get_aircraft(fl.aircraft_type)
        inputs = self.build_inputs(fl)
        fa = assess_flight(fl, repo.get_airport, aircraft, inputs, repo.load_ruleset())
        self.last = fa
        self._last_inputs = inputs  # the data of this result (What would make it valid / Re-check)
        self.rows = flow_summary(fa, self._ack_sets())
        self._show_rows()
        dest = self._temp_dest_row()
        if dest is not None and dest.icao not in self._temp_fc:
            self.download_temperature(quiet=True)  # once per destination (operator 2026-12-20: every flight)
        self.close_drawer()
        self._save_flow()
        self.auto_check_nat()
        bad = [r.icao for r in self.rows if r.role == "EDTO" and r.status in (Status.INVALID, Status.UNKNOWN)]
        if bad:
            self.main.status(f"EDTO airport not usable / not confirmed: {', '.join(bad)} - step 3 'Suggest EDTO "
                             "airports...' lists other authorised airports.")
        # operator 2026-11-29: an EDTO airport or destination alternate that does not meet the conditions ->
        # suggestions open by themselves (once per set of failed airports, so recalculating does not reopen them)
        failed = [r for r in self.rows if r.role in ("EDTO", "60 MIN", "ALTN") and r.status == Status.INVALID]
        key = tuple(sorted(f"{r.role}:{r.icao}" for r in failed))
        if failed and key != getattr(self, "_suggested_for", None):
            self._suggested_for = key
            # EDTO first; failed 60-min airports in the window after (one en-route type per window)
            enr = "EDTO" if any(r.role == "EDTO" for r in failed) else "60 MIN"
            roles = tuple(x for x in ("ALTN", enr) if any(r.role == x for r in failed))
            shown = [r for r in failed if r.role in roles]
            if roles:
                self.suggest_edto("After Calculate - not usable: " + "; ".join(
                    f"{r.icao} {({'EDTO': 'EDTO', '60 MIN': '60-min airport'}).get(r.role, 'alternate')} "
                    f"({escape(r.result or 'conditions not met')})" for r in shown)
                    + ". Relevant authorised airports:", roles=roles,
                    replace=tuple(r.icao for r in shown if r.role == enr))
        elif not failed:
            self._suggested_for = None

    # ------------------------------------------------------------------ saved flights (Dashboard: reopen / edit)
    def flow_state(self) -> dict:
        """Everything the dispatcher entered, to reopen the flight later."""
        return {
            "flight_no": self.flight_no.text().strip().upper(), "dep": self.dep.text().strip().upper(),
            "dest": self.dest.text().strip().upper(), "aircraft": self.aircraft.currentData() or "",
            "reg": self.reg.text().strip().upper(), "std": _from_qdt(self.std.dateTime()).isoformat(),
            "sta": _from_qdt(self.sta.dateTime()).isoformat(), "captain": self.captain.currentData() or "",
            "dispatcher": " ".join(self.dispatcher.text().split()), "vref": self._vref(),
            "alternates": self._alternates(), "enroute": [list(e) for e in self._edto_rows(raw=True)],
            "briefing": self.wx.toPlainText(), "notams": self.notam_box.toPlainText(),
            "afp": self.afp.toPlainText(),
            "acks": {k: dict(v) for k, v in self.acks.items() if v},
            "rwycc": self._rwycc_rows(),
            "edto_page_note": self.edto_page_note.text() if not self.edto_page_note.isHidden() else "",
            "package": list(self._package_paths),
            "package_key": self._package_key, "package_mtime": self._package_mtime,
            "ofp_route": list(getattr(self, "_ofp_route", []) or []),
            "approaches": {self.ap_table.item(r, 0).text() + self.ap_table.item(r, 1).text():
                           self.ap_table.cellWidget(r, 2).currentData() for r in range(self.ap_table.rowCount())},
        }

    def _save_flow(self) -> None:
        from ...core.enums import Status
        st = [r.status for r in self.rows]
        edto = [r for r in self.rows if r.role == "EDTO"]
        result = {"suitable": sum(s in (Status.VALID, Status.CONDITIONAL) for s in st),
                  "not_suitable": sum(s == Status.INVALID for s in st),
                  "insufficient": sum(s == Status.UNKNOWN for s in st),
                  "edto": ("" if not edto else "NO-GO" if any(r.status == Status.INVALID for r in edto)
                           else "NOT CONFIRMED" if any(r.status == Status.UNKNOWN for r in edto) else "GO"),
                  "airports": [[r.icao, r.role, r.result] for r in self.rows]}
        from ...engine.flight_todo import flight_result
        result.update(flight_result(self.rows, getattr(self, "_tank_res", None)))  # flights board (2026-12-24)
        try:
            self.flow_id = self.services.repo.save_flow(self.flow_id, self.flow_state(), result)
            self.refresh_flights()
            self.main.status(f"Flight saved ({self.flight_no.text().strip() or 'no flight no.'} "
                             f"{self.dep.text().strip()}-{self.dest.text().strip()}) - reopen it from the Dashboard.")
        except Exception as exc:  # saving must never hide the result
            self.main.status(f"Flight NOT saved: {exc}")

    def load_flow(self, flow_id: int, calculate: bool = True) -> bool:
        """Open a saved flight for editing (Dashboard). Recalculates with the saved inputs."""
        st = self.services.repo.get_flow(flow_id)
        if st is None:
            return False
        if st.get("package") and (st.get("package_pending") or st.get("package_updated")):
            done = self._open_package_flight(flow_id, st, calculate)
            if done is not None:
                return done
        self.new_flight(confirm=False, open_drawer=False)
        self._package_key, self._package_mtime = st.get("package_key", ""), st.get("package_mtime") or 0
        self.flight_no.setText(st.get("flight_no", ""))
        self.dep.setText(st.get("dep", ""))
        self.dest.setText(st.get("dest", ""))
        i = self.aircraft.findData(st.get("aircraft", ""))
        if i >= 0:
            self.aircraft.setCurrentIndex(i)
        self.reg.setText(st.get("reg", ""))
        self._reg_entered()  # e.g. a flight saved with a demo type: the registration decides
        for key, w in (("std", self.std), ("sta", self.sta)):
            if st.get(key):
                d = datetime.fromisoformat(st[key])
                w.setDateTime(QDateTime(QDate(d.year, d.month, d.day), QTime(d.hour, d.minute)))
        # older saved flights kept only a tick box: ticked = inexperienced; unticked is ambiguous -> choose again
        cap = st.get("captain") or ("INEXPERIENCED" if st.get("inexperienced") else "")
        self.captain.setCurrentIndex(max(self.captain.findData(cap), 0))
        self.dispatcher.setText(st.get("dispatcher") or DEFAULT_DISPATCHER)  # saved before 2026-12-13: enter it
        self.vref.setText(str(st["vref"]) if st.get("vref") else "")
        for a in st.get("alternates", []):
            self.alt_list.addItem(a)
        self.edto_table.blockSignals(True)
        for icao, kind, frm, to in st.get("enroute", []):
            r = self.edto_table.rowCount()
            self.edto_table.insertRow(r)
            self._put_edto_row(r, icao, kind, frm, to)
        self.edto_table.blockSignals(False)
        for icao, rwy, codes in st.get("rwycc") or []:
            self._put_rwycc(icao, rwy, codes)
        self._package, self._package_paths = None, list(st.get("package") or [])
        self.summary_btn.setEnabled(bool(self._package_paths))
        self._refresh_package_tab()
        self.edto_page_note.setText(st.get("edto_page_note") or "")
        self.edto_page_note.setVisible(bool(st.get("edto_page_note")))
        self.wx.setPlainText(st.get("briefing", ""))
        self.notam_box.setPlainText(st.get("notams", ""))
        self._ofp_route = [list(x) for x in st.get("ofp_route") or []]
        if not self._ofp_route and st.get("package"):  # flight saved before the route was kept: read its OFP
            try:
                from ...parsers.flight_package import ofp_route_of_files
                flight, pts = ofp_route_of_files([str(x) for x in st.get("package")])
                if (flight.get("dep"), flight.get("dest")) == (st.get("dep", ""), st.get("dest", "")):
                    self._ofp_route = [list(x) for x in pts]
            except (OSError, ValueError):
                pass
        self._send_route_to_map()
        self.afp.setPlainText(st.get("afp", ""))  # the pasted ATC flight plan stays with the flight
        edto_map = self.main.page("EDTO Map") if hasattr(self.main, "page") else None
        if st.get("afp") and edto_map is not None and hasattr(edto_map, "fpl"):
            edto_map.fpl.setPlainText(st["afp"])
        self.acks = {k: dict(v) for k, v in (st.get("acks") or {}).items()}
        self._restore = dict(st.get("approaches", {}))
        self._refresh_airports()
        self._restore = {}
        self.flow_id = flow_id
        self.refresh_flights()
        if calculate and self.dep.text() and self.dest.text():
            if not self.captain.currentData() or not self.dispatcher.text().strip():
                # not recalculated before the captain is chosen (Q37) and the dispatcher named (2026-12-13)
                self.rows, self.last = [], None
                self._show_rows()
                if not self.captain.currentData():
                    self.open_drawer(self.captain)
                    self.main.status("Choose the captain (Experienced / Inexperienced) and press Calculate.")
                else:
                    self.open_drawer(self.dispatcher)
                    self.main.status("Enter the dispatcher name and press Calculate.")
            else:
                self.run()
        return True

    # ------------------------------------------------------------------ drawer
    def _place_drawer(self) -> None:
        host = self.drawer.parentWidget()
        r = host.rect()
        w, h = min(1140, r.width() - 48), min(800, r.height() - 36)
        self.shade.setGeometry(r)
        self.drawer.setGeometry(r.x() + (r.width() - w) // 2, r.y() + (r.height() - h) // 2, w, h)

    def open_drawer(self, focus: Optional[QWidget] = None) -> None:
        """Open the flight entry window at the step holding ``focus`` (default: the departure field)."""
        self._refresh_airports()
        focus = focus or self.dep
        k = next((i for i, (_t, _h, w) in enumerate(self.steps) if w is focus or w.isAncestorOf(focus)), 1)
        new = self.flow_id is None and not self.rows
        self.dlg_kind.setText("NEW FLIGHT" if new else "EDIT FLIGHT")

        self._place_drawer()
        self.shade.show()
        self.drawer.show()
        self.shade.raise_()
        self.drawer.raise_()
        self.go_step(k)
        # problems are shown for steps already visited (operator 2026-12-04: no errors before anything is entered);
        # an existing flight is complete data - every step is checked at once
        self._seen = set() if new else set(range(len(self.steps)))
        self._update_steps()
        focus.setFocus()

    def close_drawer(self) -> None:
        self.drawer.hide()
        self.shade.hide()

    def go_step(self, k: int) -> None:
        if not (0 <= k < len(self.steps)):
            return
        prev = self.step_stack.currentIndex()
        seen = self.__dict__.setdefault("_seen", set())
        if prev != k:
            seen.add(prev)  # left: its problems are shown from now on
        if k == len(self.steps) - 1:
            seen.update(range(len(self.steps)))  # review: everything
        self.step_stack.setCurrentIndex(k)
        if self.step_list.currentRow() != k:
            self.step_list.blockSignals(True)
            self.step_list.setCurrentRow(k)
            self.step_list.blockSignals(False)
        title, hint, _w = self.steps[k]
        self.step_count.setText(f"Step {k + 1} of {len(self.steps)}")
        self.step_title.setText(title)
        self.step_hint.setText(hint)
        last = k == len(self.steps) - 1
        self.back_btn.setEnabled(k > 0)
        self.next_btn.setText("Calculate" if last else f"Next: {self.steps[k + 1][0]}")
        self.calc_now.setVisible(not last)
        self._update_steps()

    def _next_step(self) -> None:
        k = self.step_stack.currentIndex()
        if k == len(self.steps) - 1:
            self.calculate_latest()
        else:
            self.go_step(k + 1)

    def _step_issues(self) -> list[list[tuple[str, str]]]:
        """Per step: [(level 'error' | 'warn', text)] - what is missing or inconsistent (operator 2026-12-04: no tick
        when something is missing or wrong). A heads-up only: the calculation itself decides the results."""
        from ...parsers.briefing import split_briefing
        from ...parsers.taf import parse_taf
        hhmm = re.compile(r"^([01]\d|2[0-3])[0-5]\d$")
        dep, dest = self.dep.text().strip().upper(), self.dest.text().strip().upper()
        std, sta = _from_qdt(self.std.dateTime()), _from_qdt(self.sta.dateTime())
        steps: list[list[tuple[str, str]]] = [[] for _ in self.steps]
        # 2 flight
        f = steps[1]
        for code, name in ((dep, "Departure"), (dest, "Destination")):
            if not code:
                f.append(("error", f"{name} missing"))
            elif not re.fullmatch(r"[A-Z]{4}", code):
                f.append(("error", f"{name} '{code}' is not an ICAO code"))
        if dep and dep == dest:
            f.append(("warn", "Departure and destination are the same"))
        if not self.aircraft.currentData():
            f.append(("error", "Aircraft type missing"))
        reg = self.reg.text().strip().upper()
        if not reg:
            f.append(("warn", "Registration missing (EDTO approval is per registration)"))
        else:
            k = self._fleet_index(reg)
            if k < 0:
                f.append(("warn", f"{reg} is not in the Ops Specs fleet list"))
            elif k != self.aircraft.currentIndex():
                f.append(("error", f"{reg} is a {self.aircraft.itemText(k).split(' - ')[0]}, not the type chosen"))
        if sta <= std:
            f.append(("error", "STA is not after STD"))
        elif (sta - std).total_seconds() > 20 * 3600:
            f.append(("warn", "Flight time over 20 h - check STD / STA"))
        if not self.captain.currentData():
            f.append(("error", "Captain not chosen"))
        if not self.dispatcher.text().strip():
            f.append(("error", "Dispatcher name not entered"))
        # 3 destination alternates
        for alt in self._alternates():
            if not re.fullmatch(r"[A-Z]{4}", alt):
                steps[2].append(("error", f"'{alt}' is not an ICAO code"))
            elif alt == dest:
                steps[2].append(("error", f"{alt} is the destination"))
        # 4 en-route airports
        windows: dict[str, tuple[datetime, datetime]] = {}
        for icao, kind, frm, to in self._edto_rows():
            if not re.fullmatch(r"[A-Z]{4}", icao):
                steps[3].append(("error", f"'{icao or '(empty)'}' is not an ICAO code"))
                continue
            if not frm or not to:
                steps[3].append(("warn", f"{icao}: no WX window"))
            elif not (hhmm.match(frm) and hhmm.match(to)):
                steps[3].append(("error", f"{icao}: WX window {frm}-{to} is not HHMM"))
            else:
                ws = std.replace(hour=int(frm[:2]), minute=int(frm[2:]))
                if ws < std - timedelta(hours=2):
                    ws += timedelta(days=1)
                we = ws.replace(hour=int(to[:2]), minute=int(to[2:]))
                if we <= ws:
                    we += timedelta(days=1)
                windows[icao] = (ws, we)
        # 5 TAF and NOTAM: a TAF for every airport, covering the time it is used
        wx = self.wx.toPlainText().strip()
        uses = [(dep, "DEP", std, std)] if len(dep) == 4 else []
        for icao, role in self._flight_airports():
            if role in ("DEST", "ALTN"):
                uses.append((icao, role, sta, sta))  # arrival time
            else:  # en-route: its WX window; without a valid window only the presence of the TAF is checked
                t0, t1 = windows.get(icao, (None, None))
                uses.append((icao, role, t0, t1))
        key = (wx, tuple(uses), datetime.now(timezone.utc).strftime("%Y%m%d%H%M"))  # expiry moves with the clock
        if getattr(self, "_taf_cache", (None,))[0] != key:
            found = {}
            if wx:
                try:
                    per = split_briefing(wx, list(dict.fromkeys(u[0] for u in uses)), std).per_airport
                    found = {i: (per.get(i) or {}).get("taf", "") for i in per}
                except Exception:  # noqa: BLE001 - an unreadable box is reported by the calculation
                    found = {}
            issues = []
            if not wx:
                issues.append(("error", "No TAF pasted"))
            for icao, role, t0, t1 in uses:
                raw = found.get(icao, "") if wx else ""
                if wx and not raw:
                    issues.append(("error", f"No TAF for {icao}"))
                elif raw:
                    try:
                        t = parse_taf(raw, std)
                        if t.valid_to and t.valid_to < datetime.now(timezone.utc):
                            issues.append(("error", f"TAF {icao} expired ({t.valid_to:%d %H%MZ})"))
                        elif t0 is not None and not t.covers(t0, t1):
                            issues.append(("warn", f"TAF {icao} does not cover {t0:%d %H%MZ}"
                                                   + (f"-{t1:%H%MZ}" if t1 != t0 else "")))
                    except Exception:  # noqa: BLE001
                        issues.append(("warn", f"TAF {icao} could not be read"))
            self._taf_cache = (key, issues)
        steps[4] += self._taf_cache[1]
        if not self.notam_box.toPlainText().strip():
            steps[4].append(("warn", "No NOTAM pasted (type NIL if checked and none)"))
        # 6 approaches
        for r in range(self.ap_table.rowCount()):
            it, combo = self.ap_table.item(r, 0), self.ap_table.cellWidget(r, 2)
            if it is not None and combo is not None and combo.currentData() == "none":
                steps[5].append(("error", f"No approach saved for {it.text()}"))
        return steps

    def _step_state(self) -> list[tuple[str, str]]:
        """(summary, state) of each step: 'ok' (complete and consistent), 'warn', 'error' or 'todo' (nothing yet)."""
        dep, dest = self.dep.text().strip().upper(), self.dest.text().strip().upper()
        n_alt, n_er, n_ap = self.alt_list.count(), self.edto_table.rowCount(), self.ap_table.rowCount()
        wx = self.wx.toPlainText().strip()
        notam = self.notam_box.toPlainText().strip()
        afp = bool(self.afp.toPlainText().strip())
        issues = [sorted(its, key=lambda x: x[0] != "error") for its in self._step_issues()]  # errors first
        self.step_issue_list = issues
        base = [
            ("Pasted" if afp else "Optional", afp),
            (f"{dep} \u2192 {dest}" if dep and dest else "Route, aircraft, times, captain, dispatcher", bool(dep or dest)),
            (f"{n_alt} added" if n_alt else "None added", n_alt > 0),
            (f"{n_er} added" if n_er else "None added", n_er > 0),
            (("TAF pasted" if wx else "No TAF") + " · " + ("NOTAM pasted" if notam else "no NOTAM"),
             bool(wx or notam)),
            (f"{n_ap} airport{'s' if n_ap != 1 else ''}" if n_ap else "Airports appear here", n_ap > 0),
            ("", False),
        ]
        out = []
        seen, cur = getattr(self, "_seen", set()), self.step_stack.currentIndex()
        for k, ((summary, has), its) in enumerate(zip(base, issues)):
            if its and (k not in seen or k == cur):  # not reached yet / being edited: no flag, no tick
                out.append((summary, "todo"))
                continue
            levels = {lv for lv, _t in its}
            if "error" in levels:
                state = "error"
            elif "warn" in levels:
                state = "warn"
            else:
                state = "ok" if has else "todo"
            if its:
                more = f" (+{len(its) - 1})" if len(its) > 1 else ""
                summary = its[0][1] + more
            out.append((summary, state))
        out[-1] = ("", "todo")
        return out

    def _update_steps(self, *_a) -> None:
        if not hasattr(self, "step_list"):
            return
        for k, (summary, done) in enumerate(self._step_state()):  # noqa: B007
            it = self.step_list.item(k)
            it.setData(STEP_SUB, summary)
            it.setData(STEP_DONE, done)  # state: 'ok' / 'warn' / 'error' / 'todo'
            its = self.step_issue_list[k] if k < len(self.step_issue_list) else []
            it.setToolTip("\n".join(t for _lv, t in its))
        dep, dest = self.dep.text().strip().upper(), self.dest.text().strip().upper()
        fno = self.flight_no.text().strip().upper()
        self.dlg_route.setText(" · ".join(x for x in (fno, f"{dep} \u2192 {dest}" if dep and dest else "") if x))
        self.dlg_route.setVisible(bool(self.dlg_route.text()))
        if self.step_stack.currentIndex() == len(self.steps) - 1:
            self._render_review()

    def _render_review(self) -> None:
        """Last step: everything entered, with what is missing - each line links back to its step."""
        st = self.flow_state()
        missing = [(lv, t, k) for k, its in enumerate(getattr(self, "step_issue_list", [])) for lv, t in its]
        cap = {"EXPERIENCED": "Experienced", "INEXPERIENCED": "Inexperienced"}.get(st["captain"], "not chosen")
        er = ", ".join(f"{e[0]} ({e[1]}{' ' + e[2] + '-' + e[3] if len(e) > 3 and e[2] else ''})"
                       for e in st["enroute"]) or "none"
        rows = [("Flight", f"{st['flight_no'] or '-'}  {st['dep'] or '?'} \u2192 {st['dest'] or '?'}", 1),
                ("Aircraft", f"{self.aircraft.currentText()}  {st['reg']}", 1),
                ("STD / STA", f"{self.std.text()}  \u2192  {self.sta.text()}", 1),
                ("Captain", cap, 1),
                ("Dispatcher", st["dispatcher"] or "not entered", 1),
                ("Destination alternates", ", ".join(st["alternates"]) or "none", 2),
                ("En-route airports", er, 3),
                ("TAF / NOTAM", self.step_list.item(4).data(STEP_SUB) or "", 4),
                ("Approaches", self.step_list.item(5).data(STEP_SUB) or "", 5)]
        html = ["<table width='100%' cellspacing='0' cellpadding='7'>"]
        for label, value, k in rows:
            html.append(f"<tr><td width='190' style='color:var(--muted)'>{escape(label)}</td>"
                        f"<td><b>{escape(value)}</b></td><td align='right'><a href='step:{k}' "
                        f"style='color:var(--accent); text-decoration:none'>Edit</a></td></tr>")
        html.append("</table>")
        if missing:
            html.append("<h4 style='color:var(--invalid)'>Before you calculate</h4><ul>")
            html += [f"<li><a href='step:{k}' style='color:var(--{'invalid' if lv == 'error' else 'cond'})'>"
                     f"{escape(self.steps[k][0])}: {escape(t)}</a></li>" for lv, t, k in missing]
            html.append("</ul><p style='color:var(--muted)'>Red = missing or wrong (the result would be UNKNOWN or "
                        "wrong); amber = check it. You can still calculate.</p>")
        else:
            html.append("<p style='color:var(--valid)'><b>The flight is complete - press Calculate.</b></p>")
        self.review.setHtml(resolve("".join(html)))

    def _has_flight(self) -> bool:
        return bool(self.last or self.dep.text().strip() or self.dest.text().strip() or self.alt_list.count()
                    or self.edto_table.rowCount() or self.wx.toPlainText().strip()
                    or self.notam_box.toPlainText().strip() or self.afp.toPlainText().strip())

    def new_flight(self, confirm: bool = True, open_drawer: bool = True) -> None:
        """Clear every input and result and open the flight entry. Saved approaches / airports are kept."""
        if confirm and self._has_flight() and QMessageBox.question(
                self, "New flight", "Start a new flight?\n(The current flight is kept in the Dashboard if it was "
                                    "calculated; saved approaches are kept.)"
        ) != QMessageBox.StandardButton.Yes:
            return
        for w in (self.flight_no, self.dep, self.dest, self.reg, self.alt_in, self.edto_in, self.edto_from,
                  self.edto_to):
            w.clear()
        self.flow_id = None  # the previous flight stays saved; Calculate will save this one as a new flight
        self.acks = {}
        self._temp_manual, self._temp_fc = None, {}
        if hasattr(self, "temp_oat"):
            self.temp_oat.clear()
            self.tank_card.hide()
            self._tank_res = None
        self._suggested_for = None  # a new flight gets its own EDTO suggestions
        self.set_nat_status(None)
        self.wx.clear()
        self.notam_box.clear()
        self.afp.clear()
        self.afp_note.setText("")
        self.captain.setCurrentIndex(0)
        self.dispatcher.setText(DEFAULT_DISPATCHER)  # every new flight: the dispatcher enters the name (2026-12-13)
        self.vref.clear()
        self.alt_list.clear()
        self.edto_table.setRowCount(0)
        self.edto_page_note.clear()
        self.edto_page_note.hide()
        self._kind_chosen = False
        self._package, self._package_paths = None, []
        self._package_key, self._package_mtime = "", 0.0
        self.summary_btn.setEnabled(False)
        self._refresh_package_tab()
        self._refresh_edto_choices()
        self.rwycc_table.setRowCount(0)
        self.rwycc_table.hide()
        self.rwycc_icao.clear()
        self.ap_table.setRowCount(0)
        self._fit_lists()
        fresh_std, fresh_sta = _dt_edit(10), _dt_edit(14)
        self.std.setDateTime(fresh_std.dateTime())
        self.sta.setDateTime(fresh_sta.dateTime())
        self.rows, self.last = [], None
        self.route_lbl.setText("Dispatch Flow")
        self.route_strip.set_flight("", "", None, None)
        self.route_strip.hide()
        self.ac_card.hide()
        self.verdict_lbl.setText("")
        self.summary.setText("Press Edit flight to enter the flight.")
        for lab in (self.d_title, self.d_sub):
            lab.setText("")
        self.d_action.hide()
        self.d_use.setVisible(False)
        self.d_chart.setVisible(False)
        self.d_enter.setVisible(False)
        self.d_edit.setVisible(False)
        self.d_find.setVisible(False)
        self.detail.clear()
        for w in (self.taf_view, self.notam_view, self.checks_view, self.approaches_view):
            w.clear()
        self.info_tabs.setTabText(self._tab_i("approaches"), "Approaches")
        self.info_tabs.setTabText(self._tab_i("notams"), "NOTAMs")
        self.info_tabs.setTabText(self._tab_i("checks"), "Checks")
        self._mark_checks_tab(None)
        self._mark_notams_tab(0)
        self._empty_state()
        self.flight_list.clearSelection()
        if open_drawer:
            self.open_drawer(self.afp)

    # ------------------------------------------------------------------ board
    def _clear_strip(self) -> None:
        _clear_layout(self.strip_lay)
        self.cards = []

    FLIGHTS_KEY = "ui/flights_panel_hidden"

    def _toggle_flights(self, show: bool, save: bool = True) -> None:
        """The saved flights list beside the flight (2026-12-04) - replaced by the flights board (redesign
        2026-12-24): it stays hidden; 'Today's flights' goes back to the board."""
        self.flights_panel.hide()
        self.show_flights_btn.hide()

    def _restore_flights_panel(self) -> None:
        self._toggle_flights(False, save=False)

    VIEW_KEY = "ui/route_view"

    def set_route_view(self, mode: str, save: bool = True) -> None:
        """'timeline' (default) or 'table' - the airports of the route (operator 2026-12-04)."""
        timeline = mode != "table"
        self.route_stack.setCurrentIndex(0 if timeline else 1)
        (self.view_timeline if timeline else self.view_table).setChecked(True)
        self.route_title.setText("ROUTE TIMELINE (UTC)" if timeline else "AIRPORTS OF THE ROUTE")
        if save:
            from ..theme import app_settings
            app_settings().setValue(self.VIEW_KEY, "timeline" if timeline else "table")
        self._fit_table()

    def _restore_route_view(self) -> None:
        from ..theme import app_settings
        self.set_route_view(str(app_settings().value(self.VIEW_KEY, "timeline")), save=False)

    def _fit_table(self) -> None:
        """Route area as tall as its content: the airport timeline, or the table lines (up to 10)."""
        if self.route_stack.currentIndex() == 0:
            h = self.timeline.height() + 16
            self.timeline_frame.setFixedHeight(h)
            self.route_stack.setFixedHeight(h)
            return
        n = max(1, len(self.cards))
        line = max((c.sizeHint().height() for c in self.cards), default=60)
        h = min(n, 10) * line + 2
        self.strip_sa.setMinimumHeight(h)
        self.strip_sa.setMaximumHeight(h)
        self.route_table.setMaximumHeight(h + 36)
        self.route_stack.setFixedHeight(h + 36)

    def _empty_state(self) -> None:
        self._taf_state = None  # the TAF download note belongs to the flight that was calculated
        if hasattr(self, "taf_note"):
            self._show_taf_note()
        for b_ in (getattr(self, "recheck_btn", None), getattr(self, "timeline_btn", None)):
            if b_ is not None:
                b_.setEnabled(False)
        self._clear_strip()
        lab = QLabel("No flight calculated yet. Press <b>Edit flight</b>, enter the flight, paste the briefing "
                     "and press Calculate - or reopen a saved flight on the left.")
        lab.setObjectName("Muted")
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setWordWrap(True)
        lab.setContentsMargins(18, 18, 18, 18)
        self.strip_lay.addWidget(lab)
        self.strip_lay.addStretch(1)
        self.strip_sa.setMinimumHeight(64)
        self.strip_sa.setMaximumHeight(64)
        self.route_table.setMaximumHeight(100)
        self.timeline.set_rows([])
        self.flight_tl.set_timeline(None, [])
        self.check_panel.hide()
        _clear_layout(self.ladder_box)
        self.sub_lbl.setText("No flight open")
        self.verdict_bar.set_status(None)
        self.verdict_find.hide()
        if hasattr(self.main, "set_title_flight"):
            self.main.set_title_flight("", None)

    def _show_rows(self) -> None:
        self.rows = route_order(self.rows)
        self._clear_strip()
        fl = self.last.flight if self.last else None
        if fl:
            self.route_lbl.setText(f"{fl.departure} \u2192 {fl.destination}")
            self.route_strip.set_flight(fl.departure, fl.destination, fl.etd, fl.eta)
            self.route_strip.show()
            self.ac_card.value.setText(fl.registration or fl.aircraft_type or "-")
            self.ac_card.sub.setText("  ·  ".join(x for x in (
                fl.aircraft_type if fl.registration else "",
                f"EDTO {fl.edto_diversion_time_min}" if fl.edto and fl.edto_diversion_time_min else "") if x))
            self.ac_card.show()
            sub = [fl.flight_number or "No flight no.", fl.aircraft_type, fl.registration,
                   f"Dispatcher {fl.dispatcher_name}" if fl.dispatcher_name else ""]
            if fl.edto and fl.edto_diversion_time_min:
                sub.append(f"EDTO {fl.edto_diversion_time_min} min")
            self.sub_lbl.setText("  \u00b7  ".join(x for x in sub if x))
        head, st, counts = verdict(self.rows)
        # redesign 2026-12-24: the headline is the worst airport result (INVALID > UNKNOWN > CONDITIONAL > VALID),
        # the same as on the flights board; the EDTO verdict stays next to it
        from ...engine.flight_todo import LABEL, overall
        worst = overall(self.rows)
        if worst is not None:
            self.verdict_lbl.setText(LABEL[worst])
            self.summary.setText("  ·  ".join(x for x in (head if head.startswith("EDTO") else "", counts) if x))
            self.verdict_bar.set_status(worst)
        else:
            self.verdict_lbl.setText(head)
            self.summary.setText(counts)
            self.verdict_bar.set_status(st)
        self.verdict_lbl.setStyleSheet("")
        if fl and hasattr(self.main, "set_title_flight"):     # title bar: the open flight + GO / NO-GO
            self.main.set_title_flight("  ".join(x for x in (fl.flight_number or "",
                                                              f"{fl.departure} \u2192 {fl.destination}") if x),
                                       worst)
        bad = self._replace_target()
        self.verdict_find.setVisible(False)  # each 'to resolve' card has its own 'Find replacement...'
        self.verdict_find.setEnabled(bad is not None)
        if bad is not None:
            self.verdict_find.setText({"EDTO": "Find EDTO airport...", "60 MIN": "Find 60-min airport..."}.get(
                self.rows[bad].role, "Find alternate..."))
        for i, row in enumerate(self.rows):
            card = AirportCard(i, row, last=i == len(self.rows) - 1)
            card.clicked.connect(self.select_airport)
            card.chart.connect(lambda k: self.show_chart(self.rows[k].icao, self.rows[k].role))
            self.strip_lay.addWidget(card)
            self.cards.append(card)
        self.strip_lay.addStretch(1)
        self.timeline.set_rows(self.rows, fl.etd if fl else None, fl.eta if fl else None)
        self._fill_flight_timeline()
        self._refresh_package_tab()
        for b_ in (self.recheck_btn, self.timeline_btn):
            b_.setEnabled(self.last is not None)
        self._fit_table()
        if self.rows:
            # open on the most serious problem: not suitable, then insufficient data, else the first airport
            worst = next((i for st in (Status.INVALID, Status.UNKNOWN)
                          for i, r in enumerate(self.rows) if r.status == st), 0)
            self.select_airport(worst)
        self.fill_temperature()

    # ---- flight screen (redesign 2026-12-24): airport timeline and the 'to resolve' cards
    def _fill_flight_timeline(self) -> None:
        from ...engine.timeline import build
        from ..route_board import card_values
        tl = build(self.last, self._ack_sets()) if self.last is not None and self.rows else None
        lane_rows = []
        if tl is not None:
            short = {"DEP": "Departure", "DEST": "Destination", "ALTN": "Alternate", "EDTO": "EDTO",
                     "60 MIN": "60-min", "T/O ALTN": "T/O alternate"}
            for lane in tl.lanes:
                k = next((i for i, r in enumerate(self.rows) if r.icao == lane.icao and r.role == lane.role), -1)
                lane_rows.append(k)
                if k >= 0:
                    req = card_values(self.rows[k])[0]
                    if req != "-":  # '400 ft · R1350' -> '400 ft / RVR 1350 m'
                        req = re.sub(r"\bR(\d+)", r"RVR \1", req).replace(" · ", " / ")
                        req += " m" if req[-1:].isdigit() else ""
                    lane.subtitle = f"{short.get(lane.role, lane.role)}" + (f" · needs {req}" if req != "-" else "")
        if tl is not None:  # route order, as the airports below (departure, en-route, destination, alternates)
            order = sorted(range(len(tl.lanes)), key=lambda j: (lane_rows[j] < 0, lane_rows[j]))
            tl.lanes = [tl.lanes[j] for j in order]
            lane_rows = [lane_rows[j] for j in order]
        fl = self.last.flight if self.last is not None else None
        self.flight_tl.set_timeline(tl, lane_rows, fl.etd if fl else None, fl.eta if fl else None,
                                    datetime.now(UTC))
        self.flight_tl.select_row(self.sel)

    def _render_todo(self) -> None:
        """Under the verdict: what is left to resolve, one card each, with the next step (engine/flight_todo)."""
        from ...engine.flight_todo import review_list, split_by_verdict, todo_items
        box = self.verdict_bar.todo_box
        _clear_layout(box)
        if not self.rows:
            return
        items = todo_items(self.rows, getattr(self, "_tank_res", None))
        why, _also = split_by_verdict(items)
        # the box: only what stops the dispatch (operator 2026-12-25); the rest is the checklist below it.
        # Q38 (operator 2026-12-26): a 60-min en-route airport that does not fit - a warning card after them
        for it in why[:8] + [x for x in items if x["kind"] == "warning"]:
            box.addWidget(self._todo_card(it))
        if len(why) > 8:
            more = QLabel(f"+ {len(why) - 8} more - see the airports on the timeline below.")
            more.setObjectName("Muted")
            box.addWidget(more)
        checklist = review_list(self.rows, getattr(self, "_tank_res", None))
        if not why and (any(x["kind"] == "warning" for x in items)
                        or any(x["can_tick"] and not x["reviewed"] for x in checklist)):
            note = QLabel("Nothing makes this flight NO-GO. The items below still need your review before dispatch.")
            note.setWordWrap(True)
            note.setStyleSheet(f"color:{status_color(Status.CONDITIONAL)}; background:transparent;")
            box.addWidget(note)
        self._render_checklist(checklist)

    def _render_checklist(self, checklist: list) -> None:
        """Left column (layout A, operator 2026-12-25): every airport of the flight once - status, roles, why NOT
        SUITABLE or what to review, and a 'Reviewed' tick (= the existing 'Checked' ticks of all its open items).
        Click a line = that airport on the right. The advice (tankering) below."""
        from ...engine.flight_todo import airport_list
        lay = self.review_frame.layout()
        _clear_layout(lay)
        self.review_ticks = {}
        self._airport_rows = {}
        items = airport_list(self.rows)
        advice = [x for x in checklist if x["row"] < 0]
        self.review_frame.setVisible(bool(items or advice))
        if not (items or advice):
            return
        tickable = [x for x in items if x["can_tick"]]
        head = QHBoxLayout()
        t_ = QLabel("AIRPORTS")
        t_.setObjectName("ListHead")
        head.addWidget(t_)
        head.addStretch(1)
        if tickable:
            c_ = QLabel(f"{sum(x['reviewed'] for x in tickable)} of {len(tickable)} reviewed")
            c_.setObjectName("Muted")
            head.addWidget(c_)
        lay.addLayout(head)
        lay.addSpacing(4)
        colours = {"check": status_color(Status.CONDITIONAL), "notam": pal("muted"),
                   "caution": status_color(Status.INVALID), "advice": status_color(Status.CONDITIONAL)}
        icons = {Status.INVALID: "\u2717", Status.UNKNOWN: "?", Status.CONDITIONAL: "!", Status.VALID: "\u2713"}
        for it in items:
            st = it["status"]
            if st == Status.CONDITIONAL and it["reviewed"]:
                st = Status.VALID
            row = _ClickFrame()
            row.setObjectName("AirportRow")
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.setToolTip("Open this airport on the right (TAF, NOTAMs, checks, minima)")
            row.clicked.connect(lambda k=it["row"]: self.select_airport(k))
            g = QGridLayout(row)
            g.setContentsMargins(8, 6, 8, 6)
            g.setHorizontalSpacing(8)
            g.setVerticalSpacing(1)
            ic = QLabel(icons.get(st, ""))
            ic.setFixedWidth(14)
            ic.setStyleSheet(f"color:{status_color(st)}; font-weight:800; background:transparent;")
            g.addWidget(ic, 0, 0, Qt.AlignmentFlag.AlignTop)
            name = QLabel(f"<b>{escape(it['icao'])}</b>&nbsp; <span style='color:{pal('muted')};'>"
                          f"{escape(it['title'])}</span>")
            name.setTextFormat(Qt.TextFormat.RichText)
            name.setWordWrap(True)
            name.setStyleSheet("background:transparent;")
            g.addWidget(name, 0, 1)
            lines = []
            if it["reason"]:
                lines.append(f"<span style='color:{status_color(it['status'])};'>{escape(it['reason'])}</span>")
            if it["tags"]:
                lines.append(" &middot; ".join(
                    f"<span style='color:{pal('muted') if it['reviewed'] else colours[k]};'>{escape(t)}</span>"
                    for t, k, _tip in it["tags"]))
            if it["reviewed"]:
                lines.append(f"<span style='color:{status_color(Status.VALID)};'>reviewed</span>")
            if lines:
                d_ = QLabel("<br>".join(lines))
                d_.setTextFormat(Qt.TextFormat.RichText)
                d_.setWordWrap(True)
                d_.setStyleSheet("background:transparent; font-size:8.5pt;")
                d_.setToolTip("\n".join(tip for _t, _k, tip in it["tags"]))
                g.addWidget(d_, 1, 1)
            if it["can_tick"]:
                cb = QCheckBox()
                cb.setToolTip("Reviewed: ticks 'Checked' on every open item of this airport (all its roles - see "
                              "Checks).")
                cb.setChecked(it["reviewed"])
                cb.toggled.connect(lambda on, ks=tuple(it["rows"]): self.review_airport(ks, on))
                g.addWidget(cb, 0, 2, Qt.AlignmentFlag.AlignTop)
                self.review_ticks[it["icao"] + "|" + it["roles"][0]] = cb
            g.setColumnStretch(1, 1)
            lay.addWidget(row)
            self._airport_rows[it["icao"]] = (row, it["rows"])
        for it in advice:
            lay.addSpacing(6)
            h_ = QLabel("ADVICE")
            h_.setObjectName("ListHead")
            lay.addWidget(h_)
            adv = _ClickFrame()
            adv.setObjectName("AirportRow")
            adv.setCursor(Qt.CursorShape.PointingHandCursor)
            adv.clicked.connect(lambda: self.show_item(-1, "temperature"))
            av = QVBoxLayout(adv)
            av.setContentsMargins(8, 6, 8, 6)
            txt = QLabel(f"<b>{escape(it['title'])}</b><br><span style='color:{colours['advice']};'>"
                         + "<br>".join(escape(t) for t, _k, _tip in it["tags"]) + "</span>")
            txt.setTextFormat(Qt.TextFormat.RichText)
            txt.setWordWrap(True)
            txt.setStyleSheet("background:transparent; font-size:8.5pt;")
            av.addWidget(txt)
            lay.addWidget(adv)
        self._mark_airport_row()

    def _mark_airport_row(self) -> None:
        """Highlight the airport shown on the right in the left column."""
        for _icao, (frame, rows) in getattr(self, "_airport_rows", {}).items():
            try:
                on = self.sel in rows
                frame.setStyleSheet(
                    f"QFrame#AirportRow {{ background:{pal('sel') if on else 'transparent'}; border:none; "
                    f"border-left:3px solid {pal('accent') if on else 'transparent'}; border-radius:6px; }}"
                    f"QFrame#AirportRow:hover {{ background:{pal('sel') if on else pal('hover')}; }}")
            except RuntimeError:  # replaced by a new list
                pass

    def review_airport(self, rows, on: bool) -> None:
        """'Reviewed' tick: acknowledge (or un-acknowledge) every open 'to check' item of the airport - of all its
        roles (one checklist line per airport) - then re-decide the results without recalculating (same as ticking
        each 'Checked' in Checks)."""
        from ...engine.flow import flow_summary
        rows = [rows] if isinstance(rows, int) else list(rows)
        rows = [k for k in rows if 0 <= k < len(self.rows)]
        if not rows or self.last is None:
            return
        now = datetime.now(UTC).strftime("%d %H%MZ")
        for k in rows:
            r = self.rows[k]
            key = f"{r.icao}|{r.role}"
            if on:
                for c in r.conditions:
                    if c not in r.acknowledged:
                        self.acks.setdefault(key, {})[c] = now
            else:
                for c in r.acknowledged:
                    self.acks.get(key, {}).pop(c, None)
        sel = (self.rows[self.sel].icao, self.rows[self.sel].role) if 0 <= self.sel < len(self.rows) else None
        self.rows = flow_summary(self.last, self._ack_sets())
        self._show_rows()
        idx = next((k for k, x in enumerate(self.rows) if sel and (x.icao, x.role) == sel), None)
        if idx is not None:
            self.select_airport(idx)
        self._save_flow()

    def _todo_card(self, it: dict) -> QFrame:
        """One reason under the verdict - stacked (chip + airport, reason, buttons) to fit the left column (layout A,
        operator 2026-12-25)."""
        from ...palette import status_bg as _sbg
        st = Status(it["status"])
        card = QFrame()
        card.setObjectName("TodoCard")
        card.setStyleSheet(f"QFrame#TodoCard {{ background:{pal('panel')}; border:1px solid {pal('border')}; "
                           f"border-left:4px solid {status_color(st)}; border-radius:8px; }}")
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(4)
        word = {"advice": "ADVICE", "caution": "CAUTION", "warning": "WARNING"}.get(it["kind"]) or {
            Status.INVALID: "NOT SUITABLE", Status.UNKNOWN: "NO DATA", Status.CONDITIONAL: "CHECK"}.get(st, st.value)
        top = QHBoxLayout()
        top.setSpacing(8)
        chip = QLabel(word)
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip.setFixedHeight(20)
        chip.setStyleSheet(f"background:{_sbg(st)}; color:{status_color(st)}; font-weight:700; font-size:8pt; "
                           "border-radius:10px; padding:0 8px;")
        top.addWidget(chip)
        title = QLabel(it["title"])
        title.setObjectName("TodoTitle")
        title.setWordWrap(True)
        top.addWidget(title, 1)
        v.addLayout(top)
        main_text, _, caution = it["text"].partition("\nCAUTION NOTAM: ")
        text = QLabel(main_text)
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(text)
        if caution:      # closures in force during the window: red line under the reason (mockup 2026-12-25)
            cl = QLabel("CAUTION NOTAM: " + caution)
            cl.setWordWrap(True)
            cl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cl.setStyleSheet(f"color:{status_color(Status.INVALID)}; background:transparent;")
            v.addWidget(cl)
        row = it["row"]
        buttons = []
        if it["kind"] in ("airport", "caution", "warning"):
            buttons.append(("Show on timeline", lambda _c=False, k=row: self.show_item(k, "taf"), False))
        main = {"replace": ("Find replacement...", "replace"), "notams": ("Review NOTAMs", "notams"),
                "details": ("Show details", "checks"), "temperature": ("Details", "temperature")}[it["action"]]
        buttons.append((main[0], lambda _c=False, k=row, a=main[1]: self.show_item(k, a),
                        it["action"] == "replace"))
        br = QHBoxLayout()
        br.setSpacing(6)
        for label, fn, primary in buttons:
            b_ = QPushButton(label)
            if primary:
                b_.setObjectName("Primary")
            b_.clicked.connect(fn)
            br.addWidget(b_)
        br.addStretch(1)
        v.addLayout(br)
        return card

    def show_item(self, row: int, what: str) -> None:
        """A 'to resolve' card's button: the airport (or the temperature) below, on the right tab."""
        if what == "temperature":
            self.info_tabs.setCurrentIndex(self._temp_tab_index)
            return
        if not (0 <= row < len(self.rows)):
            return
        self.select_airport(row)
        if what == "replace":
            self.find_replacement()
            return
        tab = {"taf": self.taf_view, "notams": self.notam_tab, "checks": self.checks_view}.get(what)
        if tab is not None:
            self.info_tabs.setCurrentWidget(tab)
        # layout A: the airport and its tabs are always on screen (right side) - nothing to scroll to

    def _mark_notams_tab(self, caution: int) -> None:
        """Red caution triangle on the NOTAMs tab when the airport has CAUTION NOTAMs (operator 2026-12-26)."""
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
        i = self._tab_i("notams")
        if not caution:
            self.info_tabs.setTabIcon(i, QIcon())
            return
        pm = QPixmap(14, 14)
        pm.fill(Qt.GlobalColor.transparent)
        p_ = QPainter(pm)
        p_.setRenderHint(QPainter.RenderHint.Antialiasing)
        tri = QPainterPath()
        tri.moveTo(7, 1)
        tri.lineTo(13.2, 12.5)
        tri.lineTo(0.8, 12.5)
        tri.closeSubpath()
        p_.setPen(Qt.PenStyle.NoPen)
        p_.setBrush(QColor(status_color(Status.INVALID)))
        p_.drawPath(tri)
        p_.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p_.drawLine(QPointF(7, 5), QPointF(7, 8.4))
        p_.drawPoint(QPointF(7, 10.6))
        p_.end()
        self.info_tabs.setTabIcon(i, QIcon(pm))

    def _mark_checks_tab(self, st) -> None:
        """A coloured dot on the Checks tab when the airport has checks (an icon: the theme's tab colours stay)."""
        from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
        i = self._tab_i("checks")
        if st is None:
            self.info_tabs.setTabIcon(i, QIcon())
            self.info_tabs.setTabToolTip(i, "")
            return
        pm = QPixmap(12, 12)
        pm.fill(Qt.GlobalColor.transparent)
        p_ = QPainter(pm)
        p_.setRenderHint(QPainter.RenderHint.Antialiasing)
        p_.setPen(Qt.PenStyle.NoPen)
        p_.setBrush(QColor(status_color(st)))
        p_.drawEllipse(1, 1, 10, 10)
        p_.end()
        self.info_tabs.setTabIcon(i, QIcon(pm))
        self.info_tabs.setTabToolTip(i, "Failed checks - open to see why" if st == Status.INVALID
                                     else "Items to check - open to review them")

    # tabs found by their widget, never by position (the Flight package tab is first and may be hidden)
    @property
    def _temp_tab_index(self) -> int:
        return self.info_tabs.indexOf(self._temp_tab)

    @property
    def _pkg_tab_index(self) -> int:
        return self.info_tabs.indexOf(self._pkg_holder)

    def _tab_i(self, name: str) -> int:
        w = {"notams": self.notam_tab, "checks": self.checks_view, "approaches": self.approaches_view,
             "calculation": self.detail, "taf": self.taf_view}[name]
        return self.info_tabs.indexOf(w)

    def _refresh_package_tab(self) -> None:
        paths = tuple(self._package_paths)
        self.info_tabs.setTabVisible(self._pkg_tab_index, bool(paths))
        if paths != self._pkg_view_for:
            _clear_layout(self._pkg_holder.layout())
            self._pkg_view_for = ()
            if self.info_tabs.currentIndex() == self._pkg_tab_index and paths:
                self._tab_shown(self._pkg_tab_index)

    def _tab_shown(self, i: int) -> None:
        if i != getattr(self, "_pkg_tab_index", -1) or not self._package_paths:
            return
        paths = tuple(self._package_paths)
        if paths == self._pkg_view_for:
            return
        from ...parsers.flight_package import read_package
        from ..flight_summary import FlightSummaryView
        lay = self._pkg_holder.layout()
        _clear_layout(lay)
        missing = [x for x in paths if not Path(x).exists()]
        if missing:
            lab = QLabel("The flight package files are no longer there:\n" + "\n".join(missing))
            lab.setObjectName("Muted")
            lay.addWidget(lab)
            self._pkg_view_for = paths
            return
        if self._package is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._package = read_package(list(paths))
            except Exception as exc:  # noqa: BLE001 - a summary problem never breaks the flight
                lay.addWidget(QLabel(f"Flight package not read: {exc}"))
                return
            finally:
                QApplication.restoreOverrideCursor()
        lay.addWidget(FlightSummaryView(self._package, self._summary_roles()))
        self._pkg_view_for = paths

    def _update_more(self) -> None:
        self._more_actions["summary"].setEnabled(self.summary_btn.isEnabled())
        self._more_actions["timeline"].setEnabled(self.timeline_btn.isEnabled())
        self._more_actions["whatif"].setEnabled(self.last is not None)

    def _toggle_large(self, on: bool) -> None:
        self.route_box.setVisible(not on)
        self.body_sa.setVisible(not on)
        self.expand_btn.setText("Show airport table" if on else "Larger view")

    def resizeEvent(self, e) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(e)
        self._place_drawer()
        if self.cards:
            self._fit_table()

    def _replace_target(self) -> Optional[int]:
        """First EDTO airport, then destination alternate, that is not suitable / not confirmed (verdict button)."""
        for role in ("EDTO", "60 MIN", "ALTN"):
            for st in (Status.INVALID, Status.UNKNOWN):
                i = next((k for k, r in enumerate(self.rows) if r.role == role and r.status == st), None)
                if i is not None:
                    return i
        return None

    def _verdict_action(self) -> None:
        i = self._replace_target()
        if i is not None:
            self.select_airport(i)
            self.find_replacement()

    # ---- saved flights list (left)
    def refresh_flights(self) -> None:
        try:
            flows = self.services.repo.list_flows(200)
        except Exception:  # noqa: BLE001 - the list is a convenience; never block the page
            flows = []
        from ...data.package_inbox import is_archived
        now = datetime.now(timezone.utc)
        arch = {f["id"]: is_archived(f.get("sta"), now, f.get("archived")) for f in flows}
        archived = [f for f in flows if arch[f["id"]]]
        self._move_archived_packages(archived)
        active = [f for f in flows if not arch[f["id"]]]
        active.sort(key=lambda f: (f["std"] is None, f["std"] or now))   # next departure first
        self.active_btn.setText(f"Active ({len(active)})")
        self.archive_btn.setText(f"Archive ({len(archived)})")
        archived.sort(key=lambda f: f["std"] or f["updated_at"] or now, reverse=True)   # last flown first
        keep_scroll = self.flight_list.verticalScrollBar().value()
        self.flight_list.clear()
        for f in (archived if self.archive_btn.isChecked() else active):
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, f["id"])
            it.setData(Qt.ItemDataRole.UserRole + 1, f"{f['flight_number'] or ''} {f['route'] or ''}".upper())
            w = FlightItem(f)
            it.setSizeHint(w.sizeHint())
            self.flight_list.addItem(it)
            self.flight_list.setItemWidget(it, w)
            if f["id"] == self.flow_id:
                it.setSelected(True)
                self.flight_list.setCurrentItem(it)
        self.flight_list.verticalScrollBar().setValue(keep_scroll)  # the minute refresh does not jump the list
        self._filter_flights(self.flight_search.text())

    def _move_archived_packages(self, archived: list) -> None:
        """Archived flights: their package moves from the packages folder to the archive folder (operator
        2026-12-25), and the flight keeps pointing at its files. A file in use is tried again at the next look."""
        from ...data.package_inbox import archive_package
        dest, root = archive_folder(), packages_folder(auto_only=False)
        if dest is None or root is None or not root.is_dir():
            return
        moved, failed = [], []
        for f in archived:
            st = self.services.repo.get_flow(f["id"]) or {}
            if not st.get("package") or st.get("package_archived"):
                continue
            try:
                new = archive_package(st, root, dest)
            except OSError as exc:
                failed.append(f"{f.get('flight_number') or f['id']}: {exc}")
                continue
            if new is None:
                continue
            self.services.repo.update_flow_state(f["id"], {"package": new, "package_archived": str(dest)})
            moved.append(f.get("flight_number") or str(f["id"]))
            if f["id"] == self.flow_id:
                self._package_paths = list(new)
                self._refresh_package_tab()
        if moved:
            self.main.status(f"Archive folder: package of {', '.join(moved)} moved to {dest}.")
        if failed and failed != getattr(self, "_archive_failed", None):
            self.main.status("Archive folder: not moved yet (tried again in a minute) - " + "; ".join(failed))
        self._archive_failed = failed

    def _filter_flights(self, text: str) -> None:
        t = (text or "").strip().upper()
        for r in range(self.flight_list.count()):
            it = self.flight_list.item(r)
            it.setHidden(bool(t) and t not in (it.data(Qt.ItemDataRole.UserRole + 1) or ""))

    def _flight_menu(self, pos) -> None:
        it = self.flight_list.itemAt(pos)
        if it is None:
            return
        m = QMenu(self.flight_list)
        m.addAction("Open").triggered.connect(lambda: self._open_listed(it))
        m.addAction("Re-check...").triggered.connect(lambda: self.recheck_listed(it))
        m.addSeparator()
        if self.archive_btn.isChecked():
            m.addAction("Move back to active").triggered.connect(lambda: self.archive_listed(it, False))
        else:
            m.addAction("Move to archive").triggered.connect(lambda: self.archive_listed(it, True))
        m.addAction("Delete flight...").triggered.connect(lambda: self.delete_listed(it))
        m.exec(self.flight_list.viewport().mapToGlobal(pos))

    def may_archive(self, flow_id: int, warn: bool = True) -> bool:
        """A future flight is never archived (operator 2026-12-24): only once its STA has passed (or is unknown)."""
        from ...data.package_inbox import sta_passed
        f = next((x for x in self.services.repo.list_flows(500) if x["id"] == flow_id), None)
        if f is None or sta_passed(f.get("sta")) is not False:
            return True
        if warn:
            QMessageBox.information(self, "Move to archive",
                                    f"{f['flight_number'] or 'This flight'} has not landed yet (STA "
                                    f"{f['sta']:%d %b %H%MZ}). A flight goes to the archive only once its STA has "
                                    "passed - it moves there by itself.")
        return False

    def archive_listed(self, it, archived: bool = True) -> None:
        """Flights list: move a flight to the archive / back to the active flights by hand (operator 2026-12-24)."""
        fid = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
        if fid is None or (archived and not self.may_archive(int(fid))):
            return
        self.services.repo.set_flow_archived(int(fid), archived)
        self.refresh_flights()
        home = self.main.page("Dashboard") if hasattr(self.main, "page") else None
        if home is not None and hasattr(home, "refresh"):
            home.refresh()
        self.main.status("Flight moved to the archive." if archived else "Flight moved back to the active flights.")

    def recheck_listed(self, it):
        """Flights list: open the flight (recalculated with its saved data) and the Re-check window."""
        self._open_listed(it)
        return self.open_recheck() if self.last is not None else None

    def delete_listed(self, it, confirm: bool = True) -> bool:
        """Delete a saved flight (after a confirmation). The open flight stays on screen but becomes unsaved."""
        if it is None or it.data(Qt.ItemDataRole.UserRole) is None:
            return False
        fid = int(it.data(Qt.ItemDataRole.UserRole))
        label = (it.data(Qt.ItemDataRole.UserRole + 1) or "").strip() or f"#{fid}"
        if confirm and QMessageBox.question(self, "Delete flight", f"Delete saved flight {label}?\n\n"
                                            "This cannot be undone.") != QMessageBox.StandardButton.Yes:
            return False
        self.services.repo.delete_flow(fid)
        if self.flow_id == fid:
            self.flow_id = None
        self.refresh_flights()
        dash = self.main.page("Dashboard") if hasattr(self.main, "page") else None
        if dash is not None and hasattr(dash, "refresh"):
            dash.refresh()
        if hasattr(self.main, "status"):
            self.main.status(f"Saved flight {label} deleted.")
        return True

    def _open_listed(self, it) -> None:
        fid = it.data(Qt.ItemDataRole.UserRole)
        if fid is not None and fid != self.flow_id:
            self.load_flow(int(fid))

    def select_airport(self, i: int) -> None:
        from ...reports.html_report import notam_section, taf_section
        if not (0 <= i < len(self.rows)):
            return
        self.sel = i
        for k, card in enumerate(self.cards):
            card.set_selected(k == i)
        self._mark_airport_row()
        self.timeline.set_selected(i)
        self.flight_tl.select_row(i)
        row = self.rows[i]
        col = status_color(row.status)
        self.d_title.setText(f"{escape(row.icao)} &middot; {escape(ROLE_LONG.get(row.role, row.role))} &middot; "
                             f"<span style='color:{col}'>{escape(row.result.lower())}</span>")
        sub = [f"Window {row.window}"]
        if row.role != "DEP":
            sub.insert(0, f"Approach {row.approach}")
        else:  # operator 2026-12-04: why there is no 'Change approach' at the departure
            sub.append("only the take-off minimum is checked (no approach used in the calculation)")
        self.d_sub.setText("  \u00b7  ".join(sub))
        _clear_layout(self.gauge_box)
        for g in gauges_for(row):
            self.gauge_box.addWidget(g)
        self._fill_ladder(row)
        self._fill_checklist(row)
        self._render_action(row)
        arrival = row.role != "DEP"
        self.d_use.setVisible(arrival)
        self.d_chart.setVisible(True)  # departure too: the airport's approach charts (e.g. for a return)
        self.d_enter.setVisible(arrival)
        self.d_edit.setVisible(arrival)
        self.d_find.setVisible(row.role in ("EDTO", "60 MIN", "ALTN"))
        self.d_find.setText({"EDTO": "Find a new EDTO airport...", "60 MIN": "Find a new 60-min airport..."}.get(
            row.role, "Find a new alternate..."))
        self._fill_info_tabs(row)
        if row.assessment is not None and arrival:
            self._show_calc(row)
        else:
            self.detail.setHtml(resolve(f"<h3>Departure</h3><p>Take-off minimum: <b>{escape(row.final_minima)}</b>"
                                        f"<br>Forecast worst: <b>{escape(row.forecast or '-')}</b></p>"))

    def _fill_ladder(self, row) -> None:
        """Steps of the required minimum on one line: chart -> company -> NOTAM -> purpose (last = required)."""
        from ...reports.html_report import minima_rows
        _clear_layout(self.ladder_box)
        built = minima_rows(row.assessment) if row.assessment is not None and row.role != "DEP" else None
        rows = built[2] if built else []
        if not rows:
            return
        pm = built[1]
        for k, (step, c, v, why, flag) in enumerate(rows):
            title = re.sub(r"^\d+\.\s*", "", step).replace(" (Jeppesen)", "").replace(" (OM-A)", "")
            title = {"Company minimum": "Company", "NOTAM equipment out": "NOTAM",
                     "Inexperienced captain": "Captain (inexp.)"}.get(title, title)
            v = v.split("=")[-1].strip()  # '1/2 SM = 805 m' -> '805 m' (the conversion is in the Calculation tab)
            value = f"{'no ceiling' if c == 'not required' else c} \u00b7 {v}"
            note = re.sub(r"<[^>]+>", "", why).replace("&nbsp;", " ").replace("&#9650;", "raised:")
            self.ladder_box.addWidget(LadderStep(title, value, note, highlight=flag == "raised",
                                                 final=bool(pm) and k == len(rows) - 1))
        self.ladder_box.addStretch(1)

    def _fill_checklist(self, row) -> None:
        """Checklist of the selected airport: failed / to check first; passed ones folded into one line."""
        from ...engine.flow import flow_checklist
        _clear_layout(self.check_box)
        items = flow_checklist(row)
        self.check_items = items
        ok = [i for i in items if i["level"] == "ok"]
        bad = [i for i in items if i["level"] != "ok"]
        counts = {k: sum(1 for i in items if i["level"] == k) for k in ("fail", "unknown", "check", "ok")}
        words = [f"{counts['fail']} failed" if counts["fail"] else "",
                 f"{counts['unknown']} not determined" if counts["unknown"] else "",
                 f"{counts['check']} to check" if counts["check"] else "", f"{counts['ok']} passed" if ok else ""]
        self.check_count.setText(" \u00b7 ".join(w for w in words if w))
        show_ok = self.passed_btn.isChecked()
        for it in bad + (ok if show_ok else []):
            self.check_box.addWidget(CheckRow(it["level"], it["name"], it["text"]))
        self.passed_btn.setVisible(bool(ok))
        self.passed_btn.setText((f"Hide passed ({len(ok)})" if show_ok else
                                 f"\u2713 {len(ok)} passed - " + ", ".join(i["name"].lower() for i in ok) + "  \u25b8"))
        self.check_panel.setVisible(bool(items))

    def _show_calc(self, row) -> None:
        """Minima: plain summary (default) or the full step-by-step record, switched by a link."""
        from ...reports.html_report import _minima_section, minima_summary
        if self.full_calc:
            html = ("<p><a href='#summary'>&larr; Back to the summary</a></p>" + _minima_section(row.assessment))
        else:
            html = minima_summary(row.assessment) or _minima_section(row.assessment)
            html = (f"<p align='right'><a href='#explain' style='color:{pal('accent')}; text-decoration:none;'>"
                    "&#9432; Explanation</a></p>" + html)
            html += "<p><a href='#full'>Show full calculation (every step, for audit)</a></p>"
        self.detail.setHtml(html)

    # ---- NOTAMs tab filter (operator 2026-12-25): kinds to list, kept in the user settings
    NOTAM_FILTER_KEY = "notams/hidden_groups"

    def hidden_notam_groups(self) -> frozenset:
        from ...engine.notam_view import DEFAULT_HIDDEN
        from ..theme import app_settings
        if not app_settings().contains(self.NOTAM_FILTER_KEY):
            return DEFAULT_HIDDEN               # never changed: only the kinds relevant for dispatch
        v = app_settings().value(self.NOTAM_FILTER_KEY, "") or ""
        return frozenset(x for x in (v if isinstance(v, list) else str(v).split(",")) if x)

    def set_hidden_notam_groups(self, groups) -> None:
        from ..theme import app_settings
        groups = set(groups) - {"closure"}
        app_settings().setValue(self.NOTAM_FILTER_KEY, ",".join(sorted(groups)))
        for key, cb in getattr(self, "notam_filter_boxes", {}).items():
            if key != "closure" and cb.isChecked() == (key in groups):
                cb.blockSignals(True)
                cb.setChecked(key not in groups)
                cb.blockSignals(False)
        self._notam_filter_text()
        if 0 <= self.sel < len(self.rows):
            self._fill_info_tabs(self.rows[self.sel])

    def _notam_filter_text(self) -> None:
        n = len(self.hidden_notam_groups() - {"closure"})
        self.notam_filter_btn.setText(f"Filter: {n} kind(s) hidden" if n else "Filter: all kinds")

    def _build_notam_filter(self) -> None:
        """The filter drop-down: one tick box per kind (QWidgetAction, so the list stays open while ticking)."""
        from PySide6.QtWidgets import QWidgetAction
        from ...engine.notam_view import GROUPS
        hidden = self.hidden_notam_groups()
        m = self.notam_filter_menu
        a_all = m.addAction("Show all kinds")
        a_all.triggered.connect(lambda _c=False: self.set_hidden_notam_groups(set()))
        m.addSeparator()
        self.notam_filter_boxes = {}
        for key, title, _cats in GROUPS:
            cb = QCheckBox(title + ("  (CAUTION - always listed)" if key == "closure" else ""))
            cb.setChecked(key == "closure" or key not in hidden)
            cb.setEnabled(key != "closure")
            cb.setStyleSheet("QCheckBox { padding: 4px 12px; }")
            cb.toggled.connect(lambda on, k=key: self.set_hidden_notam_groups(
                (self.hidden_notam_groups() - {k}) if on else (self.hidden_notam_groups() | {k})))
            wa = QWidgetAction(m)
            wa.setDefaultWidget(cb)
            m.addAction(wa)
            self.notam_filter_boxes[key] = cb
        self._notam_filter_text()

    def _notam_link(self, url) -> None:
        """'Full NOTAM' link: the complete NOTAM as pasted (all fields), readable and copyable.
        'Decode' link: the NOTAM decoder window at that NOTAM."""
        if url.scheme() == "notams" and 0 <= self.sel < len(self.rows):  # 'Show all' / 'Show CAUTION only'
            self._notams_all = url.path() == "all"
            self._fill_info_tabs(self.rows[self.sel])
            return
        if url.scheme() not in ("notam", "decode", "toggle", "copy") or not (0 <= self.sel < len(self.rows)):
            return
        from urllib.parse import unquote
        nid = unquote(url.path())
        if url.scheme() == "toggle":     # compact list (option A, operator 2026-12-26): open / close under the line
            opened = getattr(self, "_notam_open", set())
            opened.symmetric_difference_update({nid})
            self._notam_open = opened
            bar = self.notam_view.verticalScrollBar()
            pos = bar.value()
            self._fill_info_tabs(self.rows[self.sel])
            bar.setValue(pos)
            return
        if url.scheme() == "copy":
            a = self.rows[self.sel].assessment
            raw = next((r.get("raw", "") for r in (a.notam_items if a else []) if r.get("id") == nid), "")
            if raw:
                QApplication.clipboard().setText(raw)
                self.main.status(f"NOTAM {nid} copied.")
            return
        if url.scheme() == "decode":
            self.open_decoder(nid, self.rows[self.sel])
            return
        a = self.rows[self.sel].assessment
        raw = next((r.get("raw", "") for r in (a.notam_items if a else []) if r.get("id") == nid), "")
        if not raw:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"NOTAM {nid} - {self.rows[self.sel].icao}")
        dlg.resize(760, 420)
        lay = QVBoxLayout(dlg)
        box = QPlainTextEdit(raw)
        box.setReadOnly(True)
        lay.addWidget(box)
        close = QPushButton("Close")
        close.clicked.connect(dlg.accept)
        lay.addLayout(self._hl(None, close))
        self._notam_dialog = dlg
        dlg.show()

    def _detail_link(self, url) -> None:
        if url.scheme() == "rule":  # [OM-A] link: show the source page(s) of the rule
            from urllib.parse import parse_qs
            from ..oma_page_dialog import open_rule_source
            find = (parse_qs(url.query()).get("find") or [""])[0]
            self._source_dialog = open_rule_source(self, self.services.repo, url.path(), find)
            return
        if url.fragment() == "explain":
            self._show_explanation()
            return
        self.full_calc = url.fragment() == "full"
        if 0 <= self.sel < len(self.rows) and self.rows[self.sel].role != "DEP":
            self._show_calc(self.rows[self.sel])

    def _show_explanation(self) -> None:
        """'Explanation' popup: how the minimum of the selected airport was obtained, in plain words."""
        from ...engine.explain import explain_minimum
        if not (0 <= self.sel < len(self.rows)) or self.rows[self.sel].assessment is None:
            return
        row = self.rows[self.sel]
        parts = [f"<h2>{escape(row.icao)} - {escape(ROLE_LONG.get(row.role, row.role))}</h2>"]
        for title, lines in explain_minimum(row.assessment):
            parts.append(f"<h3>{escape(title)}</h3><ul>" + "".join(f"<li>{escape(x)}</li>" for x in lines) + "</ul>")
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Explanation - {row.icao}")
        dlg.resize(760, 560)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser()
        view.setHtml(resolve("".join(parts)))
        lay.addWidget(view)
        close = QPushButton("Close")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self._explain_dialog = dlg  # for tests
        dlg.show()

    def _check_items(self, row) -> tuple[list[str], list[str]]:
        return [escape(x) for x in row.why], [escape(x) for x in row.conditions]

    def _render_action(self, row) -> None:
        """Coloured box: ONE line - what decided the result and how many items to check (full list: Checks tab)."""
        from ...engine.flow import flow_headline
        why, cond = self._check_items(row)
        if not why and not cond:
            self.d_action.hide()
            return
        key = {Status.INVALID: "invalid", Status.UNKNOWN: "unknown", Status.CONDITIONAL: "cond"}.get(row.status)
        edge = pal(key) if key else pal("border")
        self.d_action.setStyleSheet(f"background:{status_bg(row.status) if key else pal('panel2')};"
                                    f"border-left:3px solid {edge}; padding:6px 10px;")
        n = len(why) + len(cond)
        head = escape(flow_headline(row) or "")
        text = "open Checks \u25b8" if head.endswith("to check") else f"{n} item(s) - open Checks \u25b8"
        link = f"<a href='checks' style='color:{pal('accent')};'>{text}</a>"
        if row.status != Status.VALID and row.assessment is not None:
            link += f" &nbsp; <a href='whatif' style='color:{pal('accent')};'>What would make it valid? \u25b8</a>"
        self.d_action.setText(f"<b>{head}</b> &nbsp; {link}" if head else link)
        self.d_action.show()

    def _ack_sets(self) -> dict:
        return {k: set(v) for k, v in self.acks.items()}

    @staticmethod
    def _check_text(item: str) -> str:
        """A 'NOTAM <id> to review: ...' item links to that NOTAM in the NOTAMs tab (operator 2026-11-22)."""
        import re
        from urllib.parse import quote
        m = re.match(r"^NOTAM (\S+) to review", item)
        if not m:
            return escape(item)
        link = f"gonotam:{quote(m.group(1), safe='')}"
        return (f"<a href='{link}' style='color:{pal('text')}; text-decoration:none;'>{escape(item)}</a>"
                f" &nbsp;<a href='{link}' style='color:{pal('accent')}; text-decoration:none;'>show NOTAM &#9656;</a>")

    def show_notam(self, notam_id: str) -> None:
        """'show NOTAM' in Checks: a pop-up at ``notam_id`` (original + plain language); Checks stays open
        (operator 2026-12-13)."""
        row = getattr(self, "_checks_row", None)
        if row is None or row.assessment is None:
            return
        self.open_decoder(notam_id, row)

    def open_decoder(self, notam_id: str, row) -> None:
        """NOTAM decoder window with the airport's NOTAMs, opened at ``notam_id`` (operator 2026-12-13)."""
        from ..notam_decoder import NotamDecoderDialog
        a = row.assessment
        raws = [r.get("raw", "") for r in (a.notam_items if a else []) if r.get("raw")]
        if a is not None and a.flags.get("snowtam_raw"):
            raws.append(a.flags["snowtam_raw"])  # SNOWTAMs in the same window (operator 2026-12-14)
        if not raws:
            return
        repo = self.services.repo

        def name(icao: str):
            try:
                ap = repo.get_airport(icao, reference_runways=False)
            except Exception:  # noqa: BLE001 - a name is only a help
                return None
            return ap.name if ap else None
        dlg = NotamDecoderDialog("\n\n".join(raws), self, focus_id=notam_id, airport_name=name,
                                 title=f"NOTAMs - {row.icao} - plain language")
        self._decoder_dialog = dlg  # for tests; non-modal: the Checks / NOTAMs tab stays where it was
        dlg.show()

    def _check_link(self, url) -> None:
        """Checks tab: tick / untick 'Checked' on a 'to check' item, then re-decide the results."""
        row = getattr(self, "_checks_row", None)
        txt = url.toString()
        if row is None or ":" not in txt:
            return
        kind, _, k = txt.partition(":")
        if kind == "whatif":
            self.open_whatif()
            return
        if kind == "gonotam":
            from urllib.parse import unquote
            self.show_notam(unquote(k))
            return
        key = f"{row.icao}|{row.role}"
        if kind == "ack" and int(k) < len(row.conditions):
            self.acks.setdefault(key, {})[row.conditions[int(k)]] = datetime.now(UTC).strftime("%d %H%MZ")
        elif kind == "unack" and int(k) < len(row.acknowledged):
            self.acks.get(key, {}).pop(row.acknowledged[int(k)], None)
        else:
            return
        self.apply_acks(row.icao, row.role)

    def apply_acks(self, icao: str, role: str) -> None:
        """Re-decide every airport with the ticked items (no recalculation of the minima) and save the flight."""
        from ...engine.flow import flow_summary
        if self.last is None:
            return
        self.rows = flow_summary(self.last, self._ack_sets())
        self._show_rows()
        idx = next((k for k, r in enumerate(self.rows) if r.icao == icao and r.role == role), None)
        if idx is not None:
            self.select_airport(idx)
            self.info_tabs.setCurrentWidget(self.checks_view)
        self._save_flow()

    def _toggle_action(self, _link: str = "") -> None:
        """Link in the coloured box: show the Checks tab (or 'What would make it valid')."""
        if _link == "whatif":
            self.open_whatif()
            return
        self.info_tabs.setCurrentWidget(self.checks_view)

    # ------------------------------------------------------------------ what if / timeline / re-check (2026-12-14)
    def _runner(self, inputs: dict, now: Optional[datetime] = None):
        """The engine with this flight's aircraft and rules: flight -> FlightAssessment (same inputs, same time)."""
        from ...engine import assess_flight
        repo = self.services.repo
        aircraft = repo.get_aircraft(self.last.flight.aircraft_type)
        rules = repo.load_ruleset()
        when = now or self.last.generated_at
        return lambda f: assess_flight(f, repo.get_airport, aircraft, inputs, rules, now=when)

    def open_whatif(self):
        """'What would make it valid' for the selected airport (engine/whatif.py)."""
        from ...engine.whatif import what_if
        from ..whatif_dialog import WhatIfDialog
        if self.last is None or not (0 <= self.sel < len(self.rows)):
            return None
        row = self.rows[self.sel]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            w = what_if(self.last, row.icao, row.role, self._runner(getattr(self, "_last_inputs", {})),
                        self._ack_sets())
        finally:
            QApplication.restoreOverrideCursor()
        if w is None:
            return None
        name = row.assessment.airport_name if row.assessment else ""
        dlg = WhatIfDialog(w, self, name=name, window=f"window {row.window}", suggest=self.find_replacement)
        self._whatif_dialog = dlg
        dlg.show()
        return dlg

    def open_timeline(self):
        from ...engine.timeline import build
        from ..timeline_dialog import TimelineDialog
        if self.last is None:
            return None
        tl = build(self.last, self._ack_sets())
        if tl is None:
            QMessageBox.information(self, "Timeline", "No airport has a time window (ETD / ETA missing).")
            return None
        fl = self.last.flight
        dlg = TimelineDialog(tl, f"Timeline \u2013 {fl.flight_number}  {fl.departure} \u2192 {fl.destination}", self)
        self._timeline_dialog = dlg
        dlg.show()
        return dlg

    def _recheck_texts(self, text: str) -> tuple[str, str]:
        """The pasted text split into what goes to the TAF box and to the NOTAM box (this flight's airports)."""
        from ...parsers.briefing import split_briefing
        from ...parsers.snowtam import strip_snowtams
        fl = self.last.flight
        codes = list(dict.fromkeys([fl.departure, fl.destination] + fl.alternates + fl.edto_alternates
                                   + fl.enroute_alternates))
        rest, snow = strip_snowtams(text)
        b = split_briefing(rest, codes, datetime.now(UTC))
        tafs = [v["taf"] for c, v in b.per_airport.items() if v.get("taf")]
        notams = [v["notam"] for c, v in b.per_airport.items() if v.get("notam")] + snow
        return "\n\n".join(tafs), "\n\n".join(notams)

    def recheck_compare(self, text: str) -> str:
        from ...engine.flow import flow_summary
        from ...engine.recheck import compare
        from ..recheck_dialog import recheck_html
        now = datetime.now(UTC)
        before_in = self.build_inputs(self.last.flight)
        after_in = self.build_inputs(self.last.flight, *self._recheck_boxes(text))
        before = flow_summary(self._runner(before_in, now)(self.last.flight), self._ack_sets())
        after = flow_summary(self._runner(after_in, now)(self.last.flight), self._ack_sets())
        rc = compare(before, after, before_in, after_in, now)
        self._recheck = rc  # for tests
        vb, va = verdict(before), verdict(after)
        return recheck_html(rc, (vb[0], vb[1]), (va[0], va[1]))

    def _recheck_boxes(self, text: str) -> tuple[str, str]:
        """TAF box and NOTAM box with the new text added - the same for the comparison and for Apply. A NOTAM box
        that said NIL no longer does once NOTAMs are added (airports without new NOTAMs then show 'NOTAMs not
        provided' - the comparison shows it before anything is applied)."""
        from ...engine.recheck import merged_text
        add_wx, add_nt = self._recheck_texts(text)
        nt = self.notam_box.toPlainText()
        if add_nt and nt.strip().upper() in ("NIL", "NIL NOTAM", "NO NOTAM", "NONE"):
            nt = ""
        return merged_text(self.wx.toPlainText(), add_wx), merged_text(nt, add_nt)

    def recheck_apply(self, text: str) -> None:
        wx, nt = self._recheck_boxes(text)
        self.wx.setPlainText(wx)
        self.notam_box.setPlainText(nt)
        self.run()

    def open_recheck(self):
        from ..recheck_dialog import RecheckDialog
        if self.last is None:
            return None
        fl = self.last.flight
        title = (f"<span style='font-size:12pt; font-weight:600;'>Re-check before departure</span>&nbsp;&nbsp;"
                 f"<span style='color:{pal('muted')};'>{escape(fl.flight_number)} \u00b7 {escape(fl.departure)} "
                 f"\u2192 {escape(fl.destination)} \u00b7 calculated {self.last.generated_at:%d %b %H:%MZ}"
                 + (f" by {escape(fl.dispatcher_name)}" if fl.dispatcher_name else "") + "</span>")
        dlg = RecheckDialog(title, self.recheck_compare, self.recheck_apply, self)
        self._recheck_dialog = dlg
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ tankering temperature (operator 2026-12-20)
    def _build_temp_tab(self) -> QWidget:
        """Destination temperature at landing for the tankering check (OM-A 10.1.8.2, OPR-TMP-001)."""
        from ..temp_timeline import TempTimeline
        self._temp_manual: Optional[float] = None
        self._temp_fc: dict = {}  # ICAO -> ModelForecast downloaded for this flight
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 6, 6, 6)
        self.temp_verdict = QLabel("Calculate the flight to see the destination temperature at landing.")
        self.temp_verdict.setWordWrap(True)
        self.temp_verdict.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.temp_verdict)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Landing OAT (°C):"))
        self.temp_oat = QLineEdit()
        self.temp_oat.setMaximumWidth(70)
        self.temp_oat.setPlaceholderText("auto")
        self.temp_oat.setToolTip("Expected OAT at the destination at landing (e.g. from the OFP). Empty = use the "
                                 "downloaded forecast.")
        self.temp_oat.editingFinished.connect(self._temp_oat_changed)
        bar.addWidget(self.temp_oat)
        self.temp_dl = QPushButton("Download temperature forecast (MET Norway)")
        self.temp_dl.setObjectName("RowButton")
        self.temp_dl.setToolTip("Hourly air-temperature forecast for the destination position from MET Norway "
                                "(api.met.no). Only the latitude / longitude is sent (rule OPR-TMP-001).")
        self.temp_dl.clicked.connect(lambda: self.download_temperature(quiet=False))
        bar.addWidget(self.temp_dl)
        bar.addStretch(1)
        v.addLayout(bar)
        self.temp_chart = TempTimeline()
        v.addWidget(self.temp_chart, 2)
        self.temp_view = QTextBrowser()
        self.temp_view.setObjectName("DetailCalc")
        v.addWidget(self.temp_view, 1)
        return w

    def _temp_dest_row(self):
        return next((r for r in self.rows if r.role == "DEST" and r.assessment is not None), None)

    def _temp_oat_changed(self) -> None:
        t = self.temp_oat.text().strip().replace(",", ".")
        try:
            self._temp_manual = float(t) if t else None
        except ValueError:
            self._temp_manual = None
            self.temp_oat.clear()
            self.main.status("Landing OAT: enter a number in °C (e.g. 7 or -3).")
        self.fill_temperature()

    def download_temperature(self, quiet: bool = True, fetcher=None) -> None:
        """Download the destination forecast (OPR-TMP-001). quiet = after Calculate (no popup on failure)."""
        from ...engine.tankering import download_forecast
        row = self._temp_dest_row()
        if row is None:
            if not quiet:
                QMessageBox.information(self, "Temperature", "Calculate the flight first.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            fc, msg = download_forecast(self.services.repo.load_ruleset(), row.icao, self.services.repo, fetcher)
        finally:
            QApplication.restoreOverrideCursor()
        self.main.status(msg)
        if fc is not None:
            self._temp_fc[row.icao] = fc
        else:
            self._temp_err = msg
            if not quiet:
                QMessageBox.warning(self, "Temperature", msg)
        self.fill_temperature()

    def fill_temperature(self) -> None:
        from ...engine.tankering import assess_tankering
        row = self._temp_dest_row()
        if row is None or self.last is None:
            self.temp_verdict.setText("Calculate the flight to see the destination temperature at landing.")
            self.temp_chart.set_result(None)
            self.temp_view.setHtml("")
            self.tank_card.hide()
            self._tank_res = None
            self.info_tabs.setTabText(self._temp_tab_index, "Temperature")
            self._render_todo()
            return
        a, fl = row.assessment, self.last.flight
        repo = self.services.repo
        ac = repo.get_aircraft(fl.aircraft_type)
        fam = ac.oma_family if ac else ""
        rules = repo.load_ruleset()
        landing = fl.eta
        res = assess_tankering(rules, fam, landing, (a.window_start, a.window_end), a.taf_raw or "",
                               a.metar_raw or "", self._temp_fc.get(row.icao), self._temp_manual,
                               reference=self.last.generated_at)
        col = status_color(res.status)
        when = f" &middot; landing {landing:%d %H%MZ}" if landing else ""
        oat = f" &middot; OAT {res.oat_c:g} °C" if res.oat_c is not None else ""
        self.temp_verdict.setText(f"<b>{escape(row.icao)} fuel tankering</b>{when}{oat}<br>"
                                  f"<span style='color:{col}; font-weight:600'>{escape(res.verdict)}</span>")
        self.temp_chart.set_result(res)
        self.info_tabs.setTabText(self._temp_tab_index,
                                  f"Temperature ({res.oat_c:g}°)" if res.oat_c is not None else "Temperature")
        self._show_tank_summary(row, res)
        self._render_todo()
        muted = pal("muted")
        h = []
        if res.oat_c is not None:
            h.append(f"<p>Temperature at landing: <b>{res.oat_c:g} °C</b> - {escape(res.oat_source)}</p>")
        if res.reasons:
            h.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in res.reasons) + "</ul>")
        err = getattr(self, "_temp_err", "")
        if row.icao not in self._temp_fc and err:
            h.append(f"<p style='color:{muted}'>Forecast download: {escape(err)}</p>")
        if res.items:
            h.append("<p><b>Also confirm (OM-A 10.1.8.2):</b></p><ul>"
                     + "".join(f"<li>{escape(x)}</li>" for x in res.items) + "</ul>")
        src = ""
        if row.icao in self._temp_fc:
            from ...online.temp_fetch import ATTRIBUTION
            src = escape(ATTRIBUTION) + ". "
        h.append(f"<p style='color:{muted}'>{src}Advice only - it does not change the dispatch result. Rules: "
                 f"{escape(', '.join(res.rule_refs))}.</p>")
        self.temp_view.setHtml(resolve("".join(h)))

    def _show_tank_summary(self, row, res) -> None:
        """Header badge and destination card line (operator 2026-12-20, preview option 4)."""
        from ...engine.tankering import short_verdict
        self._tank_res = res
        word = short_verdict(res)
        oat = f" · {res.oat_c:g} °C" if res.oat_c is not None else ""
        at = f" at {res.landing_time:%H%MZ}" if res.landing_time and res.oat_c is not None else ""
        wet = "  ☂ visible moisture" if res.moisture else ""
        col, bg = status_color(res.status), status_bg(res.status)
        self.tank_card.value.setText(word[:1] + word[1:].lower() if word.isupper() else word)
        self.tank_card.sub.setText(f"{res.oat_c:g} °C{at}{wet}".strip() if res.oat_c is not None
                                   else ("no temperature" + wet))
        self.tank_card.setToolTip(res.verdict + "\nClick for the temperature timeline.")
        self.tank_card.set_colours(col, bg, col)
        self.tank_card.show()
        card = next((c for c in self.cards if c.row is row), None)
        if card is not None:
            card.set_note(f"<span style='color:{col}; font-weight:600'>⛽ OAT{oat.replace(' · ', ' ') or ' ?'}"
                          f" · {escape(word)}{' ☂' if res.moisture else ''}</span>", res.verdict)

    def _fill_info_tabs(self, row) -> None:
        from ...engine.notam_view import relevant_notams
        from ...reports.html_report import notam_section, taf_section
        a = row.assessment
        note = self.taf_note_html()
        note = f"<p style='margin:0 0 6px 0;'>{note}</p>" if note else ""
        self.taf_view.setHtml(note + resolve(taf_section(a)) if a is not None else "")
        key = (row.icao, row.role)
        if getattr(self, "_notam_open_key", None) != key:   # opened NOTAMs belong to the airport shown
            self._notam_open_key, self._notam_open = key, set()
        self.notam_view.setHtml(resolve(notam_section(a, decode=True, show_all=getattr(self, "_notams_all", True),
                                                      hidden_groups=self.hidden_notam_groups(),
                                                      expanded=frozenset(self._notam_open)))
                                if a is not None else "")
        v = relevant_notams(a) if a is not None else None
        if v is None:
            self.info_tabs.setTabText(self._tab_i("notams"), "NOTAMs")
            self._mark_notams_tab(0)
        else:  # operator 2026-12-24: the count is the CAUTION NOTAMs, then all
            cau, tot = len(v["caution"]), len(v["all"])
            self._mark_notams_tab(cau)
            self.info_tabs.setTabText(self._tab_i("notams"), f"NOTAMs ({cau} caution / {tot})" if cau else f"NOTAMs ({tot})")
            self.info_tabs.setTabToolTip(self._tab_i("notams"), f"{cau} CAUTION (closures, declared distances, curfew, ILS), "
                                            f"{len(v['review'])} with no automatic check, {tot} in all")
        why, cond = self._check_items(row)
        self.info_tabs.setTabText(self._tab_i("checks"), f"Checks ({len(why) + len(cond)})")
        # highlighted when there are checks (operator 2026-12-25): red dot = failed, amber = to check
        self._mark_checks_tab(Status.INVALID if why else Status.CONDITIONAL if cond else None)
        self._checks_row = row
        html = []
        if row.status != Status.VALID and row.assessment is not None:
            html.append(f"<p><a href='whatif:1' style='color:{pal('accent')}; text-decoration:none;'>"
                        "<b>&#9656; What would make it valid?</b></a> <span style='color:" + pal("muted") +
                        ";'>- later departure, another approach, another airport (same engine)</span></p>")
        if why:
            html.append(f"<h3 style='color:{pal('invalid') if row.status == Status.INVALID else pal('unknown')};'>"
                        "Why (cannot be ticked - fix the data)</h3><ul>" + "".join(f"<li>{x}</li>" for x in why)
                        + "</ul>")
        if row.conditions:
            items = "".join(
                f"<tr><td width='16%' valign='top'><a href='ack:{k}' style='color:{pal('accent')}; "
                f"text-decoration:none;'>&#9744; Checked</a></td><td>{self._check_text(x)}</td></tr>"
                for k, x in enumerate(row.conditions))
            html.append(f"<h3 style='color:{pal('cond')};'>To check</h3><p style='color:{pal('muted')}; "
                        "font-size:small;'>Tick 'Checked' when you have reviewed an item - it then no longer counts "
                        "for the airport's result.</p><table width='100%' cellspacing='0' cellpadding='3'>"
                        + items + "</table>")
        if row.acknowledged:
            times = self.acks.get(f"{row.icao}|{row.role}", {})
            items = "".join(
                f"<tr><td width='16%' valign='top'><a href='unack:{k}' style='color:{pal('valid')}; "
                f"text-decoration:none;'>&#9745; Checked</a></td><td style='color:{pal('muted')};'>{self._check_text(x)}"
                f"{(' - checked ' + escape(times[x])) if x in times else ''}</td></tr>"
                for k, x in enumerate(row.acknowledged))
            html.append(f"<h3 style='color:{pal('valid')};'>Checked by you ({len(row.acknowledged)})</h3>"
                        f"<p style='color:{pal('muted')}; font-size:small;'>Click to untick.</p>"
                        "<table width='100%' cellspacing='0' cellpadding='3'>" + items + "</table>")
        self.checks_view.setHtml("".join(html) or f"<p style='color:{pal('muted')};'>Nothing to check.</p>")
        self._fill_approaches(row)

    def _fill_approaches(self, row) -> None:
        """Approaches tab: every saved approach of the airport, its landing minimum and whether it is usable now."""
        from ...engine.flow import approach_overview
        if row.role == "DEP" or row.assessment is None:
            self.d_use_menu.clear()
            self.info_tabs.setTabText(self._tab_i("approaches"), "Approaches")
            self.approaches_view.setHtml(f"<p style='color:{pal('muted')};'>Departure: only the take-off minimum "
                                         "is checked.</p>")
            return
        ov = approach_overview(row.assessment)
        a = self.services.repo.get_airport(row.icao)
        charts = a.charts if a and not a.reference_stub else []
        seen = {o["approach"] for o in ov}
        from ...engine.charts import chart_labels as _cl
        lbls = _cl(charts, self._cat_for(row.icao, row.role, a))
        missing = [c for c in charts if lbls.get(c.id) not in seen]
        colors = {"USED": pal("valid"), "usable": pal("text"), "NOT USABLE": pal("invalid")}

        from ...engine.charts import chart_labels
        cat = self._cat_for(row.icao, row.role, a)
        by_label = {v: k for k, v in chart_labels(charts, cat).items()}

        def chart_id(label: str):
            return by_label.get(label)

        from ...engine.flow import recommended_text
        green, red, muted, accent = pal("valid"), pal("invalid"), pal("muted"), pal("accent")
        rows = []
        self._ov = ov
        for k, o in enumerate(ov):
            cid = chart_id(o["approach"])
            st = o["plain_status"]
            col = green if st in ("Recommended", "Your choice") else red if st == "Not usable" else pal("text")
            name = (f"<a href='use:{cid}' style='color:{pal('text')}; text-decoration:none;'><b>"
                    f"{escape(o['approach'])}</b></a>" if cid else f"<b>{escape(o['approach'])}</b>")
            mins = f"{o['landing_ft']} ft / {o['landing_m']} m" if o["landing_ft"] is not None else "-"
            note = escape(o["plain_reason"]) + (f" <span style='color:{muted};'>({escape(', '.join(o['tags']))})"
                                                "</span>" if o["tags"] else "")
            edit = (f"<a href='chart:{cid}' style='color:{accent};'>Chart</a> &nbsp; "
                    f"<a href='edit:{cid}' style='color:{accent};'>Edit</a>") if cid else ""
            status_link = (f"<a href='why:{k}' style='color:{col}; text-decoration:none;'><b>{escape(st)}</b></a>"
                           f" <span style='color:{muted}; font-size:small;'>&#9432;</span>")
            rows.append(f"<tr><td>{name}</td><td>{escape(mins)}</td><td style='color:{col};'>{status_link}"
                        + (f"<br><span style='color:{muted};'>{note}</span>" if note else "") + f"</td><td>{edit}</td></tr>")
        for c in missing:
            rows.append(f"<tr><td><b>{escape(c.label)}</b></td><td>-</td><td style='color:{red};'><b>Not usable</b>"
                        f"<br><span style='color:{muted};'>minima missing for this aircraft category</span></td>"
                        f"<td><a href='chart:{c.id}' style='color:{accent};'>Chart</a> &nbsp; "
                        f"<a href='edit:{c.id}' style='color:{accent};'>Edit</a></td></tr>")
        self._fill_use_menu(row, ov, chart_id, missing)
        n_ok = sum(1 for o in ov if o["status"] in ("USED", "usable"))
        self.info_tabs.setTabText(self._tab_i("approaches"), f"Approaches ({n_ok}/{len(ov) + len(missing)})")
        self.info_tabs.setTabToolTip(self._tab_i("approaches"), f"{n_ok} usable of {len(ov) + len(missing)} saved approaches")
        if not rows:
            self.approaches_view.setHtml(f"<p style='color:{muted};'>No approach saved for {escape(row.icao)} "
                                         "- use Enter approach.</p>")
            return
        forced = row.assessment.flags.get("forced_approach")
        rec = recommended_text(row.assessment, ov)
        if forced:
            top = (f"<p style='color:{green};'><b>Your choice: {escape(rec)}</b><br>"
                   f"<a href='auto' style='color:{accent};'>Back to the recommended approach</a></p>")
        elif rec:
            top = f"<p style='color:{green};'><b>Recommended: {escape(rec)}</b></p>"
        else:
            top = f"<p style='color:{red};'><b>No usable approach for this flight - see the reasons below.</b></p>"
        self.approaches_view.setHtml(
            top + f"<p style='color:{muted}; font-size:small;'>Click an approach to use it instead &middot; click its "
            "status to see the calculation behind it.</p>"
            "<table width='100%' cellspacing='0' cellpadding='4' border='0'><tr><th align='left'>Approach</th>"
            "<th align='left'>Minimum</th><th align='left'>Status</th><th></th></tr>" + "".join(rows) + "</table>")

    def _fill_use_menu(self, row, ov, chart_id, missing) -> None:
        """'Change approach' menu: automatic (recommended) + every saved approach; not usable ones greyed out."""
        m = self.d_use_menu
        m.clear()
        forced = row.assessment.flags.get("forced_approach")
        auto = m.addAction("Recommended (automatic: lowest usable minimum)")
        auto.setCheckable(True)
        auto.setChecked(not forced)
        auto.triggered.connect(lambda _=False, r=row: self.use_approach(r, None))
        m.addSeparator()
        for o in ov:
            cid = chart_id(o["approach"])
            mins = f"{o['landing_ft']} ft / {o['landing_m']} m" if o["landing_ft"] is not None else "-"
            usable = o["status"] in ("USED", "usable")
            text = f"{o['approach']}  -  {mins}" + ("" if usable else f"  (not usable: {o['plain_reason']})")
            act = m.addAction(text)
            act.setCheckable(True)
            act.setChecked(bool(forced) and forced == o["approach"])
            act.setEnabled(usable and cid is not None)
            if usable and cid is not None:
                act.triggered.connect(lambda _=False, r=row, c=cid: self.use_approach(r, c))
        for c in missing:
            m.addAction(f"{c.label}  (not usable: minima missing for this aircraft category)").setEnabled(False)

    def _approach_link(self, url) -> None:
        """'Edit' link in the Approaches tab: edit that approach, then recalculate."""
        txt = url.toString()
        if not (0 <= self.sel < len(self.rows)):
            return
        if txt.startswith("why:"):
            self._show_why(int(txt.split(":", 1)[1]))
            return
        if txt.startswith(("use:", "auto")):
            self.use_approach(self.rows[self.sel], txt.split(":", 1)[1] if ":" in txt else None)
            return
        if txt.startswith("chart:"):
            from ..chart_viewer import show_chart
            icao = self.rows[self.sel].icao
            a = self.services.repo.get_airport(icao)
            ch = next((c for c in (a.charts if a else []) if str(c.id) == txt.split(":", 1)[1]), None)
            show_chart(self, icao, ch)
            return
        if not txt.startswith("edit:"):
            return
        icao = self.rows[self.sel].icao
        a = self.services.repo.get_airport(icao)
        ch = next((c for c in (a.charts if a else []) if str(c.id) == txt.split(":", 1)[1]), None)
        if ch is not None:
            self._edit_chart(icao, ch, recalc=True)

    def _show_why(self, k: int) -> None:
        """Calculation behind one approach's status: chart -> company minimum -> NOTAM penalties -> landing."""
        ov = getattr(self, "_ov", [])
        if not (0 <= k < len(ov)) or not (0 <= self.sel < len(self.rows)):
            return
        o = ov[k]
        a = self.rows[self.sel].assessment
        calc = next((c for c in (a.flags.get("minima_calc") or []) if c["approach"] == o["approach"]), None)
        names = {"PUBLISHED": "Chart", "OM-A FLOOR": "Company minimum", "EQUIPMENT": "NOTAM penalty",
                 "LANDING": "Landing minimum", "REVIEW": "To check", "NOTE": "Note"}
        rows = []
        for st in (calc or {}).get("steps", []):
            rows.append(f"<tr><td width='22%' style='color:{pal('muted')};'>{escape(names.get(st['layer'], st['layer']))}"
                        f"</td><td>{escape(st['text'])}</td><td width='20%' style='color:{pal('muted')};'>"
                        f"{escape(st.get('ref', ''))}</td></tr>")
        col = pal("valid") if o["status"] == "USED" else pal("invalid") if o["status"] == "NOT USABLE" else pal("text")
        land = f"{o['landing_ft']} ft / {o['landing_m']} m" if o["landing_ft"] is not None else "-"
        html = (f"<h3>{escape(o['approach'])}</h3><p><b style='color:{col};'>{escape(o['plain_status'])}</b> &nbsp; "
                f"landing minimum <b>{escape(land)}</b></p><p><b>Why:</b> {escape(o['reason'])}</p>"
                + ("<h4>How the minimum was built</h4><table width='100%' cellspacing='0' cellpadding='3'>"
                   + "".join(rows) + "</table>" if rows else ""))
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{self.rows[self.sel].icao} - {o['approach']}")
        dlg.resize(720, 420)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser()
        view.setHtml(resolve(html))
        lay.addWidget(view)
        close = QPushButton("Close")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self._why_dialog = dlg  # for tests
        dlg.exec()

    def use_approach(self, row, chart_id) -> None:
        """Use this saved approach for the airport (chart_id None = automatic: best approach), then recalculate."""
        for r in range(self.ap_table.rowCount()):
            if self.ap_table.item(r, 0).text() == row.icao and self.ap_table.item(r, 1).text() == row.role:
                combo = self.ap_table.cellWidget(r, 2)
                i = combo.findData(f"chart:{chart_id}" if chart_id else "all")
                if i >= 0:
                    combo.setCurrentIndex(i)
                break
        icao, role = row.icao, row.role
        self.run()
        idx = next((k for k, r in enumerate(self.rows) if r.icao == icao and r.role == role), None)
        if idx is not None:
            self.select_airport(idx)
            self.info_tabs.setCurrentWidget(self.approaches_view)

    def _edit_chart(self, icao: str, ch, recalc: bool = False) -> None:
        a = self.services.repo.get_airport(icao)
        vu, ru = a.unit_defaults if a else ("M", "M")
        dlg = ApproachEntryDialog(icao, vu, self, rvr_unit=ru, chart=ch)
        if not dlg.exec() or dlg.chart is None:
            return
        try:
            cid = self.services.repo.save_chart(dlg.chart)
        except ValueError as exc:
            QMessageBox.warning(self, "Approach", f"Not saved: {exc}")
            return
        self._refresh_airports(select=(icao, cid) if not recalc else None)
        self.main.status(f"{icao}: {dlg.chart.label} updated in the Approach Minima Database.")
        if recalc:
            self.run()
            idx = next((k for k, r in enumerate(self.rows) if r.icao == icao), None)
            if idx is not None:
                self.select_airport(idx)
                self.info_tabs.setCurrentWidget(self.approaches_view)

    def _chart_for_selected(self):
        """Chart of the approach used at the airport selected in the result (operator 2026-12-04)."""
        if not (0 <= self.sel < len(self.rows)):
            return None
        row = self.rows[self.sel]
        return self.show_chart(row.icao, row.role)

    def _approach_for_selected(self, action: str) -> None:
        """Enter / edit the approach of the airport selected on the board (then recalculate)."""
        if not (0 <= self.sel < len(self.rows)):
            return
        icao = self.rows[self.sel].icao
        for r in range(self.ap_table.rowCount()):
            if self.ap_table.item(r, 0).text() == icao:
                self.ap_table.selectRow(r)  # several approaches and none chosen: asked in a list (choose_chart)
                break
        before = repr([(c.id, c.runway, c.minima) for c in (self.services.repo.get_airport(icao) or AirportInfo(icao, icao)).charts])
        (self._enter_approach if action == "enter" else self._edit_approach)(icao)  # the airport shown, always
        after = repr([(c.id, c.runway, c.minima) for c in (self.services.repo.get_airport(icao) or AirportInfo(icao, icao)).charts])
        if after != before:
            sel_icao = icao
            self.run()
            idx = next((k for k, r in enumerate(self.rows) if r.icao == sel_icao), None)
            if idx is not None:
                self.select_airport(idx)

    def _style_captain(self, *_a) -> None:
        """Captain not chosen: highlighted so it cannot be missed (operator 2026-11-21); normal once chosen."""
        i = self.captain.currentIndex()
        self.cap_group.setExclusive(False)
        for k, b_ in enumerate((self.cap_exp, self.cap_inexp)):
            b_.blockSignals(True)
            b_.setChecked(i == k + 1)
            b_.blockSignals(False)
        self.cap_group.setExclusive(True)
        missing = not self.captain.currentData()
        red = pal("invalid")
        for b_ in (self.cap_exp, self.cap_inexp):
            b_.setStyleSheet(f"QRadioButton#ChoiceCard {{ border: 1.5px solid {red}; }}" if missing else "")
        self.captain_lbl.setText("Captain – required" if missing else "Captain")
        self.captain_lbl.setStyleSheet(f"color: {red}; font-weight: bold;" if missing else "")

    def _style_dispatcher(self, *_a) -> None:
        """Dispatcher name missing: red like the captain choice (operator 2026-12-13)."""
        missing = not self.dispatcher.text().strip()
        red = pal("invalid")
        self.dispatcher.setStyleSheet(f"QLineEdit {{ border: 1.5px solid {red}; }}" if missing else "")
        self.dispatcher_lbl.setText("Dispatcher – required" if missing else "Dispatcher")
        self.dispatcher_lbl.setStyleSheet(f"color: {red}; font-weight: bold;" if missing else "")

    def _show_flight_time(self, *_a) -> None:
        mins = int((_from_qdt(self.sta.dateTime()) - _from_qdt(self.std.dateTime())).total_seconds() // 60)
        self.flight_time.setText(f"{mins // 60} h {mins % 60:02d} min" if mins > 0 else "STA before STD")

    def _button_icons(self) -> None:
        """Drawn icons (a symbol missing from the UI font makes Qt open every font on the PC to find it)."""
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QIcon
        from ..main_window import svg_icon
        self.package_btn.setIcon(QIcon(svg_icon(IMPORT_ICON, pal("import"), 16)))
        self.package_btn.setIconSize(QSize(16, 16))
        self.refresh_list_btn.setIcon(QIcon(svg_icon(REFRESH_ICON, pal("text"), 16)))
        self.refresh_list_btn.setIconSize(QSize(16, 16))
        if not hasattr(self, "calc_btn"):      # the header toolbar is built later (__init__)
            return
        from ..nat_dialog import STATUS_COLOUR
        nat_col = STATUS_COLOUR.get(self.nat_btn.property("nat_status") or "") or pal("muted")
        for b_, ic, col in ((self.edit_btn, EDIT_ICON, pal("muted")), (self.recheck_btn, RECHECK_ICON, pal("muted")),
                            (self.nat_btn, NAT_ICON, nat_col), (self.more_btn, CHEVRON_ICON, pal("muted")),
                            (self.calc_btn, PLAY_ICON.format(c=pal("primary_text")), pal("primary_text"))):
            sz = 12 if b_ is self.calc_btn else 16
            b_.setIcon(QIcon(svg_icon(ic, col, sz)))
            b_.setIconSize(QSize(sz, sz))

    def on_theme(self) -> None:
        """Day / Night switched: redraw the board."""
        self._button_icons()
        self._style_captain()
        self._style_dispatcher()
        for card in self.cards:
            card.restyle()
        if self.rows:
            head, st, _ = verdict(self.rows)
            self.select_airport(self.sel)
        self.verdict_bar.restyle()
        self._show_taf_note()
        for w_ in (self.route_strip, self.ac_card, self.tank_card):
            w_.restyle()
        if getattr(self, "_tank_res", None) is not None and self._temp_dest_row() is not None:
            self._show_tank_summary(self._temp_dest_row(), self._tank_res)  # status colours of the new theme
        self._render_todo()
        self.flight_tl.update()
        self.refresh_flights()
        self.strip.update()
