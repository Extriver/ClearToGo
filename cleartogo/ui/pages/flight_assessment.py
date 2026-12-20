"""Flight input and airport assessment screen."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, Qt, QTime
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import Status, combine_status
from ...core.models import AirportDataInput, Flight, FlightAssessment
from ...data.demo import DEMO_SOURCE, demo_scenario
from ...engine import assess_flight
from ...palette import c as pal
from ...palette import resolve
from ...reports import render_html
from ..theme import status_color
from ..widgets import FormScrollArea, StatusBadge, hbox, page_header

UTC = timezone.utc
MANUAL_SOURCE = "Manual entry (dispatcher)"


def _to_qdt(d: datetime) -> QDateTime:
    return QDateTime(QDate(d.year, d.month, d.day), QTime(d.hour, d.minute))


def hhmm_after(text: str, ref: datetime) -> Optional[datetime]:
    t = text.strip().replace(":", "")
    if len(t) != 4 or not t.isdigit() or int(t[:2]) > 23 or int(t[2:]) > 59:
        return None
    d = ref.replace(hour=int(t[:2]), minute=int(t[2:]), second=0, microsecond=0)
    return d if d >= ref else d + timedelta(days=1)


EDTO_COLS = [
    ("ICAO", "EDTO en-route alternate (ICAO)."),
    ("From", "Start of the WX window, HHMM UTC (from the CFP)."),
    ("To", "End of the WX window, HHMM UTC."),
    ("APCH", "Planned approach: a saved approach from the Approach Minima Database (CAT C minima, OM-A 10.5.1.7.2) "
             "or 'Manual' + OM-A category. CAT I / II / III: DH + 200 ft, visibility + 800 m. NPA or circling: "
             "MDH + 400 ft, visibility + 1500 m. Circling: the OM-A circling policy first (rule OMA-10.1.5.2.1-01), "
             "then + 400 ft / + 1500 m."),
    ("RWY", "Runway of the planned approach."),
    ("DH/MDH", "Published DH (precision) or MDH (non-precision / circling), ft."),
    ("Vis/RVR", "Published minimum: '800' = VIS m, '1/2SM' = VIS SM, 'RVR 550' = RVR m, 'RVR 1800FT' = RVR ft."),
    ("EDTO", "Calculated EDTO dispatch weather minima (ceiling ft / visibility or RVR m) = published minima + "
             "OM-A 10.5.1.7.2 increment."),
]
C_ICAO, C_FROM, C_TO, C_APP, C_RWY, C_DH, C_VIS, C_MIN = range(len(EDTO_COLS))


def _from_qdt(q: QDateTime) -> datetime:
    d, t = q.date(), q.time()
    return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=UTC)


class FlightAssessmentPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.data: dict[str, dict[str, str]] = {}
        self.entered_at: dict[str, datetime] = {}
        self.demo_icaos: set[str] = set()
        self.current_icao: Optional[str] = None
        self.last_assessment: Optional[FlightAssessment] = None
        self.last_html = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(page_header("Flight Assessment",
                                   "Enter flight details and operational data, then run the assessment. "
                                   "All times are UTC."))
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, 1)

        # ------------------------------------------------------------ left: input form
        form_host = QWidget()
        fl = QVBoxLayout(form_host)
        fl.setContentsMargins(0, 0, 6, 0)

        g = QGroupBox("Flight")
        f = QFormLayout(g)
        self.flight_no = QLineEdit()
        self.flight_no.setPlaceholderText("e.g. XY123")
        self.flight_date = QDateEdit()
        self.flight_date.setDisplayFormat("dd MMM yyyy")
        self.flight_date.setCalendarPopup(True)
        self.aircraft = QComboBox()
        self.aircraft.setEditable(True)
        self.registration = QLineEdit()
        self.std = QDateTimeEdit()
        self.sta = QDateTimeEdit()
        self.etd = QDateTimeEdit()
        self.eta = QDateTimeEdit()
        for w in (self.std, self.sta, self.etd, self.eta):
            w.setDisplayFormat("dd MMM yyyy  HH:mm 'UTC'")
            w.setCalendarPopup(True)
        self.use_est = QCheckBox("ETD / ETA known (take over STD / STA)")
        self.use_est.setToolTip("When ticked, ETD/ETA are used for the assessment instead of STD/STA.")
        self.etd.setEnabled(False)
        self.eta.setEnabled(False)
        self.use_est.toggled.connect(self._toggle_estimates)
        self.std.dateTimeChanged.connect(self._schedule_changed)
        self.sta.dateTimeChanged.connect(self._schedule_changed)
        self.etd.dateTimeChanged.connect(lambda _: self._times_changed())
        self.eta.dateTimeChanged.connect(lambda _: self._times_changed())
        f.addRow("Flight number *", self.flight_no)
        f.addRow("Date (UTC)", self.flight_date)
        f.addRow("Aircraft type *", self.aircraft)
        f.addRow("Registration", self.registration)
        f.addRow("STD *", self.std)
        f.addRow("STA *", self.sta)
        f.addRow("", self.use_est)
        f.addRow("ETD", self.etd)
        f.addRow("ETA", self.eta)
        fl.addWidget(g)

        g = QGroupBox("Airports")
        f = QFormLayout(g)
        self.dep = self._airport_combo()
        self.dest = self._airport_combo()
        self.alt_combo = self._airport_combo()
        self.alt_list = QListWidget()
        self.alt_list.setToolTip("Validity of each destination alternate = destination arrival (ETA, or STA when no "
                                 "ETA is entered) -1 h to +1 h (OM-A 10.1.5.1.2). Filled automatically.")
        self.alt_list.setMaximumHeight(70)
        add_alt = QPushButton("Add")
        add_alt.clicked.connect(self._add_alternate)
        rem_alt = QPushButton("Remove")
        rem_alt.clicked.connect(self._remove_alternate)
        f.addRow("Departure *", self.dep)
        f.addRow("Destination *", self.dest)
        alt_box = QVBoxLayout()
        alt_row = QHBoxLayout()
        alt_row.addWidget(self.alt_combo, 1)
        alt_row.addWidget(add_alt)
        alt_row.addWidget(rem_alt)
        alt_box.addLayout(alt_row)
        f.addRow("Dest. alternate", alt_box)
        f.addRow("", self.alt_list)
        self.toalt = self._airport_combo()
        self.toalt_time = QSpinBox()
        self.toalt_time.setRange(0, 180)
        self.toalt_time.setSuffix(" min")
        self.toalt_time.setSpecialValueText("time?")
        self.toalt_time.setToolTip("Flight time to the take-off alternate at single-engine cruise speed "
                                   "(max 60 min, OM-A 10.1.5.1.1).")
        to_row = QHBoxLayout()
        to_row.addWidget(self.toalt, 1)
        to_row.addWidget(self.toalt_time)
        f.addRow("T/O alternate", to_row)
        for c in (self.dep, self.dest, self.toalt):
            c.currentTextChanged.connect(lambda _: self._refresh_data_airports())
        fl.addWidget(g)

        g = QGroupBox("Crew / EDTO")
        f = QFormLayout(g)
        self.cmd_name = QLineEdit()
        self.cmd_name.setPlaceholderText("Name or crew ID")
        self.cmd_cat = QComboBox()
        self.cmd_cat.addItems(["", "EXPERIENCED", "INEXPERIENCED"])
        self.cmd_cat.setToolTip("OM-A 6.1.4: a captain is inexperienced until 100 hrs as captain on type after the "
                                "final line check. Inexperienced captains have increased minima, 25 kt crosswind "
                                "and no CAT II/III (OM-A 10.1.5.2.10).")
        self.cat23 = QCheckBox("Crew CAT II/III qualified")
        self.cat23.setToolTip("Required before CAT II/III minima or alternate credit are used (OM-A 10.1.5.4).")
        self.narrow = QCheckBox("Captain narrow-runway trained")
        self.narrow.setToolTip("OM-A 10.3.18.3.4.5: narrow runway (30-45 m) crosswind 25 kt dry / 20 kt wet if "
                               "trained, otherwise 15 kt.")
        self.edto = QCheckBox("EDTO flight")
        self.edto_time = QSpinBox()
        self.edto_time.setRange(0, 400)
        self.edto_time.setSuffix(" min")
        self.edto_time.setSpecialValueText("max diversion?")
        self.edto_time.setToolTip("Planned maximum diversion time on the route (CFP). Approved maximum: 120 min, 180 min "
                                  "for the aircraft of rule OPR-EDTO180-001 (Ops Specs 2.3.1; operator 2026-12-06).")
        self.edto_alt = self._airport_combo()
        add_e = QPushButton("Add")
        add_e.clicked.connect(self._add_edto_alt)
        rem_e = QPushButton("Remove")
        rem_e.setToolTip("Remove the selected EDTO alternate(s).")
        rem_e.clicked.connect(self._remove_edto_alt)
        self.edto_table = QTableWidget(0, len(EDTO_COLS))
        self.edto_table.setHorizontalHeaderLabels([c[0] for c in EDTO_COLS])
        for i, (_, tip) in enumerate(EDTO_COLS):
            self.edto_table.horizontalHeaderItem(i).setToolTip(tip)
        hh = self.edto_table.horizontalHeader()
        hh.setMinimumSectionSize(30)
        for i, w in enumerate((42, 40, 40, 86, 44, 64, 74)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
            self.edto_table.setColumnWidth(i, w)
        hh.setSectionResizeMode(len(EDTO_COLS) - 1, QHeaderView.ResizeMode.Stretch)
        self.edto_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.edto_table.verticalHeader().setVisible(False)
        self.edto_table.setMinimumHeight(90)
        self.edto_table.setMaximumHeight(170)
        self.edto_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.edto_table.itemChanged.connect(self._edto_cell_changed)
        self.edto_box = QWidget()
        eb = QVBoxLayout(self.edto_box)
        eb.setContentsMargins(0, 0, 0, 0)
        self.edto_early = QLineEdit()
        self.edto_late = QLineEdit()
        for w, name in ((self.edto_early, "Start"), (self.edto_late, "End")):
            w.setPlaceholderText("HHMM")
            w.setMaxLength(4)
            w.setMaximumWidth(60)
            w.setToolTip(f"{name} of the WX window for this EDTO alternate, UTC. The TAF is checked against the "
                         "EDTO dispatch minima over exactly this window (OM-A 10.5.1.7).")
        er = QHBoxLayout()
        er.addWidget(QLabel("Alternate"))
        er.addWidget(self.edto_alt, 1)
        er.addWidget(QLabel("WX"))
        er.addWidget(self.edto_early)
        er.addWidget(QLabel("-"))
        er.addWidget(self.edto_late)
        er.addWidget(add_e)
        er.addWidget(rem_e)
        eb.addLayout(er)
        hint = QLabel("Choose a saved approach (Approach Minima Database) or 'Manual' and type DH/MDH and "
                      "Vis/RVR - the EDTO minima (OM-A 10.5.1.7.2) are calculated automatically.")
        hint.setWordWrap(True)
        hint.setObjectName("Muted")
        eb.addWidget(hint)
        eb.addWidget(self.edto_table)
        self.edto_info = QTextBrowser()
        self.edto_info.setFixedHeight(118)
        self.edto_info.setPlaceholderText("Select an EDTO alternate to see its airport data, approaches and minima.")
        eb.addWidget(self.edto_info)
        self.edto_table.itemSelectionChanged.connect(self._edto_show_info)
        self.edto_time.setEnabled(False)
        self.edto_box.setEnabled(False)
        self.edto.toggled.connect(self.edto_time.setEnabled)
        self.edto.toggled.connect(self.edto_box.setEnabled)
        self.edto.toggled.connect(lambda _: self._refresh_data_airports())
        self.remarks = QLineEdit()
        f.addRow("Commander", self.cmd_name)
        f.addRow("Experience category *", self.cmd_cat)
        f.addRow("", self.cat23)
        f.addRow("", self.narrow)
        f.addRow(self.edto, self.edto_time)
        f.addRow(self.edto_box)
        f.addRow("Remarks", self.remarks)
        fl.addWidget(g)

        g = QGroupBox("Fuel - OFP figures (kg)")
        fg = QGridLayout(g)
        self.fuel_fields: dict[str, QSpinBox] = {}
        rows = [("block", "Block", "Block fuel"), ("taxi", "Taxi", "Taxi fuel"), ("trip", "Trip", "Trip fuel"),
                ("contingency", "Cont.", "Contingency fuel"), ("alternate", "Altn", "Alternate fuel"),
                ("final_reserve", "Final res.", "Final reserve fuel"), ("additional", "Addl", "Additional fuel"),
                ("extra", "Extra", "Extra fuel"), ("holding_ff", "Hold FF", "Holding fuel flow kg/h at 1500 ft"),
                ("cruise_ff", "Cruise FF", "Normal cruise fuel flow kg/h (isolated destination)")]
        for i, (key, short, long_) in enumerate(rows):
            sp = QSpinBox()
            sp.setRange(0, 250000)
            sp.setSingleStep(100)
            sp.setSpecialValueText("-")
            sp.setToolTip(f"{long_} from the OFP. '-' = not entered.")
            self.fuel_fields[key] = sp
            lbl = QLabel(short)
            lbl.setToolTip(long_)
            fg.addWidget(lbl, i // 2, (i % 2) * 2)
            fg.addWidget(sp, i // 2, (i % 2) * 2 + 1)
        self.tankering = QCheckBox("Fuel tankering (Management decision)")
        fg.addWidget(self.tankering, len(rows) // 2, 0, 1, 4)
        fl.addWidget(g)

        g = QGroupBox("Operational data - METAR / TAF / NOTAM")
        v = QVBoxLayout(g)
        self.data_airport = QComboBox()
        self.data_airport.currentTextChanged.connect(self._switch_data_airport)
        self.data_source_lbl = QLabel("")
        self.data_source_lbl.setObjectName("Muted")
        self.btn_minima = QPushButton("Runways && minima…")
        self.btn_minima.setToolTip("Enter / edit runways and approach minima for the selected airport (saved for "
                                   "later flights).")
        self.btn_minima.clicked.connect(self._edit_airport_data)
        self.btn_brief = QPushButton("Paste briefing…")
        self.btn_brief.setObjectName("Primary")
        self.btn_brief.setToolTip("Paste METARs, TAFs and NOTAMs for the whole flight at once - they are sorted to "
                                  "the flight airports automatically.")
        self.btn_brief.clicked.connect(self._paste_briefing)
        v.addLayout(hbox(self.btn_brief, None))
        v.addLayout(hbox(QLabel("Airport:"), self.data_airport, self.btn_minima, None))
        self.data_source_lbl.setWordWrap(True)
        v.addWidget(self.data_source_lbl)
        self.metar_edit = self._data_edit("Paste METAR (one report)", 52)
        self.taf_edit = self._data_edit("Paste TAF (TAFs for several airports can be pasted here - they are sorted "
                                        "to their airports when the assessment runs)", 80)
        self.notam_edit = self._data_edit("Paste NOTAMs (ICAO format, separated by blank lines). "
                                          "Type NIL if checked and none exist.", 120)
        for label, edit, key in (("METAR", self.metar_edit, "metar"), ("TAF", self.taf_edit, "taf"),
                                 ("NOTAM", self.notam_edit, "notam")):
            imp = QPushButton("Import…")
            imp.setFixedWidth(80)
            imp.clicked.connect(lambda _=False, e=edit: self._import_into(e))
            lbl = QLabel(label)
            lbl.setStyleSheet("font-weight:600;")
            v.addLayout(hbox(lbl, None, imp))
            v.addWidget(edit)
        fl.addWidget(g)

        self.btn_demo = QPushButton("Load demo scenario")
        self.btn_demo.setToolTip("Loads a FICTIONAL demonstration flight with generated weather and NOTAMs.")
        self.btn_demo.clicked.connect(self.load_demo)
        self.btn_clear = QPushButton("Clear")
        self.btn_clear.clicked.connect(self.clear)
        self.btn_run = QPushButton("Run assessment")
        self.btn_run.setObjectName("Primary")
        self.btn_run.clicked.connect(self.run_assessment)
        fl.addLayout(hbox(self.btn_demo, self.btn_clear, None, self.btn_run))
        fl.addStretch(1)

        scroll = FormScrollArea()
        scroll.setWidget(form_host)
        split.addWidget(scroll)
        split.setCollapsible(0, False)

        # ------------------------------------------------------------ right: results
        res = QWidget()
        rl = QVBoxLayout(res)
        rl.setContentsMargins(6, 0, 0, 0)
        self.overall_badge = StatusBadge("—")
        self.impl_badge = StatusBadge("—")
        self.result_title = QLabel("No assessment run yet")
        self.result_title.setStyleSheet("font-size:12pt; font-weight:600;")
        self.btn_export = QPushButton("Export report…")
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self.export_report)
        self.result_title.setWordWrap(True)
        rl.addLayout(hbox(self.result_title, None, self.btn_export))
        rl.addLayout(hbox(QLabel("Overall"), self.overall_badge, QLabel("Implemented checks"), self.impl_badge, None))
        vsplit = QSplitter(Qt.Orientation.Vertical)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Item", "Status", "Summary"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(lambda url: self.browser.scrollToAnchor(url.fragment()))
        vsplit.addWidget(self.tree)
        vsplit.addWidget(self.browser)
        vsplit.setSizes([330, 520])
        rl.addWidget(vsplit, 1)
        split.addWidget(res)
        split.setSizes([520, 1000])

        self._init_defaults()

    # ---------------------------------------------------------------- helpers

    def _airport_combo(self) -> QComboBox:
        c = QComboBox()
        c.setEditable(True)
        c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        c.lineEdit().textEdited.connect(lambda t, cb=c: cb.lineEdit().setText(t.upper()))
        return c

    def _data_edit(self, placeholder: str, height: int) -> QPlainTextEdit:
        e = QPlainTextEdit()
        e.setPlaceholderText(placeholder)
        e.setMinimumHeight(height)
        e.textChanged.connect(self._data_changed)
        return e

    def _init_defaults(self) -> None:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        self.use_est.setChecked(False)
        self.std.setDateTime(_to_qdt(now + timedelta(hours=1)))
        self.sta.setDateTime(_to_qdt(now + timedelta(hours=4)))
        self.refresh()

    def refresh(self) -> None:
        codes = self.services.repo.airport_codes()
        for c in (self.dep, self.dest, self.alt_combo, self.toalt, self.edto_alt):
            cur = c.currentText()
            c.blockSignals(True)
            c.clear()
            c.addItems([""] + codes)
            c.setCurrentText(cur)
            c.blockSignals(False)
        cur = self.aircraft.currentText()
        self.aircraft.clear()
        self.aircraft.addItems([""] + [a.code for a in self.services.repo.list_aircraft()])
        self.aircraft.setCurrentText(cur)

    # ---------------------------------------------------------------- schedule / estimates

    def _effective_times(self) -> tuple[datetime, datetime, str]:
        """(departure, arrival, basis): ETD/ETA when entered, otherwise STD/STA."""
        if self.use_est.isChecked():
            return _from_qdt(self.etd.dateTime()), _from_qdt(self.eta.dateTime()), "ETD/ETA"
        return _from_qdt(self.std.dateTime()), _from_qdt(self.sta.dateTime()), "STD/STA"

    def _toggle_estimates(self, on: bool) -> None:
        self.etd.setEnabled(on)
        self.eta.setEnabled(on)
        if not on:
            self._schedule_changed()
        self._times_changed()

    def _schedule_changed(self, *_args) -> None:
        self.flight_date.setDate(self.std.date())
        if not self.use_est.isChecked():  # estimates mirror the schedule until entered
            for src, dst in ((self.std, self.etd), (self.sta, self.eta)):
                dst.blockSignals(True)
                dst.setDateTime(src.dateTime())
                dst.blockSignals(False)
        self._times_changed()

    def _times_changed(self) -> None:
        """Destination-alternate windows follow the effective arrival time - refresh their labels."""
        if not hasattr(self, "alt_list"):
            return
        for i in range(self.alt_list.count()):
            it = self.alt_list.item(i)
            it.setText(self._alt_label(it.data(Qt.ItemDataRole.UserRole)))

    def _alt_label(self, code: str) -> str:
        _, arr, basis = self._effective_times()
        name = "ETA" if basis == "ETD/ETA" else "STA"
        return (f"{code}   validity {arr - timedelta(hours=1):%H%M}Z - {arr + timedelta(hours=1):%H%M}Z  "
                f"({name} {arr:%H%M}Z ±1 h)")

    @staticmethod
    def _hhmm_edit(tip: str) -> QLineEdit:
        w = QLineEdit()
        w.setPlaceholderText("HHMM")
        w.setMaxLength(4)
        w.setMaximumWidth(60)
        w.setToolTip(tip + " Period = earliest ETA - 1 h to latest ETA + 1 h.")
        return w

    def _read_eta_window(self, early: QLineEdit, late: QLineEdit, title: str, start_name: str = "start",
                         end_name: str = "end") -> tuple[bool, Optional[list[int]]]:
        """Read a start/end time pair (HHMM UTC) -> (ok, [min after departure, min after departure] or None)."""
        e_txt, l_txt = early.text().strip(), late.text().strip()
        if not e_txt and not l_txt:
            return True, None
        etd = self._effective_times()[0]
        e, l = hhmm_after(e_txt, etd), hhmm_after(l_txt, etd)
        if e is None or l is None:
            QMessageBox.warning(self, title, f"Enter both {start_name} and {end_name} as HHMM (UTC).")
            return False, None
        if l <= e:
            QMessageBox.warning(self, title, f"The {end_name} must be after the {start_name}.")
            return False, None
        return True, [int((e - etd).total_seconds() // 60), int((l - etd).total_seconds() // 60)]

    def _window_label(self, code: str, win: Optional[list[int]]) -> str:
        if not win:
            return f"{code}   (WX window not entered)"
        etd = self._effective_times()[0]
        e, l = etd + timedelta(minutes=win[0]), etd + timedelta(minutes=win[1])
        return f"{code}   WX window {e:%H%M}Z - {l:%H%M}Z"

    def _alternates(self) -> list[tuple[str, Optional[list[int]]]]:
        """(ICAO, ETA window or None) for each destination alternate in the list."""
        out = []
        for i in range(self.alt_list.count()):
            it = self.alt_list.item(i)
            out.append((it.data(Qt.ItemDataRole.UserRole), it.data(Qt.ItemDataRole.UserRole + 1)))
        return out

    def _add_alt_item(self, code: str, win: Optional[list[int]] = None) -> None:
        it = QListWidgetItem(self._alt_label(code) if not win else self._window_label(code, win))
        it.setData(Qt.ItemDataRole.UserRole, code)
        it.setData(Qt.ItemDataRole.UserRole + 1, win)
        self.alt_list.addItem(it)

    # ------------------------------------------------------------------ EDTO alternates table
    def _edto_cell(self, row: int, col: int) -> str:
        it = self.edto_table.item(row, col)
        return it.text().strip() if it else ""

    def _edto_window(self, row: int) -> Optional[list[int]]:
        """WX window of a row as minutes after the effective departure (None if not entered / invalid)."""
        etd = self._effective_times()[0]
        e = hhmm_after(self._edto_cell(row, C_FROM), etd)
        l = hhmm_after(self._edto_cell(row, C_TO), e) if e else None
        if not e or not l or l <= e:
            return None
        return [int((e - etd).total_seconds() // 60), int((l - etd).total_seconds() // 60)]

    def _edto_airport(self, code: str):
        cache = self.__dict__.setdefault("_edto_ap_cache", {})
        if code not in cache:
            a = self.services.repo.get_airport(code)
            cache[code] = a if a and not a.reference_stub else None
        return cache[code]

    def _edto_selection(self, row: int) -> tuple[str, object]:
        """('chart', ApproachChart) or ('manual', OM-A category) for the APCH cell of a row."""
        combo = self.edto_table.cellWidget(row, C_APP)
        data = str(combo.currentData() or "") if combo else ""
        kind, _, val = data.partition(":")
        if kind == "chart":
            ap = self._edto_airport(self._edto_cell(row, C_ICAO))
            chart = next((c for c in (ap.charts if ap else []) if str(c.id) == val), None)
            if chart:
                return "chart", chart
        return "manual", (val if kind == "manual" and val else "CAT I")

    def _edto_row_minima(self, row: int) -> Optional[dict]:
        """Planned approach of a row as published minima (snapshot stored with the flight), or None."""
        from ...core.units import parse_entry
        from ...engine.charts import chart_height
        kind, sel = self._edto_selection(row)
        if kind == "chart":
            m = sel.minima_for("C")
            if m is None:
                return None
            ap = self._edto_airport(self._edto_cell(row, C_ICAO))
            h, how = chart_height(sel, m, ap.elevation_ft if ap else None)
            vis = m.visibility() or m.rvr()
            if h is None or vis is None:
                return None
            src = ", ".join(x for x in (f"Jeppesen {sel.chart_ref}" if sel.chart_ref else "Jeppesen", sel.chart_date,
                                        "CAT C", how,
                                        f"verified {sel.last_verified}" if sel.last_verified else "NOT VERIFIED") if x)
            return {"approach": sel.oma_category, "runway": sel.runway, "min_ft": h, "vis_m": vis.metres,
                    "vis_kind": vis.kind, "vis_text": vis.original, "lighting_class": sel.lighting_class,
                    "approach_type": sel.approach_type, "label": f"{sel.label} (CAT C)", "source": src,
                    "chart_id": sel.id, "approach_lighting": sel.approach_lighting, "faf_mm": sel.faf_mm}
        dh = self._edto_cell(row, C_DH)
        ap = self._edto_airport(self._edto_cell(row, C_ICAO))
        vis = parse_entry(self._edto_cell(row, C_VIS), *(ap.unit_defaults if ap else ("M", "M")))
        if not dh.isdigit() or vis is None:
            return None
        return {"approach": sel, "runway": self._edto_cell(row, C_RWY).upper(), "min_ft": int(dh),
                "vis_m": vis.metres, "vis_kind": vis.kind, "vis_text": vis.original, "lighting_class": "",
                "source": "entered manually on the EDTO row"}

    def _edto_minima(self) -> dict[str, dict]:
        out = {}
        for r in range(self.edto_table.rowCount()):
            m = self._edto_row_minima(r)
            if m:
                out[self._edto_cell(r, C_ICAO)] = m
        return out

    def _edto_alternates(self) -> list[tuple[str, Optional[list[int]]]]:
        return [(self._edto_cell(r, C_ICAO), self._edto_window(r)) for r in range(self.edto_table.rowCount())]

    def _edto_rules(self):
        if getattr(self, "_rules_cache", None) is None:
            self._rules_cache = self.services.repo.load_ruleset()
        return self._rules_cache

    def _edto_planning(self, m: dict) -> tuple[Optional[tuple[int, int, str]], str]:
        """EDTO dispatch minima for a planned approach (after the OM-A lowest minima, before NOTAM equipment
        penalties) + the forecast visibility needed if the minimum is an RVR. An OM-A value left empty in the rules:
        no minima, the reason shown."""
        from ...rules.rule import MissingRuleValue
        try:
            return self._edto_planning_calc(m)
        except MissingRuleValue as exc:
            return None, str(exc)

    def _edto_planning_calc(self, m: dict) -> tuple[Optional[tuple[int, int, str]], str]:
        from ...core.models import Approach
        from ...engine.landing_minima import compute_landing_minima
        from ...engine.minima import conversion_factor, edto_dispatch_minima
        ap = Approach(m.get("runway", ""), m.get("approach_type") or "", m.get("label") or "planned", m["min_ft"],
                      m["vis_m"], [], m["approach"] in ("CAT I", "CAT II", "CAT III"), m["approach"],
                      vis_kind=m.get("vis_kind", "VIS"), approach_lighting=m.get("approach_lighting", ""),
                      faf_mm=bool(m.get("faf_mm")))
        lm = compute_landing_minima(ap, "C", {}, self._edto_rules())
        h, v = lm.approach.minimum_height_ft, lm.approach.minimum_visibility_m
        r = edto_dispatch_minima(m["approach"], h, v, self._edto_rules())
        if r and (h, v) != (m["min_ft"], m["vis_m"]):
            r = (r[0], r[1], r[2] + f"; OM-A lowest minima applied first: {h} ft / {v} m")
        if not r or m.get("vis_kind") != "RVR":
            return r, ""
        f, note = conversion_factor(self._edto_rules(), m["approach"], m.get("lighting_class", ""))
        if f is None:
            return r, f"RVR {r[1]} m required - {note}"
        return r, f"RVR {r[1]} m = TAF visibility >= {-(-r[1] // f):.0f} m ({note})"

    def _update_edto_row(self, row: int) -> None:
        """Fill / lock the cells for a saved approach, recalculate the EDTO column and mark invalid cells."""
        from ...core.units import parse_entry
        from ...engine.charts import chart_height
        self.edto_table.blockSignals(True)
        kind, sel = self._edto_selection(row)
        editable = kind == "manual"
        if kind == "chart":
            m = sel.minima_for("C")
            ap = self._edto_airport(self._edto_cell(row, C_ICAO))
            h = chart_height(sel, m, ap.elevation_ft if ap else None)[0] if m else None
            vis = (m.visibility() or m.rvr()) if m else None
            for col, val in ((C_RWY, sel.runway), (C_DH, "" if h is None else str(h)),
                             (C_VIS, vis.original if vis else "")):
                self.edto_table.item(row, col).setText(val)
        for col in (C_RWY, C_DH, C_VIS):
            it = self.edto_table.item(row, col)
            flags = it.flags() | Qt.ItemFlag.ItemIsEditable if editable else it.flags() & ~Qt.ItemFlag.ItemIsEditable
            it.setFlags(flags)
            it.setForeground(QColor(pal("text") if editable else pal("info")))
        ap = self._edto_airport(self._edto_cell(row, C_ICAO))
        vu, ru = ap.unit_defaults if ap else ("M", "M")
        win_ok = bool(self._edto_window(row)) or not (self._edto_cell(row, C_FROM) or self._edto_cell(row, C_TO))
        dh_t, vis_t = self._edto_cell(row, C_DH), self._edto_cell(row, C_VIS)
        checks = ((C_FROM, win_ok), (C_TO, win_ok), (C_DH, dh_t.isdigit() or not dh_t),
                  (C_VIS, parse_entry(vis_t, vu, ru) is not None or not vis_t))
        for col, ok in checks:
            it = self.edto_table.item(row, col)
            if it:
                it.setBackground(QColor(pal("invalid_bg")) if not ok else QColor(0, 0, 0, 0))
        m = self._edto_row_minima(row)
        if m:
            r, conv = self._edto_planning(m)
            text = f"{r[0]}/{'R' if m['vis_kind'] == 'RVR' else ''}{r[1]}" if r else "-"
            tip = (f"EDTO dispatch minima: ceiling >= {r[0]} ft, {'RVR' if m['vis_kind'] == 'RVR' else 'visibility'} "
                   f">= {r[1]} m ({r[2]}, OM-A 10.5.1.7.2). Published: {m['vis_text']}." + (f" {conv}." if conv else "")
                   if r else conv)  # no minima: the reason (e.g. an OM-A value empty in the rules)
            if m["approach"] in ("CAT II", "CAT III"):
                text += " (LVO!)"
                tip += " Requires LVO approval for the aircraft (Ops Specs) and crew qualification."
        elif kind == "chart":
            text, tip = "no CAT C", f"{sel.label}: CAT C minima incomplete in the Approach Minima Database."
        elif dh_t or vis_t:
            text, tip = "DH + vis?", "Enter DH/MDH (ft) and Vis/RVR (e.g. 800, 1/2SM, RVR 550, RVR 1800FT)."
        else:
            text, tip = "-", "Choose a saved approach or enter the minima (otherwise airport database minima are used)."
        out = self.edto_table.item(row, C_MIN)
        out.setText(text)
        out.setToolTip(tip)
        self.edto_table.blockSignals(False)
        if self.edto_table.currentRow() == row:
            self._edto_show_info()

    def _edto_show_info(self) -> None:
        """Details of the selected EDTO alternate: airport, region / units, saved approaches, minima."""
        from html import escape
        row = self.edto_table.currentRow()
        if row < 0 or row >= self.edto_table.rowCount():
            self.edto_info.clear()
            return
        code = self._edto_cell(row, C_ICAO)
        ap = self._edto_airport(code)
        lines = []
        if ap is None:
            lines.append(f"<b>{escape(code)}</b> - not in the Approach Minima Database: enter the minima manually "
                         "(or add the airport under <i>Approach Minima</i>).")
        else:
            conv = " / ".join(x for x in (f"VIS {ap.vis_unit_default}" if ap.vis_unit_default else "",
                                          f"RVR {ap.rvr_unit_default}" if ap.rvr_unit_default else "") if x)
            lines.append(f"<b>{escape(code)}</b> {escape(ap.name)} &middot; {escape(ap.country or '-')} &middot; "
                         f"Region: {escape(ap.ops_region.title() or '-')} &middot; Units: {escape(conv or '-')}")
            charts = ", ".join(f"{escape(c.label)} ({escape(c.oma_category)})"
                               + (" <span style='color:var(--cond)'>[verify]</span>" if c.verification_due else "")
                               for c in ap.charts)
            lines.append("Approaches: " + (charts or "none saved"))
        kind, sel = self._edto_selection(row)
        if kind == "chart":
            m = sel.minima_for("C")
            if m:
                pub = ", ".join(x for x in (f"DA {m.da_ft} ft" if m.da_ft is not None else "",
                                            f"DH {m.dh_ft} ft" if m.dh_ft is not None else "",
                                            f"MDA {m.mda_ft} ft" if m.mda_ft is not None else "",
                                            f"MDH {m.mdh_ft} ft" if m.mdh_ft is not None else "",
                                            m.visibility().original if m.visibility() else "",
                                            m.rvr().original if m.rvr() else "") if x)
                lines.append(f"Selected: <b>{escape(sel.label)}</b> - published CAT C: {escape(pub)} "
                             f"(chart {escape(sel.chart_ref or '-')}, {escape(sel.chart_date or 'no date')}, "
                             f"verified {sel.last_verified or 'NEVER'})")
            else:
                lines.append(f"Selected: <b>{escape(sel.label)}</b> - no CAT C minima saved.")
        m = self._edto_row_minima(row)
        if m:
            r, conv = self._edto_planning(m)
            if r:
                kind_txt = "RVR" if m["vis_kind"] == "RVR" else "visibility"
                lines.append(f"EDTO planning minima (OM-A 10.5.1.7.2): <b>ceiling &ge; {r[0]} ft, {kind_txt} &ge; "
                             f"{r[1]} m</b> ({escape(r[2])})" + (f"<br>{escape(conv)}" if conv else ""))
            elif conv:
                lines.append(f"EDTO planning minima: {escape(conv)}")
        self.edto_info.setHtml(resolve("<br>".join(lines)))

    def _edto_cell_changed(self, item: QTableWidgetItem) -> None:
        self._update_edto_row(item.row())

    def _edto_widget_row(self, w) -> int:
        for r in range(self.edto_table.rowCount()):
            if self.edto_table.cellWidget(r, C_APP) is w:
                return r
        return 0

    def _add_edto_row(self, code: str, start: str = "", end: str = "", minima: Optional[dict] = None) -> None:
        from ...engine.minima import EDTO_APPROACH_TYPES
        r = self.edto_table.rowCount()
        self.edto_table.blockSignals(True)
        self.edto_table.insertRow(r)
        values = {C_ICAO: code, C_FROM: start, C_TO: end}
        if minima and not minima.get("chart_id"):
            values.update({C_RWY: minima.get("runway", ""), C_DH: str(minima["min_ft"]),
                           C_VIS: minima.get("vis_text") or str(minima["vis_m"])})
        for c in range(len(EDTO_COLS)):
            if c == C_APP:
                continue
            it = QTableWidgetItem(values.get(c, ""))
            if c in (C_ICAO, C_MIN):
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.edto_table.setItem(r, c, it)
        combo = QComboBox()
        ap = self._edto_airport(code.upper())
        for ch in (ap.charts if ap else []):
            combo.addItem(ch.label + (" !" if ch.verification_due else ""), f"chart:{ch.id}")
        for cat in EDTO_APPROACH_TYPES:
            combo.addItem(f"Manual {cat}", f"manual:{cat}")
        combo.view().setMinimumWidth(220)
        combo.setToolTip(EDTO_COLS[C_APP][1])
        if minima:
            want = f"chart:{minima['chart_id']}" if minima.get("chart_id") else f"manual:{minima.get('approach')}"
            idx = combo.findData(want)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        elif ap and ap.charts:
            combo.setCurrentIndex(0)  # first saved approach
        else:
            combo.setCurrentIndex(combo.findData("manual:CAT I"))
        combo.currentIndexChanged.connect(lambda _i, w=combo: self._update_edto_row(self._edto_widget_row(w)))
        self.edto_table.setCellWidget(r, C_APP, combo)
        self.edto_table.blockSignals(False)
        self._update_edto_row(r)
        self.edto_table.selectRow(r)

    def _add_edto_alt(self) -> None:
        self.__dict__.pop("_edto_ap_cache", None)  # re-read the Approach Minima Database (may have been edited)
        code = self.edto_alt.currentText().strip().upper()
        if not code or code in [c for c, _ in self._edto_alternates()]:
            return
        start, end = self.edto_early.text().strip(), self.edto_late.text().strip()
        if start or end:
            ok, _win = self._read_eta_window(self.edto_early, self.edto_late, "EDTO alternate", "WX window start",
                                             "WX window end")
            if not ok:
                return
        self._add_edto_row(code, start, end)
        self.edto_early.clear()
        self.edto_late.clear()
        self.edto_alt.setCurrentText("")
        self._refresh_data_airports()

    def _remove_edto_alt(self) -> None:
        for r in sorted({i.row() for i in self.edto_table.selectedIndexes()}, reverse=True):
            self.edto_table.removeRow(r)
        self._refresh_data_airports()

    def _airports_in_flight(self) -> list[str]:
        out = []
        edto = [c for c, _ in self._edto_alternates()] if self.edto.isChecked() else []
        for code in [self.dep.currentText(), self.dest.currentText(), self.toalt.currentText()] + \
                [c for c, _ in self._alternates()] + edto:
            code = code.strip().upper()
            if code and code not in out:
                out.append(code)
        return out

    def _refresh_data_airports(self) -> None:
        self._store_current()
        cur = self.data_airport.currentText()
        self.data_airport.blockSignals(True)
        self.data_airport.clear()
        self.data_airport.addItems(self._airports_in_flight())
        if cur in self._airports_in_flight():
            self.data_airport.setCurrentText(cur)
        self.data_airport.blockSignals(False)
        self._switch_data_airport(self.data_airport.currentText(), store=False)

    def _store_current(self) -> None:
        if self.current_icao:
            d = self.data.setdefault(self.current_icao, {})
            d.update({"metar": self.metar_edit.toPlainText(), "taf": self.taf_edit.toPlainText(),
                      "notam": self.notam_edit.toPlainText()})

    def _switch_data_airport(self, icao: str, store: bool = True) -> None:
        if store:
            self._store_current()
        self.current_icao = icao or None
        d = self.data.get(icao, {"metar": "", "taf": "", "notam": ""})
        for e, k in ((self.metar_edit, "metar"), (self.taf_edit, "taf"), (self.notam_edit, "notam")):
            e.blockSignals(True)
            e.setPlainText(d.get(k, ""))
            e.blockSignals(False)
            e.setEnabled(bool(icao))
        self._update_source_label()

    def _data_changed(self) -> None:
        if self.current_icao:
            self.entered_at[self.current_icao] = datetime.now(UTC)
            self.demo_icaos.discard(self.current_icao)
            self._update_source_label()

    def _paste_briefing(self) -> None:
        airports = self._airports_in_flight()
        if not airports:
            QMessageBox.information(self, "Paste briefing", "Enter the flight airports first.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Paste briefing - METAR / TAF / NOTAM")
        dlg.resize(900, 640)
        lay = QVBoxLayout(dlg)
        lbl = QLabel("Paste the weather and NOTAMs for this flight (any order, several airports). Flight airports: "
                     + ", ".join(airports) + ". Existing data for an airport is replaced only where the briefing "
                     "contains that report type.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        box = QPlainTextEdit()
        lay.addWidget(box, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Distribute")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not dlg.exec() or not box.toPlainText().strip():
            return
        self.apply_briefing(box.toPlainText())

    def apply_briefing(self, text: str) -> str:
        from ...parsers.briefing import split_briefing
        self._store_current()
        now = datetime.now(UTC)
        res = split_briefing(text, self._airports_in_flight(), now)
        lines = []
        for icao, parts in res.per_airport.items():
            got = [k.upper() for k in ("metar", "taf", "notam") if parts[k]]
            if not got:
                lines.append(f"{icao}: nothing found")
                continue
            d = self.data.setdefault(icao, {"metar": "", "taf": "", "notam": ""})
            for k in ("metar", "taf", "notam", "runways"):
                if parts.get(k):
                    d[k] = parts[k]
            self.entered_at[icao] = now
            self.demo_icaos.discard(icao)
            n = parts["notam"].count("\n\n") + 1 if parts["notam"] else 0
            lines.append(f"{icao}: " + ", ".join(got) + (f" ({n} NOTAM)" if n else ""))
        self.current_icao = None
        self._refresh_data_airports()
        msg = "\n".join(lines)
        if res.notes:
            msg += "\n\n" + "\n".join(res.notes)
        if res.unassigned:
            msg += "\n\nNot assigned (not a flight airport / not recognised):\n" + "\n".join(res.unassigned[:20])
        msg += ("\n\nAirports with no NOTAMs found stay EMPTY (= UNKNOWN). Type NIL in their NOTAM box only if "
                "you have checked that none exist.")
        QMessageBox.information(self, "Briefing distributed", msg)
        return msg

    def _edit_airport_data(self) -> None:
        from ..airport_editor import AirportEditorDialog
        icao = self.current_icao
        if not icao:
            QMessageBox.information(self, "Select airport", "Enter the flight airports first, then select one.")
            return
        if AirportEditorDialog(self.services, icao, self).exec():
            self.refresh()
            self._update_source_label()
            self.main.status(f"{icao} airport data saved.")

    def _airport_data_state(self, icao: str) -> str:
        a = self.services.repo.get_airport(icao)
        if a is None or a.reference_stub:
            return "no runway/minima data"
        if not a.approaches:
            return "no approach minima"
        return f"{len(a.runways)} RWY, {len(a.approaches)} approaches"

    def _update_source_label(self) -> None:
        icao = self.current_icao
        if not icao:
            self.data_source_lbl.setText("")
            return
        if icao in self.demo_icaos:
            src = "Weather/NOTAM: FICTIONAL DEMO DATA"
        elif icao in self.entered_at:
            src = f"Weather/NOTAM: manual entry {self.entered_at[icao]:%H:%MZ}"
        else:
            src = "Weather/NOTAM: not entered"
        self.data_source_lbl.setText(f"{src}  ·  Airport data: {self._airport_data_state(icao)}")

    def _add_alternate(self) -> None:
        code = self.alt_combo.currentText().strip().upper()
        if not code:
            return
        if code in [c for c, _ in self._alternates()]:
            return
        self._add_alt_item(code)
        self.alt_combo.setCurrentText("")
        self._refresh_data_airports()

    def _remove_alternate(self) -> None:
        for it in self.alt_list.selectedItems():
            self.alt_list.takeItem(self.alt_list.row(it))
        self._refresh_data_airports()

    def _import_into(self, edit: QPlainTextEdit) -> None:
        if not self.current_icao:
            QMessageBox.information(self, "Select airport", "Select the departure/destination/alternate first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import text file", "", "Text files (*.txt *.csv);;All files (*)")
        if not path:
            return
        try:
            edit.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            QMessageBox.warning(self, "Import failed", str(exc))

    # ---------------------------------------------------------------- actions

    def clear(self) -> None:
        for w in (self.flight_no, self.registration, self.cmd_name, self.remarks):
            w.clear()
        for c in (self.dep, self.dest, self.alt_combo, self.toalt, self.aircraft):
            c.setCurrentText("")
        self.cmd_cat.setCurrentIndex(0)
        self.alt_list.clear()
        self.toalt_time.setValue(0)
        self.cat23.setChecked(False)
        self.narrow.setChecked(False)
        for sp in self.fuel_fields.values():
            sp.setValue(0)
        self.tankering.setChecked(False)
        self.edto_table.setRowCount(0)
        self.edto_time.setValue(0)
        self.edto.setChecked(False)
        self.data.clear()
        self.entered_at.clear()
        self.demo_icaos.clear()
        self.current_icao = None
        self._refresh_data_airports()
        self._init_defaults()

    def load_demo(self) -> None:
        flight, data = demo_scenario()
        self.clear()
        self.flight_no.setText(flight.flight_number)
        self.aircraft.setCurrentText(flight.aircraft_type)
        self.registration.setText(flight.registration)
        assert flight.etd and flight.eta
        self.std.setDateTime(_to_qdt(flight.std or flight.etd))
        self.sta.setDateTime(_to_qdt(flight.sta or flight.eta))
        self.cmd_name.setText(flight.commander_name)
        self.cmd_cat.setCurrentText(flight.commander_category)
        self.cat23.setChecked(flight.crew_cat23_qualified)
        self.remarks.setText(flight.remarks)
        self.dep.setCurrentText(flight.departure)
        self.dest.setCurrentText(flight.destination)
        for a in flight.alternates:
            self._add_alt_item(a, flight.alternate_eta_windows.get(a))
        for icao, d in data.items():
            self.data[icao] = {"metar": d.metar_raw, "taf": d.taf_raw, "notam": d.notam_raw}
            self.entered_at[icao] = d.entered_at
            self.demo_icaos.add(icao)
        self.current_icao = None
        self._refresh_data_airports()
        self.main.status("Demo scenario loaded - FICTIONAL data, not for operational use.")

    @staticmethod
    def _hhmm(text: str, etd: datetime) -> Optional[datetime]:
        """HHMM (UTC) -> first datetime at or after ETD. Invalid / empty -> None."""
        return hhmm_after(text, etd)

    def _collect_flight(self) -> Flight:
        etd, eta, basis = self._effective_times()
        qd = self.flight_date.date()
        return Flight(
            std=_from_qdt(self.std.dateTime()), sta=_from_qdt(self.sta.dateTime()), times_basis=basis,
            flight_number=self.flight_no.text().strip().upper(),
            flight_date=date(qd.year(), qd.month(), qd.day()),
            departure=self.dep.currentText().strip().upper(),
            destination=self.dest.currentText().strip().upper(),
            alternates=[c for c, _ in self._alternates()],
            alternate_eta_windows={},  # destination-alternate period follows the arrival time (operator policy)
            takeoff_alternate=self.toalt.currentText().strip().upper(),
            takeoff_alternate_time_min=self.toalt_time.value() or None,
            crew_cat23_qualified=self.cat23.isChecked(),
            captain_narrow_runway_trained=self.narrow.isChecked(),
            edto_alternates=[c for c, _ in self._edto_alternates()] if self.edto.isChecked() else [],
            edto_alternate_windows={c: w for c, w in self._edto_alternates() if w} if self.edto.isChecked() else {},
            edto_alternate_minima=self._edto_minima() if self.edto.isChecked() else {},
            fuel={k: sp.value() for k, sp in self.fuel_fields.items() if sp.value()},
            fuel_tankering=self.tankering.isChecked(),
            registration=self.registration.text().strip().upper(),
            aircraft_type=self.aircraft.currentText().strip().upper(),
            etd=etd, eta=eta,
            commander_name=self.cmd_name.text().strip(),
            commander_category=self.cmd_cat.currentText().strip(),
            edto=self.edto.isChecked(),
            edto_diversion_time_min=self.edto_time.value() if self.edto.isChecked() and self.edto_time.value() else None,
            remarks=self.remarks.text().strip(),
            is_demo=bool(self.demo_icaos),
        )

    def redistribute_weather(self) -> list[str]:
        """If METAR/TAF boxes contain reports for several airports (or several reports of one kind), move every
        report to its own airport (latest per airport kept). NOTAM boxes are not touched. Returns notes."""
        from ...parsers.briefing import _blocks, _station, extract_runways, split_briefing
        self._store_current()
        airports = self._airports_in_flight()
        mixed = False
        for icao, d in list(self.data.items()):
            for kind in ("metar", "taf"):
                if d.get(kind):  # company layout (header / SA / FT) -> standard reports; box airport = default
                    d[kind], rwys = extract_runways(d[kind], icao)
                    for st_, line in rwys.items():  # runway line of the briefing -> that airport
                        self.data.setdefault(st_, {"metar": "", "taf": "", "notam": ""})["runways"] = line
                blocks = [b for b in _blocks(d.get(kind, "")) if b[0] in ("METAR", "TAF")]
                if len(blocks) > 1 or any(_station(raw) != icao for _, raw in blocks):
                    mixed = True
        if not mixed:
            self.current_icao = None
            self._refresh_data_airports()
            return []
        text = "\n\n".join(d.get(k, "") for d in self.data.values() for k in ("metar", "taf") if d.get(k))
        res = split_briefing(text, airports, datetime.now(UTC))
        notes = []
        for icao in airports:
            d = self.data.setdefault(icao, {"metar": "", "taf": "", "notam": ""})
            parts = res.per_airport.get(icao, {})
            for k in ("metar", "taf"):
                d[k] = parts.get(k, "")
            if parts.get("metar") or parts.get("taf"):
                self.entered_at.setdefault(icao, datetime.now(UTC))
        notes.append("METAR/TAF pasted for several airports were moved to their airports.")
        notes += res.notes
        notes += [f"Not a flight airport / not recognised: {u}" for u in res.unassigned]
        self.current_icao = None
        self._refresh_data_airports()
        return notes

    def _collect_inputs(self, flight: Flight) -> dict[str, AirportDataInput]:
        self._store_current()
        out = {}
        for icao in self._airports_in_flight():
            d = self.data.get(icao)
            if not d or not any(v.strip() for v in d.values()):
                continue
            demo = icao in self.demo_icaos
            out[icao] = AirportDataInput(icao=icao, metar_raw=d.get("metar", ""), taf_raw=d.get("taf", ""),
                                         notam_raw=d.get("notam", ""), runways_raw=d.get("runways", ""),
                                         source=DEMO_SOURCE if demo else MANUAL_SOURCE,
                                         entered_at=self.entered_at.get(icao, datetime.now(UTC)), is_demo=demo)
        return out

    def run_assessment(self) -> None:
        # an alternate typed but not yet added with 'Add' is added automatically
        if self.alt_combo.currentText().strip():
            self._add_alternate()
        if self.edto.isChecked() and self.edto_alt.currentText().strip():
            self._add_edto_alt()
        notes = self.redistribute_weather()
        if notes:
            self.main.status(notes[0])
            if len(notes) > 1:
                QMessageBox.information(self, "Weather redistributed", "\n".join(notes))
        flight = self._collect_flight()
        if not flight.departure or not flight.destination:
            QMessageBox.warning(self, "Missing airports", "Departure and destination airports are required.")
            return
        for code in self._airports_in_flight():
            if len(code) != 4 or not code.isalnum():
                QMessageBox.warning(self, "Invalid airport", f"'{code}' is not a 4-character ICAO code.")
                return
        repo = self.services.repo
        inputs = self._collect_inputs(flight)
        aircraft = repo.get_aircraft(flight.aircraft_type)
        rules = repo.load_ruleset()
        fa = assess_flight(flight, repo.get_airport, aircraft, inputs, rules)
        self._tank = self._tankering(fa, rules, aircraft)
        html = render_html(fa, self._tank)
        try:
            aid = repo.save_assessment(fa, inputs, html)
            self.main.status(f"Assessment #{aid} saved to history.")
        except Exception as exc:  # keep result visible even if saving fails
            QMessageBox.warning(self, "Not saved", f"The assessment could not be saved to history: {exc}")
        self.show_assessment(fa, html)

    def on_theme(self) -> None:
        """Day / Night switched: badges and the current report in the new colours."""
        for b in (self.overall_badge, self.impl_badge):
            if getattr(b, "status", None):
                b.restyle()
        fa = getattr(self, "_shown", None)
        if fa is not None:
            self.show_assessment(fa, render_html(fa, getattr(self, "_tank", None)))

    def _tankering(self, fa, rules, aircraft, fetcher=None):
        """Tankering at the destination for the report (operator 2026-12-20): forecast downloaded (OPR-TMP-001)."""
        from ...engine.tankering import assess_for_flight, download_forecast
        fc, msg = download_forecast(rules, fa.flight.destination, self.services.repo, fetcher)
        res = assess_for_flight(fa, rules, aircraft.oma_family if aircraft else "", fc)
        if res is not None and fc is None:
            res.reasons.append(f"Temperature forecast: {msg}")
        return res

    def show_assessment(self, fa: FlightAssessment, html: str) -> None:
        self._shown = fa
        self.last_assessment, self.last_html = fa, html
        f = fa.flight
        self.result_title.setText(f"{f.flight_number or '-'}  {f.departure} → {f.destination}"
                                  f"   ({fa.generated_at:%H:%MZ})" + ("   DEMO" if fa.uses_demo_content else ""))
        self.overall_badge.set_status(fa.status.value)
        self.impl_badge.set_status(fa.implemented_checks_status.value)
        self.btn_export.setEnabled(True)

        self.tree.clear()
        bold = QFont()
        bold.setBold(True)

        def add(parent, text, status, summary, anchor=None):
            it = QTreeWidgetItem([text, status, summary])
            it.setForeground(1, QColor(status_color(status)))
            it.setFont(1, bold)
            if anchor:
                it.setData(0, Qt.ItemDataRole.UserRole, anchor)
            if parent is None:
                self.tree.addTopLevelItem(it)
                it.setFont(0, bold)
            else:
                parent.addChild(it)
            return it

        top = add(None, "Flight-level checks", combine_status(c.status for c in fa.flight_checks).value, "")
        for c in fa.flight_checks:
            add(top, c.title, c.status.value, " ".join(c.reasons))
        top.setExpanded(True)
        for a in fa.airports:
            anchor = f"{a.icao}_{a.role.name}"
            it = add(None, f"{a.role.value}  {a.icao}  {a.airport_name}", a.status.value,
                     f"Implemented checks: {a.implemented_checks_status.value}", anchor)
            for c in a.checks:
                add(it, c.title + (" (pending)" if c.pending_implementation else ""), c.status.value,
                    " ".join(c.reasons), anchor)
            it.setExpanded(a.implemented_checks_status != Status.VALID)
        self.tree.resizeColumnToContents(0)
        self.browser.setHtml(html)

    def _tree_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        anchor = item.data(0, Qt.ItemDataRole.UserRole)
        if anchor:
            self.browser.scrollToAnchor(anchor)

    def export_report(self) -> None:
        if not self.last_html or not self.last_assessment:
            return
        f = self.last_assessment.flight
        name = f"assessment_{f.flight_number or 'flight'}_{self.last_assessment.generated_at:%Y%m%d_%H%M}.html"
        path, _ = QFileDialog.getSaveFileName(self, "Export report", name, "HTML (*.html)")
        if path:
            Path(path).write_text(self.last_html, encoding="utf-8")
            self.main.status(f"Report exported to {path}")
