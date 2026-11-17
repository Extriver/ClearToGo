"""Dispatch Flow - step-by-step minima flow (operator request 2026-11-17).

1 Flight -> 2 destination alternates -> 3 EDTO? (airports + WX windows) -> 4 paste weather / NOTAMs ->
5 approach per airport (saved, or entered as printed on the chart and saved) -> one result line per airport:
chart minima -> conversion -> OM-A floors / NOTAM penalties -> planning minima for the purpose -> forecast ->
SUITABLE / NOT SUITABLE / INSUFFICIENT DATA. Only the minima flow, RFF and NOTAM closures decide the result.
All calculations are done by the engine (engine/flow.py); this page only collects input and displays results.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, Qt, QTime
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import AirportRole, Status
from ...core.models import AirportDataInput, AirportInfo, ApproachChart, ChartMinima, Flight
from ..widgets import FormScrollArea, page_header

UTC = timezone.utc
STATUS_COLOR = {Status.VALID: "#2ecc71", Status.CONDITIONAL: "#f5a623", Status.INVALID: "#ff4d4f",
                Status.UNKNOWN: "#b48cff"}
APPROACH_TYPES = ["ILS", "LOC", "RNP", "RNAV", "LPV", "VOR", "VOR/DME", "NDB", "GLS", "CIRCLING"]


def _hhmm_after(text: str, ref: datetime) -> Optional[datetime]:
    t = text.strip().replace(":", "")
    if len(t) != 4 or not t.isdigit() or int(t[:2]) > 23 or int(t[2:]) > 59:
        return None
    d = ref.replace(hour=int(t[:2]), minute=int(t[2:]), second=0, microsecond=0)
    return d if d >= ref else d + timedelta(days=1)


def _dt_edit(h: int) -> QDateTimeEdit:
    w = QDateTimeEdit(QDateTime(QDate.currentDate(), QTime(h, 0)))
    w.setDisplayFormat("dd MMM HH:mm 'Z'")
    w.setCalendarPopup(True)
    return w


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
        self.type.currentTextChanged.connect(
            lambda t: self.oma.setCurrentText("CAT I" if t in ("ILS", "GLS") else "CIRCLING" if t == "CIRCLING"
                                              else "NPA"))
        self.height = QLineEdit()
        self.height.setPlaceholderText("DH / MDH ft, e.g. 200 - or as printed: DA(H) 213'(200')")
        self.vis = QLineEdit()
        rvr_hint = "RVR 18 = 1800 FT" if self.rvr_unit == "FT" else "RVR 550 = 550 M"
        self.vis.setPlaceholderText(f"as printed: RVR 18 or 1/2, 1/2SM, RVR 550M, 800M (plain number = "
                                    f"{self.vis_unit}; {rvr_hint})")
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.height.textChanged.connect(self._preview)
        self.vis.textChanged.connect(self._preview)
        self.lights = QComboBox()
        for code, text in (("", "not known (Basic assumed)"), ("FULL", "Full - ALS 720 m+"),
                           ("INTERMEDIATE", "Intermediate - ALS 420-719 m"), ("BASIC", "Basic - ALS < 420 m"),
                           ("NIL", "Nil approach lights")):
            self.lights.addItem(text, code)
        self.hi = QCheckBox("HI approach + runway lighting (VIS->RVR factor 1.5 by day)")
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("chart ref, e.g. 11-1 (optional)")
        self.date = QLineEdit()
        self.date.setPlaceholderText("chart date (optional)")
        for label, w in (("Runway", self.rwy), ("Approach", self.type), ("OM-A row", self.oma),
                         ("DH / MDH ft", self.height), ("Visibility / RVR", self.vis), ("", self.preview),
                         ("Approach lights", self.lights),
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

    def _fill(self, ch: ApproachChart) -> None:
        """Show a saved approach (category C line) as it would be typed."""
        self.rwy.setText(ch.runway)
        self.type.setCurrentText(ch.approach_type)
        self.oma.setCurrentText(ch.oma_category)  # after the type (the type suggests a row)
        m = ch.minima_for("C")
        if m is not None:
            h = m.dh_ft if m.dh_ft is not None else m.mdh_ft
            a = m.da_ft if m.dh_ft is not None else m.mda_ft
            if h is not None:
                self.height.setText(f"{a} ({h})" if a is not None else str(h))
            parts = []
            if m.rvr_value:
                parts.append(f"RVR {m.rvr_value}{m.rvr_unit}")
            if m.vis_value:
                parts.append(f"{m.vis_value}{m.vis_unit}" if "/" not in m.vis_value or m.vis_unit != "SM"
                             else f"{m.vis_value}SM")
            self.vis.setText(" or ".join(parts))
        i = self.lights.findData(ch.approach_lighting or "")
        self.lights.setCurrentIndex(max(i, 0))
        self.hi.setChecked(ch.lighting_class == "HI")
        self.ref.setText(ch.chart_ref)
        self.date.setText(ch.chart_date)

    def _minimum(self) -> Optional[dict[str, tuple[str, str]]]:
        from ...core.units import split_minimum
        return split_minimum(self.vis.text(), self.vis_unit, self.rvr_unit)

    def _preview(self) -> None:
        """Show how the entry is read (units converted), so a wrong unit is seen before saving."""
        from ...core.units import make_visibility, parse_height
        out = []
        if self.height.text().strip():
            h = parse_height(self.height.text())
            out.append("height ?" if h is None else f"height {h[0]} ft"
                       + (f" (altitude {h[1]} ft kept for the record)" if h[1] is not None else ""))
        if self.vis.text().strip():
            mins = self._minimum()
            if mins is None:
                out.append("visibility / RVR not understood")
            else:
                for kind, (val, unit) in mins.items():
                    v = make_visibility(kind, val, unit)
                    out.append(v.label if v else "?")
        self.preview.setText(("Read as: " + "; ".join(out)) if out else "")

    def build(self) -> ApproachChart:
        from ...core.units import parse_height
        h = parse_height(self.height.text())
        if h is None:
            raise ValueError("Enter the DH / MDH in feet, e.g. 200 (or as printed: 213'(200')).")
        mins = self._minimum()
        if not mins:
            raise ValueError("Visibility / RVR not understood - e.g. RVR 18 or 1/2, 1/2SM, RVR 550M or 800M. "
                             "A plain number above 10 is not read as statute miles: type its unit.")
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


class DispatchFlowPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.rows = []
        self.last = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Dispatch Flow", "Enter the flight, alternates and EDTO airports, paste the weather "
                                  "and NOTAMs, choose the approach - the app converts the chart minima, adds the OM-A "
                                  "penalties and checks the forecast for each airport."))
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)

        form = QWidget()
        fl = QVBoxLayout(form)
        # 1 flight
        g1 = QGroupBox("1  Flight")
        f1 = QFormLayout(g1)
        self.dep = QLineEdit()
        self.dest = QLineEdit()
        for w in (self.dep, self.dest):
            w.setMaxLength(4)
            w.setPlaceholderText("ICAO")
            w.editingFinished.connect(self._refresh_airports)
        self.aircraft = QComboBox()
        self.reg = QLineEdit()
        self.reg.setPlaceholderText("4X-...")
        self.reg.editingFinished.connect(self._reg_entered)
        self.std = _dt_edit(10)
        self.sta = _dt_edit(14)
        self.std.setToolTip("Departure time used (ETD if known, otherwise STD), UTC.")
        self.sta.setToolTip("Arrival time used (ETA if known, otherwise STA), UTC. Destination alternates: +/- 1 h.")
        self.inexp = QCheckBox("Inexperienced captain (OM-A 6.1.4)")
        f1.addRow("Departure", self.dep)
        f1.addRow("Destination", self.dest)
        f1.addRow("Aircraft / reg", self._hb(self.aircraft, self.reg))
        f1.addRow("STD / ETD", self.std)
        f1.addRow("STA / ETA", self.sta)
        f1.addRow("", self.inexp)
        fl.addWidget(g1)
        # 2 destination alternates
        g2 = QGroupBox("2  Destination alternates (window = arrival +/- 1 h)")
        v2 = QVBoxLayout(g2)
        self.alt_in = QLineEdit()
        self.alt_in.setMaxLength(4)
        self.alt_in.setPlaceholderText("ICAO")
        self.alt_in.returnPressed.connect(self._add_alt)
        add_a, rem_a = QPushButton("Add"), QPushButton("Remove")
        add_a.clicked.connect(self._add_alt)
        rem_a.clicked.connect(self._rem_alt)
        v2.addLayout(self._hl(self.alt_in, add_a, rem_a))
        self.alt_list = QListWidget()
        self.alt_list.setMaximumHeight(70)
        v2.addWidget(self.alt_list)
        fl.addWidget(g2)
        # 3 en-route airports (operator 2026-11-17: EDTO = 120 min only for now, no 180; 60 min circles are NOT EDTO)
        g3 = QGroupBox("3  En-route airports (EDTO = 120 min; 60 min = not EDTO)")
        e3 = QVBoxLayout(g3)
        self.edto_in = QLineEdit()
        self.edto_in.setMaxLength(4)
        self.edto_in.setPlaceholderText("ICAO")
        self.edto_kind = QComboBox()
        self.edto_kind.addItem("EDTO (120 min)", "EDTO")
        self.edto_kind.addItem("60 min (not EDTO)", "60 MIN")
        self.edto_from, self.edto_to = QLineEdit(), QLineEdit()
        for w in (self.edto_from, self.edto_to):
            w.setPlaceholderText("HHMM")
            w.setMaxLength(4)
            w.setMaximumWidth(60)
        add_e, rem_e = QPushButton("Add"), QPushButton("Remove")
        add_e.clicked.connect(self._add_edto)
        rem_e.clicked.connect(self._rem_edto)
        e3.addLayout(self._hl(self.edto_in, self.edto_kind, QLabel("WX"), self.edto_from, QLabel("-"), self.edto_to,
                              add_e, rem_e))
        self.edto_table = QTableWidget(0, 4)
        self.edto_table.setHorizontalHeaderLabels(["Airport", "Type", "From (Z)", "To (Z)"])
        self.edto_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.edto_table.verticalHeader().setVisible(False)
        self.edto_table.setMaximumHeight(110)
        self.edto_table.itemChanged.connect(lambda _i: self._refresh_airports())
        e3.addWidget(self.edto_table)
        fl.addWidget(g3)
        # 4 weather
        g4 = QGroupBox("4  TAF and NOTAMs (paste everything, all airports)")
        v4 = QVBoxLayout(g4)
        self.wx = QPlainTextEdit()
        self.wx.setPlaceholderText("TAF / NOTAM - any order, several airports. Company format (header, SA, FT) is "
                                   "understood. Only the TAF is used; METARs (SA) in the paste are ignored.")
        self.wx.setMinimumHeight(110)
        v4.addWidget(self.wx)
        fl.addWidget(g4)
        # 5 approaches
        g5 = QGroupBox("5  Approach per airport")
        v5 = QVBoxLayout(g5)
        self.ap_table = QTableWidget(0, 3)
        self.ap_table.setHorizontalHeaderLabels(["Airport", "Role", "Approach (chart minima)"])
        hh = self.ap_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.ap_table.verticalHeader().setVisible(False)
        self.ap_table.setMinimumHeight(110)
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
        fl.addWidget(g5)
        run = QPushButton("Calculate")
        run.setObjectName("Primary")
        run.clicked.connect(self.run)
        fl.addWidget(run)
        fl.addStretch(1)
        sa = FormScrollArea()
        sa.setWidget(form)
        split.addWidget(sa)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.summary = QLabel("Enter the flight and press Calculate.")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        rl.addWidget(self.summary)
        self.res = QTableWidget(0, 7)
        self.res.setHorizontalHeaderLabels(["Airport", "Role", "Weather", "Other", "Final minima", "Forecast (worst)",
                                            "Window"])
        self.res.horizontalHeaderItem(2).setToolTip("TAF against the final minima in the airport's window "
                                                    "(departure: TAF against the take-off minimum).")
        self.res.horizontalHeaderItem(3).setToolTip("Approach usable / minima available, NOTAM closures and "
                                                    "equipment penalties, review flags, RFF.")
        self.res.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.res.horizontalHeader().setStretchLastSection(True)
        self.res.verticalHeader().setVisible(False)
        self.res.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.res.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.res.itemSelectionChanged.connect(self._show_detail)
        rl.addWidget(self.res, 1)
        self.detail = QTextBrowser()
        self.detail.setPlaceholderText("Select an airport to see the calculation.")
        rl.addWidget(self.detail, 2)
        split.addWidget(right)
        split.setSizes([460, 700])
        self.refresh()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _hl(*ws) -> QHBoxLayout:
        h = QHBoxLayout()
        for w in ws:
            h.addWidget(w)
        return h

    def _hb(self, *ws) -> QWidget:
        w = QWidget()
        h = self._hl(*ws)
        h.setContentsMargins(0, 0, 0, 0)
        w.setLayout(h)
        return w

    def refresh(self) -> None:
        cur = self.aircraft.currentText()
        self.aircraft.clear()
        for a in self.services.repo.list_aircraft():
            self.aircraft.addItem(f"{a.code} - {a.name}", a.code)
        i = self.aircraft.findText(cur)
        if i >= 0:
            self.aircraft.setCurrentIndex(i)
        else:
            i = self.aircraft.findText("A3", Qt.MatchFlag.MatchContains)
            self.aircraft.setCurrentIndex(max(0, i))

    def _reg_entered(self) -> None:
        """Registration -> aircraft type from the Ops Specs fleet list (OM-A 2.3.3)."""
        reg = self.reg.text().strip().upper()
        fleet = self.services.repo.load_ruleset().get("OMA-2.3.3-01")
        params = fleet.parameters if fleet else {}
        fam = next((f for f, regs in params.items() if isinstance(regs, list) and reg in regs), None)
        if not fam:
            return
        for i in range(self.aircraft.count()):
            ac = self.services.repo.get_aircraft(self.aircraft.itemData(i))
            if ac and ac.oma_family == fam:
                self.aircraft.setCurrentIndex(i)
                return

    def _alternates(self) -> list[str]:
        return [self.alt_list.item(i).text() for i in range(self.alt_list.count())]

    def _edto_rows(self) -> list[tuple[str, str, str, str]]:
        """Step 3 rows: (icao, type 'EDTO' or '60 MIN', WX from, WX to)."""
        out = []
        for r in range(self.edto_table.rowCount()):
            cells = [self.edto_table.item(r, c).text().strip().upper() if self.edto_table.item(r, c) else ""
                     for c in range(4)]
            out.append((cells[0], "60 MIN" if cells[1].startswith("60") else "EDTO", cells[2], cells[3]))
        return out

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

    def _add_edto(self) -> None:
        c = self.edto_in.text().strip().upper()
        if len(c) != 4 or c in [x[0] for x in self._edto_rows()]:
            return
        r = self.edto_table.rowCount()
        self.edto_table.blockSignals(True)
        self.edto_table.insertRow(r)
        kind = self.edto_kind.currentData() or "EDTO"
        for col, val in enumerate((c, kind, self.edto_from.text().strip(), self.edto_to.text().strip())):
            it = QTableWidgetItem(val)
            if col == 1:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.edto_table.setItem(r, col, it)
        self.edto_table.blockSignals(False)
        for w in (self.edto_in, self.edto_from, self.edto_to):
            w.clear()
        self._refresh_airports()

    def _rem_edto(self) -> None:
        for r in sorted({i.row() for i in self.edto_table.selectedIndexes()}, reverse=True):
            self.edto_table.removeRow(r)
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

    def _refresh_airports(self, select: Optional[tuple[str, int]] = None) -> None:
        """Approach table: one row per airport; keep current selections."""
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
                    combo.addItem(self._chart_text(ch, "C" if role == "EDTO" else self._cat()), f"chart:{ch.id}")
                    # EDTO: category C minima (OM-A 10.5.1.7.2); 60-min airports: the aircraft category
            else:
                combo.addItem("No approach saved - use 'Enter approach...'", "none")
            want = select[1] if select and select[0] == icao else keep.get(icao + role)
            if want is not None:
                i = combo.findData(want if not isinstance(want, int) else f"chart:{want}")
                if i >= 0:
                    combo.setCurrentIndex(i)
            self.ap_table.setCellWidget(r, 2, combo)

    def _cat(self) -> str:
        ac = self.services.repo.get_aircraft(self.aircraft.currentData() or "")
        return (ac.approach_category if ac else "") or "C"

    @staticmethod
    def _chart_text(ch: ApproachChart, cat: str) -> str:
        m = ch.minima_for(cat)
        if not m:
            return f"{ch.label} - no CAT {cat} minima"
        h = m.dh_ft if m.dh_ft is not None else m.mdh_ft
        v = m.visibility() or m.rvr()
        return f"{ch.label}  {('DH' if m.dh_ft is not None else 'MDH')} {h} / {v.original if v else '?'}"

    def _enter_approach(self) -> None:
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

    def _selected_chart(self, action: str) -> Optional[tuple[str, ApproachChart]]:
        """(icao, chart) chosen in step 5 for the selected airport. If 'All saved approaches' is chosen and the
        airport has exactly one, that one; otherwise the dispatcher is asked to choose it."""
        r = self.ap_table.currentRow()
        if r < 0:
            QMessageBox.information(self, "Approach", "Select the airport in the table first.")
            return None
        icao = self.ap_table.item(r, 0).text()
        a = self.services.repo.get_airport(icao)
        charts = a.charts if a and not a.reference_stub else []
        if not charts:
            QMessageBox.information(self, "Approach", f"{icao}: no saved approach - use 'Enter approach...'.")
            return None
        data = str(self.ap_table.cellWidget(r, 2).currentData() or "")
        if data.startswith("chart:"):
            ch = next((c for c in charts if str(c.id) == data.split(":")[1]), None)
        else:
            ch = charts[0] if len(charts) == 1 else None
        if ch is None:
            QMessageBox.information(self, "Approach", f"{icao} has {len(charts)} saved approaches - choose the one "
                                    f"to {action} in the Approach column first.")
            return None
        return icao, ch

    def _edit_approach(self) -> None:
        sel = self._selected_chart("edit")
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
        windows, edto_alts, enr_windows, enr_alts = {}, [], {}, []
        for icao, kind, f, t in self._edto_rows():
            if len(icao) != 4:
                continue
            alts, wins = (edto_alts, windows) if kind == "EDTO" else (enr_alts, enr_windows)
            alts.append(icao)
            s = _hhmm_after(f, etd)
            e = _hhmm_after(t, s) if s else None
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
            snap = chart_snapshot(ch, "C" if role == "EDTO" else self._cat(), a.elevation_ft) if ch else None
            if snap and icao not in planned:
                planned[icao] = snap
        fl = Flight(flight_number="FLOW", flight_date=etd.date(), departure=self.dep.text().strip().upper(),
                    destination=self.dest.text().strip().upper(), alternates=self._alternates(),
                    registration=self.reg.text().strip().upper(), aircraft_type=self.aircraft.currentData() or "",
                    etd=etd, eta=eta, std=etd, sta=eta, times_basis="STD/STA",
                    commander_category="INEXPERIENCED" if self.inexp.isChecked() else "EXPERIENCED",
                    edto=bool(edto_alts), edto_alternates=edto_alts, edto_alternate_windows=windows,
                    enroute_alternates=enr_alts, enroute_alternate_windows=enr_windows,
                    planned_approaches=planned, forecast_only=True)
        if len(fl.departure) != 4 or len(fl.destination) != 4:
            problems.insert(0, "Enter departure and destination (ICAO).")
        return fl, problems

    def build_inputs(self, fl: Flight) -> dict[str, AirportDataInput]:
        from ...parsers.briefing import split_briefing
        codes = list(dict.fromkeys([fl.departure, fl.destination] + fl.alternates + fl.edto_alternates
                                   + fl.enroute_alternates))
        now = datetime.now(UTC)
        res = split_briefing(self.wx.toPlainText(), codes, now)
        out = {}
        for c, parts in res.per_airport.items():
            if any(parts.values()):
                out[c] = AirportDataInput(c, metar_raw="", taf_raw=parts["taf"],  # TAF only - METARs ignored
                                          notam_raw=parts["notam"], runways_raw=parts.get("runways", ""),
                                          entered_at=now)
        return out

    def run(self) -> None:
        from ...engine import assess_flight
        from ...engine.flow import flow_summary
        fl, problems = self.build_flight()
        if problems:
            QMessageBox.warning(self, "Dispatch Flow", "\n".join(problems))
            if not fl.departure or not fl.destination:
                return
        repo = self.services.repo
        aircraft = repo.get_aircraft(fl.aircraft_type)
        inputs = self.build_inputs(fl)
        fa = assess_flight(fl, repo.get_airport, aircraft, inputs, repo.load_ruleset())
        self.last = fa
        self.rows = flow_summary(fa)
        self._show_rows()

    def _show_rows(self) -> None:
        self.res.setRowCount(0)
        for r, row in enumerate(self.rows):
            self.res.insertRow(r)
            for c, v in enumerate((row.icao, row.role, row.wx_result, row.other_result, row.final_minima,
                                   row.forecast, row.window)):
                it = QTableWidgetItem(v)
                if c == 2:
                    it.setForeground(QColor(STATUS_COLOR.get(row.wx_status, "#c9d4e3")))
                elif c == 3:
                    it.setForeground(QColor(STATUS_COLOR.get(row.other_status, "#c9d4e3")))
                elif c == 0:
                    it.setToolTip(f"Overall: {row.result}")
                self.res.setItem(r, c, it)
        edto = [x for x in self.rows if x.role == "EDTO"]
        bad = [x for x in self.rows if x.status == Status.INVALID]
        unk = [x for x in self.rows if x.status == Status.UNKNOWN]
        parts = [f"<b>{len(self.rows) - len(bad) - len(unk)}</b> suitable, <b style='color:#ff4d4f'>{len(bad)}</b> "
                 f"not suitable, <b style='color:#b48cff'>{len(unk)}</b> insufficient data."]
        if edto:
            if any(x.status == Status.INVALID for x in edto):
                parts.append("<b style='color:#ff4d4f'>EDTO: NO-GO</b> (an EDTO airport is not suitable in its window)")
            elif any(x.status == Status.UNKNOWN for x in edto):
                parts.append("<b style='color:#b48cff'>EDTO: cannot be confirmed</b>")
            else:
                parts.append("<b style='color:#2ecc71'>EDTO: GO</b> (all EDTO airports suitable in their windows)")
        self.summary.setText(" &nbsp; ".join(parts))
        if self.rows:
            self.res.selectRow(0)

    def _show_detail(self) -> None:
        from ...reports.html_report import _minima_section
        r = self.res.currentRow()
        if not (0 <= r < len(self.rows)):
            return
        row = self.rows[r]
        col = STATUS_COLOR.get(row.status, "#c9d4e3")
        h = [f"<h3>{escape(row.icao)} &nbsp; {escape(row.role)} &nbsp; <span style='color:{col}'>{escape(row.result)}"
             f"</span></h3>", f"<p>Window: <b>{escape(row.window)}</b> &nbsp; Approach: <b>{escape(row.approach)}</b>"
             + (f"<br>Chart: {escape(row.published)}" if row.published else "")
             + f"<br>Final minima: <b>{escape(row.final_minima or '-')}</b> &nbsp; Forecast worst: "
             f"<b>{escape(row.forecast or '-')}</b></p>"]
        for title, st, res, why, cond in (
                ("Weather", row.wx_status, row.wx_result, row.wx_why, row.wx_conditions),
                ("Other", row.other_status, row.other_result, row.other_why, row.other_conditions)):
            c2 = STATUS_COLOR.get(st, "#c9d4e3")
            h.append(f"<p><b>{title}:</b> <span style='color:{c2}'><b>{escape(res)}</b></span></p>")
            items = [escape(x) for x in why] + [f"<i>check:</i> {escape(x)}" for x in cond]
            if items:
                h.append("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
        if row.assessment is not None and row.role != "DEP":
            h.append(_minima_section(row.assessment))
        self.detail.setHtml("".join(h))
