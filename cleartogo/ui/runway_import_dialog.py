"""'Import runways from trip kit' window (Airports database, operator 2026-12-08).

Reads the runway data of the Jeppesen Trip Kit airport charts (10-9 pages) in the local trip kit folder, shows it for
review and saves the ticked airports' runways as NOT VERIFIED entered runways. The PDFs are licensed to the operator:
they are only read here, never copied or sent anywhere. Reading runs in a background thread."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..data.runway_import import EXISTS, MANUAL, PARTIAL, READY, RunwayImportRow, apply_import, plan_import, read_folder

STATUS_COLOUR = {READY: "#2e9e5b", PARTIAL: "#d08a1e", MANUAL: "#c0392b", EXISTS: "#5a6b85"}


def _fmt(v, unit: str = "") -> str:
    return "" if v is None else f"{v:g}{unit}" if isinstance(v, float) else f"{v}{unit}"


def runway_summary(row: RunwayImportRow) -> str:
    return ", ".join(r.designator for r in row.airport.runways)


class _Reader(QObject):
    progress = Signal(str, int, int)
    done = Signal(list, list)

    def __init__(self, folder: str):
        super().__init__()
        self.folder = folder
        self.stop = False

    def run(self) -> None:
        try:
            reads, problems = read_folder(self.folder, None, lambda f, i, n: self.progress.emit(f, i, n),
                                          lambda: self.stop)
        except Exception as e:  # reported in the window, never raised into Qt
            reads, problems = [], [f"Trip kit not readable: {e}"]
        self.done.emit(reads, problems)


class RunwayImportDialog(QDialog):
    def __init__(self, services, parent=None, folder: Optional[str] = None):
        super().__init__(parent)
        from ..config import tripkit_dir
        self.services = services
        self.rows: list[RunwayImportRow] = []
        self.shown: list[RunwayImportRow] = []
        self.saved = 0
        self._thread: Optional[QThread] = None
        self.setWindowTitle("Import runways from the Jeppesen trip kit")
        self.resize(1150, 760)
        lay = QVBoxLayout(self)
        info = QLabel(
            "Reads the runway table and the airport diagram of each airport chart (10-9) in the trip kit: runway "
            "numbers, true heading (magnetic bearing + variation printed on the chart), length, width, TORA, LDA and "
            "lighting. Nothing is guessed - a value that is not read stays empty and is listed. The ticked airports' "
            "runways are saved as NOT VERIFIED; they replace the OurAirports reference list for that airport. An "
            "airport that already has runways entered is never changed.")
        info.setWordWrap(True)
        lay.addWidget(info)
        top = QHBoxLayout()
        top.addWidget(QLabel("Trip kit folder:"))
        self.folder = QLineEdit(folder or str(tripkit_dir()))
        top.addWidget(self.folder, 1)
        self.read_btn = QPushButton("Read trip kit")
        self.read_btn.setObjectName("Primary")
        self.read_btn.clicked.connect(lambda: self.start_read())
        top.addWidget(self.read_btn)
        lay.addLayout(top)
        flt = QHBoxLayout()
        flt.addWidget(QLabel("Show airports:"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("ICAO codes, e.g. EINN EGLL (empty = all)")
        self.filter.textChanged.connect(lambda _t: self.refill())
        flt.addWidget(self.filter, 1)
        lay.addLayout(flt)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        lay.addWidget(self.bar)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Import", "Airport", "Status", "Runways read", "Chart / not read"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._ticked)
        self.table.currentCellChanged.connect(lambda *_: self.show_detail())
        lay.addWidget(self.table, 3)
        self.detail = QTableWidget(0, 9)
        self.detail.setHorizontalHeaderLabels(["RWY", "True hdg", "Mag + var", "Length m", "Width m", "TORA m",
                                               "LDA m", "Lighting", "Notes / not read"])
        self.detail.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.detail.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.detail, 2)
        btns = QHBoxLayout()
        self.chart_btn = QPushButton("Show chart page")
        self.chart_btn.clicked.connect(lambda: self.show_chart())
        btns.addWidget(self.chart_btn)
        btns.addStretch(1)
        self.import_btn = QPushButton("Save ticked airports")
        self.import_btn.setObjectName("Primary")
        self.import_btn.clicked.connect(lambda: self.do_import())
        btns.addWidget(self.import_btn)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        btns.addWidget(close)
        lay.addLayout(btns)

    # ------------------------------------------------------------------ reading
    def start_read(self) -> None:
        folder = self.folder.text().strip()
        if not os.path.isdir(folder) or not any(f.lower().endswith(".pdf") for f in os.listdir(folder)):
            QMessageBox.information(self, "Trip kit", "No PDF files in this folder. Save the trip kit PDFs from "
                                                      "Jeppesen in it first (or download them in the Approach Minima "
                                                      "Database > Import Jeppesen trip kit).")
            return
        self.read_btn.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.summary.setText("Reading the airport charts...")
        self._thread = QThread(self)
        self._reader = _Reader(folder)
        self._reader.moveToThread(self._thread)
        self._thread.started.connect(self._reader.run)
        self._reader.progress.connect(self._progress)
        self._reader.done.connect(self._read_done)
        self._reader.done.connect(self._thread.quit)
        self._thread.start()

    def _progress(self, name: str, i: int, n: int) -> None:
        self.bar.setRange(0, max(n, 1))
        self.bar.setValue(i)
        if name:
            self.summary.setText(f"Reading {name}...")

    def _read_done(self, reads: list, problems: list) -> None:
        self.read_btn.setEnabled(True)
        self.bar.setVisible(False)
        self.set_reads(reads, problems)

    def set_reads(self, reads: list, problems: Optional[list] = None) -> None:
        existing = {}
        for a in reads:
            ap = self.services.repo.get_airport(a.icao, reference_runways=False)
            if ap is not None and ap.runways:
                existing[a.icao] = ap.runways
        self.rows = plan_import(reads, existing)
        n = {s: sum(1 for r in self.rows if r.status == s) for s in (READY, PARTIAL, MANUAL, EXISTS)}
        text = (f"{len(self.rows)} airports: {n[READY]} ready, {n[PARTIAL]} partly read (empty values to enter "
                f"manually), {n[MANUAL]} to enter manually, {n[EXISTS]} already have runways entered.")
        if problems:
            text += "  Problems: " + "; ".join(problems[:5])
        self.summary.setText(text)
        self.refill()

    # ------------------------------------------------------------------ table
    def refill(self) -> None:
        want = {w.strip().upper() for w in self.filter.text().replace(",", " ").split() if w.strip()}
        self.shown = [r for r in self.rows if not want or r.icao in want]
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.shown))
        for i, r in enumerate(self.shown):
            tick = QTableWidgetItem("")
            if r.status in (MANUAL, EXISTS):
                tick.setFlags(Qt.ItemFlag.ItemIsEnabled)
            else:
                tick.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                tick.setCheckState(Qt.CheckState.Checked if r.tick else Qt.CheckState.Unchecked)
            self.table.setItem(i, 0, tick)
            self.table.setItem(i, 1, QTableWidgetItem(r.icao))
            st = QTableWidgetItem(r.status)
            st.setForeground(QColor(STATUS_COLOUR[r.status]))
            self.table.setItem(i, 2, st)
            self.table.setItem(i, 3, QTableWidgetItem(runway_summary(r) + (
                f"   (entered: {', '.join(r.existing)})" if r.existing else "")))
            a = r.airport
            chart = f"{a.chart_ref} {a.chart_date} p.{','.join(map(str, a.pages))}"
            probs = r.problems
            self.table.setItem(i, 4, QTableWidgetItem(chart + (f"  -  {len(probs)} not read" if probs else "")))
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.show_detail()

    def _ticked(self, item: QTableWidgetItem) -> None:
        if item.column() == 0 and 0 <= item.row() < len(self.shown):
            self.shown[item.row()].tick = item.checkState() == Qt.CheckState.Checked

    def current(self) -> Optional[RunwayImportRow]:
        i = self.table.currentRow()
        return self.shown[i] if 0 <= i < len(self.shown) else None

    def show_detail(self) -> None:
        r = self.current()
        rws = r.airport.runways if r else []
        self.detail.setRowCount(len(rws))
        for i, p in enumerate(rws):
            mag = (f"{p.mag_bearing:g}° {r.airport.mag_var_text}" if p.mag_bearing is not None else "")
            vals = [p.designator, _fmt(p.true_heading, "°"), mag, _fmt(p.length_m), _fmt(p.width_m), _fmt(p.tora_m),
                    _fmt(p.lda_m), p.lighting, "; ".join(p.notes + p.issues)]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 8 and p.issues:
                    it.setForeground(QColor(STATUS_COLOUR[MANUAL]))
                self.detail.setItem(i, c, it)
        self.detail.resizeColumnsToContents()

    def show_chart(self) -> None:
        r = self.current()
        if r is None or not r.airport.pages:
            return
        from .tripkit_import_dialog import ChartPageDialog
        a = r.airport
        path = os.path.join(self.folder.text().strip(), a.source_file)
        ChartPageDialog(path, a.pages[0], f"{a.icao} {a.chart_ref}", self).exec()

    # ------------------------------------------------------------------ saving
    def do_import(self) -> int:
        rows = [r for r in self.rows if r.tick and r.status in (READY, PARTIAL)]
        if not rows:
            QMessageBox.information(self, "Import runways", "Nothing ticked.")
            return 0
        n, problems = apply_import(self.services.repo, rows)
        self.saved += n
        failed = {p.split(":")[0] for p in problems}
        for r in rows:
            r.tick = False
            if r.icao not in failed:
                r.status = EXISTS
                r.existing = [x.designator for x in r.airport.runways]
        msg = (f"Runways of {n} airport(s) saved as NOT VERIFIED (source and anything not read are in each airport's "
               "notes). Check them against the chart in the Airports database.")
        if problems:
            msg += "\n\nNot saved:\n" + "\n".join(problems[:15])
        QMessageBox.information(self, "Import runways", msg)
        self.refill()
        return n


__all__ = ["RunwayImportDialog", "runway_summary"]
