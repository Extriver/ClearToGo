"""Approach Minima Database - published (Jeppesen) approach minima entered by the dispatcher.

Values are typed from the chart, or read from a Jeppesen Trip Kit PDF on this computer (operator 2026-12-03,
``data/jeppesen_tripkit.py``: text of the PDF, no OCR, no data retrieval; imported entries are NOT VERIFIED until the
dispatcher checks them). The entries are LANDING minima; the planning minima (destination / alternate / EDTO) are
derived from them by the engine per the OM-A.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.models import AirportInfo, ApproachChart, ChartMinima
from ...core.units import REGIONS, RVR_UNITS, VIS_UNITS, region_defaults
from ..widgets import fill_table, make_table, page_header

APPROACH_TYPES = ["ILS", "LOC", "GLS", "RNAV", "RNP", "LPV", "LNAV/VNAV", "LNAV", "VOR", "VOR/DME", "NDB", "SRA",
                  "PAR", "CIRCLING", "OTHER"]
OMA_CATEGORIES = ["CAT I", "CAT II", "CAT III", "NPA", "CIRCLING"]
LIGHTING = [("", "not entered (factor 1.0 used)"), ("HI", "HI approach + runway lighting"),
            ("OTHER", "other lighting installation"), ("NONE", "no lighting")]
CATS = ["A", "B", "C", "D"]
APPROACH_LIGHTS = [("", "not entered (Basic assumed)"), ("FULL", "Full - ALS 720 m or more"),
                   ("INTERMEDIATE", "Intermediate - ALS 420-719 m"), ("BASIC", "Basic - ALS less than 420 m"),
                   ("NIL", "Nil approach lights")]
MIN_COLS = ["DA ft", "DH ft", "MDA ft", "MDH ft", "VIS", "VIS unit", "RVR", "RVR unit", "Remarks"]
C_DA, C_DH, C_MDA, C_MDH, C_VIS, C_VU, C_RVR, C_RU, C_REM = range(len(MIN_COLS))


def default_oma_category(approach_type: str) -> str:
    """Suggested OM-A table row - the dispatcher can change it. LPV and LNAV/VNAV = NPA (operator 2026-12-04, Q20)."""
    t = approach_type.upper()
    if t in ("ILS", "GLS", "PAR"):
        return "CAT I"
    if t == "CIRCLING":
        return "CIRCLING"
    return "NPA"


def _int_or_none(text: str, name: str) -> Optional[int]:
    t = text.strip()
    if not t:
        return None
    if not t.lstrip("-").isdigit():
        raise ValueError(f"{name}: '{t}' is not a whole number of feet")
    return int(t)


class ApproachMinimaPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.airports: list[AirportInfo] = []
        self.current: Optional[AirportInfo] = None
        self.chart: Optional[ApproachChart] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header(
            "Approach Minima Database",
            "Published approach minima from your Jeppesen charts: entered manually, or read from a Jeppesen Trip Kit PDF "
            "on this computer (saved NOT VERIFIED until you check them; no live data). These are LANDING minima - the "
            "planning minima (alternate / EDTO) are calculated from them per the OM-A."))

        # ---- filters
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search ICAO / name")
        self.search.textChanged.connect(self.refresh)
        self.f_country = QComboBox()
        self.f_country.setEditable(False)
        self.f_country.currentTextChanged.connect(self.refresh)
        self.f_region = QComboBox()
        self.f_region.addItems(["All regions"] + [r.title() for r in REGIONS])
        self.f_region.currentTextChanged.connect(self.refresh)
        self.f_verify = QCheckBox("Needs verification")
        self.f_verify.toggled.connect(self.refresh)
        new_ap = QPushButton("New airport")
        new_ap.clicked.connect(self._new_airport)
        self.tripkit_btn = QPushButton("Import Jeppesen trip kit...")
        self.tripkit_btn.setToolTip("Read the approach minima from Jeppesen Trip Kit PDFs saved on this computer "
                                    "(data/tripkit). Imported entries are NOT VERIFIED until you check them.")
        self.tripkit_btn.clicked.connect(self.import_tripkit)
        for w in (self.search, self.f_country, self.f_region, self.f_verify):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.tripkit_btn)
        bar.addWidget(new_ap)
        lay.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)
        self.ap_table = make_table(["ICAO", "Name", "Country", "Region", "APCH", "Verify"])
        self.ap_table.itemSelectionChanged.connect(self._airport_selected)
        split.addWidget(self.ap_table)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)

        # ---- airport
        g = QGroupBox("Airport")
        gl = QGridLayout(g)
        self.icao = QLineEdit()
        self.icao.setMaxLength(4)
        self.icao.setMaximumWidth(70)
        self.icao.editingFinished.connect(self._icao_entered)
        self.name = QLineEdit()
        self.country = QLineEdit()
        self.region = QComboBox()
        self.region.addItems([""] + [r.title() for r in REGIONS])
        self.region.setToolTip("Operational region: sets the DEFAULT visibility / RVR units only. It does not change "
                               "which OM-A provisions apply (USA / Canada provisions follow the country).")
        self.region.currentTextChanged.connect(self._region_changed)
        self.vis_unit = QComboBox()
        self.vis_unit.addItems([""] + VIS_UNITS)
        self.rvr_unit = QComboBox()
        self.rvr_unit.addItems([""] + RVR_UNITS)
        self.elev = QLineEdit()
        self.elev.setMaximumWidth(70)
        self.elev.setPlaceholderText("ft")
        self.juris = QLineEdit()
        self.juris.setPlaceholderText("e.g. EASA, FAA, TCCA")
        gl.addWidget(QLabel("ICAO"), 0, 0)
        gl.addWidget(self.icao, 0, 1)
        gl.addWidget(QLabel("Name"), 0, 2)
        gl.addWidget(self.name, 0, 3, 1, 3)
        gl.addWidget(QLabel("Country"), 1, 0)
        gl.addWidget(self.country, 1, 1, 1, 2)
        gl.addWidget(QLabel("Jurisdiction"), 1, 3)
        gl.addWidget(self.juris, 1, 4, 1, 2)
        gl.addWidget(QLabel("Region"), 2, 0)
        gl.addWidget(self.region, 2, 1, 1, 2)
        gl.addWidget(QLabel("Default VIS / RVR unit"), 2, 3)
        gl.addWidget(self.vis_unit, 2, 4)
        gl.addWidget(self.rvr_unit, 2, 5)
        gl.addWidget(QLabel("Elevation"), 3, 0)
        gl.addWidget(self.elev, 3, 1)
        save_ap = QPushButton("Save airport")
        save_ap.clicked.connect(self.save_airport)
        del_ap = QPushButton("Delete airport")
        del_ap.clicked.connect(self._delete_airport)
        gl.addWidget(save_ap, 3, 4)
        gl.addWidget(del_ap, 3, 5)
        rl.addWidget(g)

        # ---- approaches of the airport
        g2 = QGroupBox("Approaches")
        g2l = QVBoxLayout(g2)
        self.ch_table = make_table(["Approach", "RWY", "OM-A", "Chart", "Chart date", "Verified", "Status"])
        self.ch_table.setMaximumHeight(150)
        self.ch_table.itemSelectionChanged.connect(self._chart_selected)
        g2l.addWidget(self.ch_table)
        b = QHBoxLayout()
        for text, fn in (("New approach", self._new_chart), ("Delete approach", self._delete_chart),
                         ("Mark verified today", self._mark_verified)):
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            b.addWidget(btn)
        b.addStretch(1)
        g2l.addLayout(b)
        rl.addWidget(g2)

        # ---- selected approach
        g3 = QGroupBox("Approach details and published minima")
        g3l = QGridLayout(g3)
        self.c_rwy = QLineEdit()
        self.c_rwy.setMaxLength(3)
        self.c_rwy.setMaximumWidth(50)
        self.c_type = QComboBox()
        self.c_type.setEditable(True)
        self.c_type.addItems(APPROACH_TYPES)
        self.c_type.currentTextChanged.connect(self._type_changed)
        self.c_oma = QComboBox()
        self.c_oma.addItems(OMA_CATEGORIES)
        self.c_oma.setToolTip("OM-A table row used for planning minima: CAT I/II/III (DH) or NPA / circling (MDH). "
                              "LPV and LNAV/VNAV: NPA row (operator 2026-12-04, Q20).")
        self.c_name = QLineEdit()
        self.c_name.setPlaceholderText("optional, e.g. ILS Z RWY 26")
        self.c_ref = QLineEdit()
        self.c_ref.setPlaceholderText("e.g. 11-1")
        self.c_date = QLineEdit()
        self.c_date.setPlaceholderText("chart date / revision")
        self.c_verified = QLineEdit()
        self.c_verified.setPlaceholderText("YYYY-MM-DD")
        self.c_need = QCheckBox("Needs verification")
        self.c_alt_na = QCheckBox("Alternate minima NOT authorised")
        self.c_alt_na.setToolTip("Tick if the chart states that alternate minima are not authorised - the approach is "
                                 "then not used for alternate planning minima (OM-A 10.1.5.4).")
        self.c_tdze = QLineEdit()
        self.c_tdze.setPlaceholderText("ft")
        self.c_tdze.setMaximumWidth(60)
        self.c_tdze.setToolTip("TDZE / threshold elevation - used to derive DH/MDH from DA/MDA if no height entered.")
        self.c_light = QComboBox()
        for code, text in LIGHTING:
            self.c_light.addItem(text, code)
        self.c_light.setToolTip("Lighting row of OM-A 10.1.5.2.8 (visibility -> RVR conversion).")
        self.c_als = QComboBox()
        for code, text in APPROACH_LIGHTS:
            self.c_als.addItem(text, code)
        self.c_als.setToolTip("Approach light facility class (OM-A 10.1.5.2.3) - selects the OM-A lowest non-precision "
                              "minima. Not entered = Basic facilities (highest floor) is assumed.")
        self.c_faf_mm = QCheckBox("LOC with FAF + MM")
        self.c_faf_mm.setToolTip("LOC approach with FAF and middle marker: OM-A lowest visibility 1200 m (10.1.5.2.3 "
                                 "note 5).")
        self.c_light_req = QLineEdit()
        self.c_light_req.setPlaceholderText("lighting requirements from the chart")
        self.c_rem = QLineEdit()
        self.c_rem.setPlaceholderText("restrictions / remarks (e.g. alternate minima not authorised)")
        row = 0
        for lbl, w, col, span in (("RWY", self.c_rwy, 0, 1), ("Type", self.c_type, 2, 1), ("OM-A", self.c_oma, 4, 1)):
            g3l.addWidget(QLabel(lbl), row, col)
            g3l.addWidget(w, row, col + 1, 1, span)
        row += 1
        g3l.addWidget(QLabel("Name"), row, 0)
        g3l.addWidget(self.c_name, row, 1, 1, 3)
        g3l.addWidget(QLabel("TDZE"), row, 4)
        g3l.addWidget(self.c_tdze, row, 5)
        row += 1
        g3l.addWidget(QLabel("Chart"), row, 0)
        g3l.addWidget(self.c_ref, row, 1)
        g3l.addWidget(QLabel("Date"), row, 2)
        g3l.addWidget(self.c_date, row, 3)
        g3l.addWidget(QLabel("Verified"), row, 4)
        g3l.addWidget(self.c_verified, row, 5)
        row += 1
        g3l.addWidget(QLabel("Appr. lights"), row, 0)
        g3l.addWidget(self.c_als, row, 1, 1, 2)
        g3l.addWidget(QLabel("RVR conv."), row, 3)
        g3l.addWidget(self.c_light, row, 4, 1, 2)
        row += 1
        g3l.addWidget(QLabel("Lighting req."), row, 0)
        g3l.addWidget(self.c_light_req, row, 1, 1, 3)
        g3l.addWidget(self.c_faf_mm, row, 4, 1, 2)
        row += 1
        g3l.addWidget(QLabel("Remarks"), row, 0)
        g3l.addWidget(self.c_rem, row, 1, 1, 5)
        row += 1
        g3l.addWidget(self.c_alt_na, row, 1, 1, 3)
        g3l.addWidget(self.c_need, row, 4, 1, 2)
        row += 1
        self.min_table = QTableWidget(len(CATS), len(MIN_COLS))
        self.min_table.setHorizontalHeaderLabels(MIN_COLS)
        self.min_table.setVerticalHeaderLabels([f"CAT {c}" for c in CATS])
        self.min_table.setMinimumHeight(150)
        self.min_table.setToolTip("Enter only the categories published / needed. Precision: DA and/or DH. "
                                  "Non-precision / circling: MDA and/or MDH. VIS and/or RVR with their units "
                                  "(SM fractions like 1/2 or 1 1/4 are accepted).")
        for c, w in enumerate((60, 60, 60, 60, 55, 60, 55, 60)):
            self.min_table.setColumnWidth(c, w)
        self.min_table.horizontalHeader().setStretchLastSection(True)
        g3l.addWidget(self.min_table, row, 0, 1, 6)
        row += 1
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setObjectName("Muted")
        save_ch = QPushButton("Save approach")
        save_ch.clicked.connect(self.save_chart)
        show_ch = QPushButton("Show chart")
        show_ch.setToolTip("Show the Jeppesen chart of this approach (trip kit on this PC)")
        show_ch.clicked.connect(self.show_chart)
        g3l.addWidget(self.msg, row, 0, 1, 4)
        g3l.addWidget(show_ch, row, 4)
        g3l.addWidget(save_ch, row, 5)
        rl.addWidget(g3)
        rl.addStretch(1)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(right)
        split.addWidget(sa)
        split.setSizes([330, 700])
        self._reset_minima_grid()

    # ------------------------------------------------------------------ list / filters
    def refresh(self, *_args) -> None:
        repo = self.services.repo
        region = self.f_region.currentText()
        country = self.f_country.currentText()
        self.airports = repo.chart_airports(self.search.text(), "" if country in ("", "All countries") else country,
                                            "" if region == "All regions" else region.upper(), self.f_verify.isChecked())
        countries = sorted({a.country for a in repo.list_airports() if a.country})
        self.f_country.blockSignals(True)
        cur = self.f_country.currentText()
        self.f_country.clear()
        self.f_country.addItems(["All countries"] + countries)
        self.f_country.setCurrentText(cur if cur in countries else "All countries")
        self.f_country.blockSignals(False)
        keep = self.current.icao if self.current else None
        self.ap_table.blockSignals(True)
        fill_table(self.ap_table, [[a.icao, a.name, a.country, a.ops_region.title(), len(a.charts),
                                    sum(c.verification_due for c in a.charts) or ""] for a in self.airports])
        self.ap_table.blockSignals(False)
        for r, a in enumerate(self.airports):
            if a.icao == keep:
                self.ap_table.selectRow(r)
                break

    def _airport_selected(self) -> None:
        r = self.ap_table.currentRow()
        if 0 <= r < len(self.airports):
            self.load_airport(self.airports[r].icao)

    def load_airport(self, icao: str) -> None:
        a = self.services.repo.get_airport(icao)
        self.current = a if a and not a.reference_stub else None
        a = self.current or AirportInfo(icao=icao.upper(), name="")
        self.icao.setText(a.icao)
        self.name.setText(a.name)
        self.country.setText(a.country)
        self.juris.setText(a.jurisdiction)
        self.region.blockSignals(True)
        self.region.setCurrentText(a.ops_region.title())
        self.region.blockSignals(False)
        self.vis_unit.setCurrentText(a.vis_unit_default)
        self.rvr_unit.setCurrentText(a.rvr_unit_default)
        self.elev.setText("" if a.elevation_ft is None else str(a.elevation_ft))
        self._fill_charts()
        self._new_chart()

    def _fill_charts(self, select_id: Optional[int] = None) -> None:
        charts = self.current.charts if self.current else []
        self.ch_table.blockSignals(True)
        fill_table(self.ch_table, [[c.label + ("" if c.alternate_minima_authorized else " (no ALTN)"), c.runway,
                                    c.oma_category, c.chart_ref, c.chart_date, c.last_verified or "",
                                    "VERIFY" if c.verification_due else "ok"] for c in charts])
        self.ch_table.blockSignals(False)
        for r, c in enumerate(charts):
            if c.id == select_id:
                self.ch_table.selectRow(r)

    def import_tripkit(self):
        """'Import Jeppesen trip kit' window (non-blocking reading; the list refreshes when it closes)."""
        from ..tripkit_import_dialog import TripkitImportDialog
        dlg = TripkitImportDialog(self.services, self)
        dlg.finished.connect(lambda *_: self._after_tripkit(dlg))
        dlg.show()
        self._tripkit_dlg = dlg
        return dlg

    def _after_tripkit(self, dlg) -> None:
        if dlg.saved:
            self.refresh()
            self.main.status(f"{dlg.saved} approaches imported from the Jeppesen trip kit - NOT VERIFIED until "
                             "checked against the charts.")

    # ------------------------------------------------------------------ airport
    def _region_changed(self, text: str) -> None:
        """Selecting a region sets its default units; they can still be changed (default, not a restriction)."""
        if not text:
            return
        vu, ru = region_defaults(text.upper())
        self.vis_unit.setCurrentText(vu)
        self.rvr_unit.setCurrentText(ru)

    def _icao_entered(self) -> None:
        """New airport: fill name / country / region from the bundled reference list (editable)."""
        from ...data.geodata import US_TERRITORIES, airport_reference
        code = self.icao.text().strip().upper()
        if self.current is not None or len(code) != 4:
            return
        ref = airport_reference(code)
        if not ref:
            return
        iso, name, iata = ref
        if not self.name.text().strip():
            self.name.setText(name)
        if not self.country.text().strip() and iso not in US_TERRITORIES:
            self.country.setText(iso)
        if not self.region.currentText():
            self.region.setCurrentText({"US": "United States", "CA": "Canada"}.get(iso, ""))

    def _new_airport(self) -> None:
        self.ap_table.clearSelection()
        self.current = None
        for w in (self.icao, self.name, self.country, self.juris, self.elev):
            w.clear()
        self.region.setCurrentIndex(0)
        self.vis_unit.setCurrentIndex(0)
        self.rvr_unit.setCurrentIndex(0)
        self._fill_charts()
        self._new_chart()
        self.icao.setFocus()

    def airport_from_form(self) -> AirportInfo:
        code = self.icao.text().strip().upper()
        elev = self.elev.text().strip()
        if elev and not elev.lstrip("-").isdigit():
            raise ValueError("Elevation must be a whole number of feet.")
        return AirportInfo(icao=code, name=self.name.text().strip(), country=self.country.text().strip(),
                           jurisdiction=self.juris.text().strip(), elevation_ft=int(elev) if elev else None,
                           ops_region=self.region.currentText().upper(), vis_unit_default=self.vis_unit.currentText(),
                           rvr_unit_default=self.rvr_unit.currentText(),
                           iata=self.current.iata if self.current else "")

    def save_airport(self) -> bool:
        try:
            a = self.airport_from_form()
            self.services.repo.save_airport_header(a)
        except ValueError as exc:
            QMessageBox.warning(self, "Airport", str(exc))
            return False
        self.current = self.services.repo.get_airport(a.icao)
        self.main.status(f"{a.icao} saved.")
        self.refresh()
        return True

    def _delete_airport(self) -> None:
        if not self.current:
            return
        n = len(self.current.charts)
        if QMessageBox.question(self, "Delete airport", f"Delete {self.current.icao} with its runways, approaches "
                                f"and {n} published approach(es)?") != QMessageBox.StandardButton.Yes:
            return
        self.services.repo.delete_airport(self.current.icao)
        self._new_airport()
        self.refresh()

    # ------------------------------------------------------------------ approaches
    def _type_changed(self, text: str) -> None:
        if self.chart is None or self.chart.id is None:  # suggestion for new entries only
            self.c_oma.setCurrentText(default_oma_category(text))

    def _reset_minima_grid(self) -> None:
        vu = (self.current.vis_unit_default if self.current else "") or self.vis_unit.currentText() or "M"
        ru = (self.current.rvr_unit_default if self.current else "") or self.rvr_unit.currentText() or "M"
        self.min_table.clearContents()
        for r in range(len(CATS)):
            for c in range(len(MIN_COLS)):
                if c in (C_VU, C_RU):
                    combo = QComboBox()
                    combo.addItems(VIS_UNITS if c == C_VU else RVR_UNITS)
                    combo.setCurrentText(vu if c == C_VU else ru)
                    self.min_table.setCellWidget(r, c, combo)
                else:
                    self.min_table.setItem(r, c, QTableWidgetItem(""))

    def _new_chart(self) -> None:
        self.chart = ApproachChart(self.current.icao if self.current else "", "", "ILS", "CAT I")
        self.ch_table.clearSelection()
        for w in (self.c_rwy, self.c_name, self.c_ref, self.c_date, self.c_verified, self.c_tdze, self.c_light_req,
                  self.c_rem):
            w.clear()
        self.c_type.setCurrentText("ILS")
        self.c_oma.setCurrentText("CAT I")
        self.c_light.setCurrentIndex(0)
        self.c_als.setCurrentIndex(0)
        self.c_faf_mm.setChecked(False)
        self.c_need.setChecked(False)
        self.c_alt_na.setChecked(False)
        self._reset_minima_grid()
        self.msg.setText("New approach - enter the details and the minima, then 'Save approach'.")

    def show_chart(self):
        """Chart viewer at the selected approach (or the airport's first chart)."""
        from ..chart_viewer import show_chart
        if self.current is None:
            return None
        return show_chart(self, self.current.icao, getattr(self, "chart", None))

    def _chart_selected(self) -> None:
        r = self.ch_table.currentRow()
        if self.current and 0 <= r < len(self.current.charts):
            self.load_chart(self.current.charts[r])

    def load_chart(self, c: ApproachChart) -> None:
        self.chart = c
        self.c_rwy.setText(c.runway)
        self.c_type.setCurrentText(c.approach_type)
        self.c_oma.setCurrentText(c.oma_category)
        self.c_name.setText(c.name)
        self.c_ref.setText(c.chart_ref)
        self.c_date.setText(c.chart_date)
        self.c_verified.setText(c.last_verified.isoformat() if c.last_verified else "")
        self.c_need.setChecked(c.needs_verification)
        self.c_alt_na.setChecked(not c.alternate_minima_authorized)
        self.c_tdze.setText("" if c.tdze_ft is None else str(c.tdze_ft))
        self.c_light.setCurrentIndex(max(0, self.c_light.findData(c.lighting_class)))
        self.c_als.setCurrentIndex(max(0, self.c_als.findData(c.approach_lighting)))
        self.c_faf_mm.setChecked(c.faf_mm)
        self.c_light_req.setText(c.lighting_req)
        self.c_rem.setText(c.remarks)
        self._reset_minima_grid()
        for m in c.minima:
            r = CATS.index(m.aircraft_cat)
            for col, val in ((C_DA, m.da_ft), (C_DH, m.dh_ft), (C_MDA, m.mda_ft), (C_MDH, m.mdh_ft),
                             (C_VIS, m.vis_value), (C_RVR, m.rvr_value), (C_REM, m.remarks)):
                self.min_table.item(r, col).setText("" if val is None else str(val))
            if m.vis_unit:
                self.min_table.cellWidget(r, C_VU).setCurrentText(m.vis_unit)
            if m.rvr_unit:
                self.min_table.cellWidget(r, C_RU).setCurrentText(m.rvr_unit)
        due = " - VERIFICATION DUE" if c.verification_due else ""
        self.msg.setText(f"{c.label}: {len(c.minima)} category line(s){due}.")

    def _cell(self, r: int, c: int) -> str:
        it = self.min_table.item(r, c)
        return it.text().strip() if it else ""

    def chart_from_form(self) -> ApproachChart:
        if not self.current:
            raise ValueError("Save the airport first.")
        if not self.c_rwy.text().strip() and self.c_oma.currentText() != "CIRCLING":
            raise ValueError("Enter the runway.")
        ver = self.c_verified.text().strip()
        try:
            verified = date.fromisoformat(ver) if ver else None
        except ValueError:
            raise ValueError("Verified date must be YYYY-MM-DD.") from None
        tdze = _int_or_none(self.c_tdze.text(), "TDZE")
        minima = []
        for r, cat in enumerate(CATS):
            vals = [self._cell(r, c) for c in (C_DA, C_DH, C_MDA, C_MDH, C_VIS, C_RVR, C_REM)]
            if not any(vals):
                continue
            minima.append(ChartMinima(
                cat, _int_or_none(vals[0], f"CAT {cat} DA"), _int_or_none(vals[1], f"CAT {cat} DH"),
                _int_or_none(vals[2], f"CAT {cat} MDA"), _int_or_none(vals[3], f"CAT {cat} MDH"),
                vals[4], self.min_table.cellWidget(r, C_VU).currentText() if vals[4] else "",
                vals[5], self.min_table.cellWidget(r, C_RU).currentText() if vals[5] else "", vals[6]))
        if not minima:
            raise ValueError("Enter the minima for at least one aircraft category.")
        return ApproachChart(
            icao=self.current.icao, runway=self.c_rwy.text().strip().upper(), approach_type=self.c_type.currentText(),
            oma_category=self.c_oma.currentText(), name=self.c_name.text().strip(),
            lighting_req=self.c_light_req.text().strip(), lighting_class=self.c_light.currentData() or "",
            tdze_ft=tdze, remarks=self.c_rem.text().strip(), chart_ref=self.c_ref.text().strip(),
            chart_date=self.c_date.text().strip(), last_verified=verified, needs_verification=self.c_need.isChecked(),
            minima=minima, id=self.chart.id if self.chart else None,
            alternate_minima_authorized=not self.c_alt_na.isChecked(),
            approach_lighting=self.c_als.currentData() or "", faf_mm=self.c_faf_mm.isChecked())

    def save_chart(self) -> Optional[int]:
        try:
            c = self.chart_from_form()
            cid = self.services.repo.save_chart(c)
        except ValueError as exc:
            self.msg.setText(f"Not saved: {exc}")
            QMessageBox.warning(self, "Approach", f"Not saved:\n{exc}")
            return None
        self.current = self.services.repo.get_airport(c.icao)
        self._fill_charts(cid)
        self.chart = next((x for x in self.current.charts if x.id == cid), None)
        self.msg.setText(f"{c.label} saved.")
        self.refresh()
        return cid

    def _delete_chart(self) -> None:
        if not (self.chart and self.chart.id):
            return
        if QMessageBox.question(self, "Delete approach", f"Delete {self.chart.label}?") != \
                QMessageBox.StandardButton.Yes:
            return
        self.services.repo.delete_chart(self.chart.id)
        self.current = self.services.repo.get_airport(self.current.icao)
        self._fill_charts()
        self._new_chart()
        self.refresh()

    def _mark_verified(self) -> None:
        if not (self.chart and self.chart.id):
            return
        cid = self.chart.id
        self.services.repo.mark_chart_verified(cid)
        self.current = self.services.repo.get_airport(self.current.icao)
        self._fill_charts(cid)
        self.refresh()
