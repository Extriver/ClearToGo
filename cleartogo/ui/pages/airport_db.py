"""Airport and aircraft-type reference database."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.models import AircraftType, AirportInfo, Approach, Runway
from ..widgets import FieldSpec, FormDialog, fill_table, hbox, make_table, page_header

AIRPORT_FIELDS = [
    FieldSpec("icao", "ICAO", required=True),
    FieldSpec("name", "Name", required=True),
    FieldSpec("iata", "IATA"),
    FieldSpec("country", "Country"),
    FieldSpec("jurisdiction", "Authority / jurisdiction label",
              tooltip="Informational in Phase 1 - regulatory applicability is NOT derived from this field."),
    FieldSpec("elevation_ft", "Elevation (ft)", "int"),
    FieldSpec("latitude", "Latitude (deg, N+)", "float"),
    FieldSpec("longitude", "Longitude (deg, E+)", "float"),
    FieldSpec("operating_hours", "Operating hours (UTC)", tooltip="H24 or HHMM-HHMM (UTC). Empty = unknown."),
    FieldSpec("rff_category", "RFF category (published)", "int"),
    FieldSpec("oma_category", "OM-A aerodrome category (10.1.4.3)", "choice", choices=["", "A", "B", "C"]),
    FieldSpec("authorized_uses", "Authorised uses (DESTINATION, ALTERNATE, REFUELING)", "list",
              tooltip="From the operator's authorised airports list (OM-A 2.3.7). Empty = unknown."),
    FieldSpec("isolated", "Isolated aerodrome", "bool"),
    FieldSpec("us_special_pic", "USA Special PIC airport", "bool"),
    FieldSpec("data_source", "Data source / reference (e.g. AIP AD 2, date)", required=True),
    FieldSpec("is_demo", "Fictional demo record", "bool"),
    FieldSpec("notes", "Notes", "multiline"),
]
RUNWAY_FIELDS = [
    FieldSpec("designator", "Designator (single direction, e.g. 09L)", required=True),
    FieldSpec("true_heading_deg", "True heading (deg)", "float",
              tooltip="Used for wind components - METAR/TAF winds are TRUE."),
    FieldSpec("length_m", "Length (m)", "int"),
    FieldSpec("width_m", "Width (m)", "int"),
    FieldSpec("tora_m", "TORA (m)", "int"),
    FieldSpec("toda_m", "TODA (m)", "int"),
    FieldSpec("asda_m", "ASDA (m)", "int"),
    FieldSpec("lda_m", "LDA (m)", "int"),
    FieldSpec("surface", "Surface"),
    FieldSpec("lighting", "Lighting"),
]
APPROACH_FIELDS = [
    FieldSpec("runway", "Runway", required=True),
    FieldSpec("approach_type", "Type", "choice",
              choices=["ILS", "LOC", "GLS", "RNP", "VOR", "NDB", "CIRCLING", "VISUAL", "OTHER"]),
    FieldSpec("category", "OM-A category (alternate table row)", "choice",
              choices=["CAT I", "CAT II", "CAT III", "NPA", "CIRCLING", "VISUAL"],
              tooltip="Row of the OM-A 10.1.5.4 alternate minima table. Enter CAT II/III minima as separate lines."),
    FieldSpec("name", "Name (chart title)"),
    FieldSpec("minimum_height_ft", "DH / MDH (ft above threshold; circling: above aerodrome)", "int"),
    FieldSpec("minimum_visibility_m", "Minimum visibility / RVR (m)", "int"),
    FieldSpec("required_navaids", "Required navaid idents (comma separated)", "list"),
    FieldSpec("is_precision", "Precision approach", "bool"),
    FieldSpec("alternate_minima_authorized", "Alternate minima authorised (uncheck if chart says NA)", "bool"),
]
AIRCRAFT_FIELDS = [
    FieldSpec("code", "Type code", required=True),
    FieldSpec("name", "Name", required=True),
    FieldSpec("engine_count", "Engines", "int"),
    FieldSpec("max_crosswind_kt", "Max crosswind (kt)", "float"),
    FieldSpec("max_tailwind_kt", "Max tailwind (kt)", "float"),
    FieldSpec("min_runway_length_m", "Min runway length (m)", "int"),
    FieldSpec("min_runway_width_m", "Min runway width (m)", "int"),
    FieldSpec("required_rff_category", "Required RFF category (fallback if not in OM-A)", "int"),
    FieldSpec("approach_category", "ICAO approach category (A-D)", "choice", choices=["", "A", "B", "C", "D"]),
    FieldSpec("default_vref_kt", "Default Vref (kt) - USA / Canada approach category", "int",
              tooltip="Typical landing Vref of the type, used when a flight has no Vref entered (the flight's own "
                      "Vref always wins). USA / Canada: Vref up to 140 kt = CAT C, above = CAT D."),
    FieldSpec("oma_family", "OM-A table key (aircraft family, or blank)",
              tooltip="Links the type to OM-A tables (RFFS, crosswind, fleet list)."),
    FieldSpec("data_source", "Data source (AFM / OM-B reference)", required=True),
    FieldSpec("is_demo", "Fictional demo record", "bool"),
]


def _icao_ok(v: dict) -> Optional[str]:
    code = v.get("icao", "").upper()
    if len(code) != 4 or not code.isalnum():
        return "ICAO code must be 4 alphanumeric characters."
    return None


class AirportDatabasePage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.airports: list[AirportInfo] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Airport Database",
                                  "Reference data used by the assessment engine. Records marked DEMO are fictional. "
                                  "Enter real data only from authorised sources (AIP / approved provider)."))
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # ---------------------------------------------------------- airports tab
        ap = QWidget()
        al = QVBoxLayout(ap)
        b_quick = QPushButton("Runways && minima entry…")
        b_quick.setObjectName("Primary")
        b_quick.clicked.connect(self._quick_entry)
        b_add = QPushButton("Add airport")
        b_add.clicked.connect(self._add_airport)
        b_edit = QPushButton("Edit airport")
        b_edit.clicked.connect(self._edit_airport)
        b_del = QPushButton("Delete airport")
        b_del.setObjectName("Danger")
        b_del.clicked.connect(self._delete_airport)
        b_rwimp = QPushButton("Import runways from trip kit…")
        b_rwimp.setToolTip("Read runway data from the Jeppesen trip kit airport charts (10-9) - saved as NOT VERIFIED")
        b_rwimp.clicked.connect(lambda: self.import_runways())
        al.addLayout(hbox(b_quick, b_add, b_edit, b_del, b_rwimp, None))
        split = QSplitter(Qt.Orientation.Vertical)
        self.ap_table = make_table(["ICAO", "Name", "Country", "OM-A cat", "Authorised", "Hours", "RFF", "Runways",
                                    "Approaches", "Demo", "Source"])
        self.ap_table.itemSelectionChanged.connect(self._show_details)
        self.ap_table.doubleClicked.connect(self._edit_airport)
        split.addWidget(self.ap_table)

        det = QWidget()
        dl = QVBoxLayout(det)
        dl.setContentsMargins(0, 0, 0, 0)
        b_rw_add = QPushButton("Add runway")
        b_rw_add.clicked.connect(self._add_runway)
        b_rw_edit = QPushButton("Edit runway")
        b_rw_edit.clicked.connect(self._edit_runway)
        b_rw_del = QPushButton("Delete runway")
        b_rw_del.clicked.connect(self._delete_runway)
        dl.addLayout(hbox(b_rw_add, b_rw_edit, b_rw_del, None))
        self.rw_table = make_table(["RWY", "True hdg", "Length", "Width", "TORA", "TODA", "ASDA", "LDA",
                                    "Surface", "Lighting", "Source"])
        dl.addWidget(self.rw_table)
        b_ap_add = QPushButton("Add approach")
        b_ap_add.clicked.connect(self._add_approach)
        b_ap_edit = QPushButton("Edit approach")
        b_ap_edit.clicked.connect(self._edit_approach)
        b_ap_del = QPushButton("Delete approach")
        b_ap_del.clicked.connect(self._delete_approach)
        dl.addLayout(hbox(b_ap_add, b_ap_edit, b_ap_del, None))
        self.appr_table = make_table(["Approach", "RWY", "Type", "OM-A cat", "DH/MDH ft", "Vis/RVR m", "Navaids",
                                      "Alt. minima"])
        dl.addWidget(self.appr_table)
        split.addWidget(det)
        split.setSizes([300, 400])
        al.addWidget(split, 1)
        tabs.addTab(ap, "Airports")

        # ---------------------------------------------------------- aircraft tab
        ac = QWidget()
        cl = QVBoxLayout(ac)
        c_add = QPushButton("Add aircraft type")
        c_add.clicked.connect(self._add_aircraft)
        c_edit = QPushButton("Edit")
        c_edit.clicked.connect(self._edit_aircraft)
        c_del = QPushButton("Delete")
        c_del.setObjectName("Danger")
        c_del.clicked.connect(self._delete_aircraft)
        cl.addLayout(hbox(c_add, c_edit, c_del, None))
        self.ac_table = make_table(["Code", "Name", "OM-A key", "Appr cat", "Max XW kt (fallback)", "Max TW kt",
                                    "Min RWY length m", "Min RWY width m", "Req. RFF (fallback)", "Demo", "Source"])
        self.ac_table.doubleClicked.connect(self._edit_aircraft)
        cl.addWidget(self.ac_table)
        tabs.addTab(ac, "Aircraft types")

        # ---------------------------------------------------------- authorised airports lists (OM-A 2.3.7.2)
        au = QWidget()
        ul = QVBoxLayout(au)
        imp = QPushButton("Import authorised airports list (PDF, Excel, CSV)…")
        imp.setObjectName("Primary")
        imp.clicked.connect(self._import_list)
        self.fam_filter = QComboBox()
        self.fam_filter.addItem("All types")  # the fleet comes from the OM-A pack (_fill_family_filter)
        self.fam_filter.currentTextChanged.connect(lambda _: self._refresh_approvals())
        self.review_only = QCheckBox("Only entries needing review")
        self.review_only.toggled.connect(lambda _: self._refresh_approvals())
        ul.addLayout(hbox(imp, QLabel("Type"), self.fam_filter, self.review_only, None))
        self.lists_lbl = QLabel("")
        self.lists_lbl.setObjectName("Muted")
        self.lists_lbl.setWordWrap(True)
        ul.addWidget(self.lists_lbl)
        self.appr_list_table = make_table(["Type", "Row", "ICAO", "IATA", "In airport DB", "Review", "Issues",
                                           "Source text", "File", "Note", "Marking (no meaning)"])
        ul.addWidget(self.appr_list_table)
        tabs.addTab(au, "Authorised airports")

    # ------------------------------------------------------------------ refresh

    def refresh(self) -> None:
        self.airports = self.services.repo.list_airports()
        sel = self._current_airport()
        fill_table(self.ap_table, [[a.icao, a.name, a.country, a.oma_category or "?",
                                    ", ".join(a.authorized_uses) or "(unknown)", a.operating_hours or "(unknown)",
                                    a.rff_category if a.rff_category is not None else "-", len(a.runways),
                                    len(a.approaches), "DEMO" if a.is_demo else "", a.data_source]
                                   for a in self.airports])
        if sel:
            for r, a in enumerate(self.airports):
                if a.icao == sel.icao:
                    self.ap_table.selectRow(r)
        elif self.airports:
            self.ap_table.selectRow(0)
        self._show_details()
        self.aircraft = self.services.repo.list_aircraft()
        fill_table(self.ac_table, [[a.code, a.name, a.oma_family, a.approach_category,
                                    a.max_crosswind_kt if a.max_crosswind_kt is not None else
                                    ("OM-A table" if a.oma_family else "-"),
                                    a.max_tailwind_kt if a.max_tailwind_kt is not None else "NOT SET",
                                    a.min_runway_length_m, a.min_runway_width_m,
                                    a.required_rff_category if a.required_rff_category is not None else
                                    ("OM-A 10.1.4.2" if a.oma_family else "-"),
                                    "DEMO" if a.is_demo else "", a.data_source] for a in self.aircraft])
        self._refresh_approvals()

    # ------------------------------------------------------------------ authorised airports lists

    def _fill_family_filter(self) -> None:
        """Type filter = the families on this computer (OM-A pack fleet, aircraft types, imported lists)."""
        from ...data.fleet import fleet_families
        cur = self.fam_filter.currentText()
        self.fam_filter.blockSignals(True)
        self.fam_filter.clear()
        self.fam_filter.addItems(["All types"] + fleet_families(self.services.repo))
        i = self.fam_filter.findText(cur)
        self.fam_filter.setCurrentIndex(max(i, 0))
        self.fam_filter.blockSignals(False)

    def _refresh_approvals(self) -> None:
        repo = self.services.repo
        self._fill_family_filter()
        lists = [x for x in repo.approval_lists() if x.active]
        self.lists_lbl.setText("Loaded lists: " + ("; ".join(
            f"{x.aircraft_family}: '{x.title}' ({x.entry_count} rows, imported {x.imported_at:%d %b %Y %H:%MZ})"
            for x in lists) or "none") + ". Colour markings in the source documents carry no meaning (operator "
            "confirmation) and do not affect assessments. Entries with data issues are CONDITIONAL.")
        fam = self.fam_filter.currentText()
        rows = repo.approval_entries(None if fam == "All types" else fam)
        if self.review_only.isChecked():
            rows = [r for r in rows if r.needs_review]
        in_db = set(repo.airport_codes())
        fill_table(self.appr_list_table, [[r.aircraft_family, r.row_no, r.icao or "-", r.iata or "-",
                                           "yes" if r.icao in in_db else "", "REVIEW" if r.needs_review else "",
                                           "; ".join(r.issues or []), f"{r.raw_icao} / {r.raw_iata}",
                                           r.source_ref, r.note, r.marking] for r in rows])

    def _import_list(self) -> None:
        from ...data.fleet import family_in_name, fleet_families
        path, _ = QFileDialog.getOpenFileName(
            self, "Authorised airports list", "",
            "Authorised airports list (*.pdf *.xlsx *.csv);;PDF (*.pdf);;Excel (*.xlsx);;CSV (*.csv);;All files (*)")
        if not path:
            return
        fams = fleet_families(self.services.repo)
        if fams:
            fam_field = FieldSpec("family", "Aircraft type", "choice", choices=fams)
            fam_guess = family_in_name(Path(path).name, fams) or fams[0]
        else:  # no OM-A pack yet: the dispatcher types the OM-A aircraft family
            fam_field = FieldSpec("family", "Aircraft type (OM-A family)", required=True,
                                  tooltip="The aircraft family as used in the OM-A tables. Import the OM-A rules "
                                          "(Settings) to choose from the fleet list.")
            fam_guess = ""
        d = FormDialog("Import authorised airports list", [
            fam_field, FieldSpec("title", "List title", required=True)],
            {"family": fam_guess, "title": Path(path).stem}, self,
            note="The import REPLACES the active list for that aircraft type. A PDF must be a two-column ICAO / IATA "
                 "table; an Excel (.xlsx) or CSV file needs a column headed ICAO (and IATA) - any other columns are "
                 "ignored. Old Excel files (.xls): save as .xlsx first.")
        if not d.exec():
            return
        v = d.result_values
        v["family"] = str(v["family"]).strip().upper()
        try:
            res = self.services.repo.import_approval_list(v["family"], Path(path), v["title"])
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))
            return
        QMessageBox.information(self, "Imported",
                                f"{res['rows']} rows, {res['matched']} airports matched. {res['review']} rows need "
                                f"review ({res['unmatched']} without a valid ICAO code). Marked rows: {res['red']} red, "
                                f"{res['grey']} grey.")
        self.review_only.setChecked(True)
        self._refresh_approvals()

    def _current_airport(self) -> Optional[AirportInfo]:
        row = self.ap_table.currentRow()
        if 0 <= row < len(self.airports) and self.ap_table.item(row, 0):
            code = self.ap_table.item(row, 0).text()
            return next((a for a in self.airports if a.icao == code), None)
        return None

    def _show_details(self) -> None:
        a = self._current_airport()
        rws = a.runways if a else []
        aps = a.approaches if a else []
        fill_table(self.rw_table, [[r.designator, r.true_heading_deg, r.length_m, r.width_m, r.tora_m, r.toda_m,
                                    r.asda_m, r.lda_m, r.surface, r.lighting,
                                    r.data_source or "entered"] for r in rws])
        fill_table(self.appr_table, [[p.label, p.runway, p.approach_type, p.category, p.minimum_height_ft,
                                      p.minimum_visibility_m, ", ".join(p.required_navaids),
                                      "yes" if p.alternate_minima_authorized else "NOT AUTH"] for p in aps])

    def import_runways(self):
        """'Import runways from trip kit' window (operator 2026-12-08); the list refreshes when it closes."""
        from ..runway_import_dialog import RunwayImportDialog
        dlg = RunwayImportDialog(self.services, self)
        dlg.finished.connect(lambda *_: self._after_runway_import(dlg))
        dlg.show()
        self._rw_dlg = dlg
        return dlg

    def _after_runway_import(self, dlg) -> None:
        if dlg.saved:
            self.refresh()
            self.main.status(f"Runways of {dlg.saved} airport(s) imported from the Jeppesen trip kit - NOT VERIFIED "
                             "until checked against the charts.")

    def _quick_entry(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        from ..airport_editor import AirportEditorDialog
        cur = self._current_airport()
        icao, ok = QInputDialog.getText(self, "Runways & minima", "ICAO code:", text=cur.icao if cur else "")
        icao = icao.strip().upper()
        if not ok or not icao:
            return
        if len(icao) != 4 or not icao.isalnum():
            QMessageBox.warning(self, "ICAO", "ICAO code must be 4 alphanumeric characters.")
            return
        if AirportEditorDialog(self.services, icao, self).exec():
            self.refresh()

    # ------------------------------------------------------------------ airport CRUD

    def _add_airport(self) -> None:
        d = FormDialog("Add airport", AIRPORT_FIELDS, {"operating_hours": ""}, self, validator=_icao_ok,
                       note="Enter only data from an authorised source and record that source.")
        if d.exec():
            v = d.result_values
            v["icao"] = v["icao"].upper()
            if self.services.repo.get_airport(v["icao"]):
                QMessageBox.warning(self, "Exists", f"{v['icao']} already exists - use Edit.")
                return
            self.services.repo.save_airport(AirportInfo(**v))
            self.refresh()

    def _edit_airport(self) -> None:
        a = self._current_airport()
        if not a:
            return
        vals = asdict(a)
        d = FormDialog(f"Edit airport {a.icao}", AIRPORT_FIELDS, vals, self, validator=_icao_ok)
        if d.exec():
            v = d.result_values
            if v["icao"].upper() != a.icao:
                QMessageBox.warning(self, "ICAO change", "Changing the ICAO code is not supported - add a new airport.")
                return
            for k, val in v.items():
                if k != "icao":
                    setattr(a, k, val)
            self.services.repo.save_airport(a)
            self.refresh()

    def _delete_airport(self) -> None:
        a = self._current_airport()
        if a and QMessageBox.question(self, "Delete", f"Delete {a.icao} and all its runways/approaches?") \
                == QMessageBox.StandardButton.Yes:
            self.services.repo.delete_airport(a.icao)
            self.refresh()

    # ------------------------------------------------------------------ runways / approaches

    def _edit_child(self, kind: str, index: Optional[int]) -> None:
        a = self._current_airport()
        if not a:
            QMessageBox.information(self, "Select airport", "Select an airport first.")
            return
        items = a.runways if kind == "runway" else a.approaches
        fields = RUNWAY_FIELDS if kind == "runway" else APPROACH_FIELDS
        cls = Runway if kind == "runway" else Approach
        current = asdict(items[index]) if index is not None else {}
        d = FormDialog(f"{'Edit' if index is not None else 'Add'} {kind} - {a.icao}", fields, current, self)
        if not d.exec():
            return
        v = d.result_values
        v[fields[0].key] = v[fields[0].key].upper()
        obj = cls(**v)
        if index is None:
            items.append(obj)
        else:
            items[index] = obj
        self.services.repo.save_airport(a)
        self.refresh()

    def _add_runway(self) -> None:
        self._edit_child("runway", None)

    def _edit_runway(self) -> None:
        r = self.rw_table.currentRow()
        if r >= 0:
            self._edit_child("runway", r)

    def _delete_runway(self) -> None:
        a, r = self._current_airport(), self.rw_table.currentRow()
        if a and 0 <= r < len(a.runways):
            del a.runways[r]
            self.services.repo.save_airport(a)
            self.refresh()

    def _add_approach(self) -> None:
        self._edit_child("approach", None)

    def _edit_approach(self) -> None:
        r = self.appr_table.currentRow()
        if r >= 0:
            self._edit_child("approach", r)

    def _delete_approach(self) -> None:
        a, r = self._current_airport(), self.appr_table.currentRow()
        if a and 0 <= r < len(a.approaches):
            del a.approaches[r]
            self.services.repo.save_airport(a)
            self.refresh()

    # ------------------------------------------------------------------ aircraft

    def _current_aircraft(self) -> Optional[AircraftType]:
        r = self.ac_table.currentRow()
        return self.aircraft[r] if 0 <= r < len(self.aircraft) else None

    def _add_aircraft(self) -> None:
        d = FormDialog("Add aircraft type", AIRCRAFT_FIELDS, {}, self,
                       note="Limits must come from the AFM / OM-B for the specific type and configuration.")
        if d.exec():
            v = d.result_values
            v["code"] = v["code"].upper()
            self.services.repo.save_aircraft(AircraftType(**v))
            self.refresh()

    def _edit_aircraft(self) -> None:
        a = self._current_aircraft()
        if not a:
            return
        d = FormDialog(f"Edit aircraft type {a.code}", AIRCRAFT_FIELDS, asdict(a), self)
        if d.exec():
            v = d.result_values
            v["code"] = a.code
            self.services.repo.save_aircraft(AircraftType(**v))
            self.refresh()

    def _delete_aircraft(self) -> None:
        a = self._current_aircraft()
        if a and QMessageBox.question(self, "Delete", f"Delete aircraft type {a.code}?") \
                == QMessageBox.StandardButton.Yes:
            self.services.repo.delete_aircraft(a.code)
            self.refresh()
