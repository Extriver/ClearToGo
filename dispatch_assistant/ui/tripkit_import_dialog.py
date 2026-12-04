"""'Import Jeppesen Trip Kit' window (Approach Minima Database, operator 2026-12-03).

Reads the approach minima from the trip kit PDFs in the local trip kit folder, shows them for review and saves the
ticked ones as NOT VERIFIED entries. The PDFs are licensed to the operator: they are only read here, never copied
into the project or sent anywhere. Reading is done in a background thread (the first reading of a large trip kit
takes minutes; the results are cached next to the PDFs)."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout)

from ..data.tripkit_import import EXISTS, MANUAL, PARTIAL, READY, ImportRow, apply_import, plan_import, read_folder
from ..online.tripkit_fetch import (TripkitLinkError, TripkitLinkExpired, TripkitNetworkError, download_tripkits,
                                    parse_link)

LINK_KEY = "tripkit/link"   # Windows user settings only (never the database or the project) - credential
EXPIRED_TEXT = ("The trip kit link has expired (Jeppesen no longer accepts it).\n\nOpen Jeppesen Trip Kit from the "
                "company access again, copy the new link and paste it here.")

STATUS_COLOUR = {READY: "#2e9e5b", PARTIAL: "#d08a1e", MANUAL: "#c0392b", EXISTS: "#5a6b85"}


def minima_parts(row: ImportRow, cat: str) -> tuple[str, str, str]:
    """(height, RVR, VIS) of one category - RVR and visibility are separate minima and shown separately."""
    m = next((x for x in row.proposal.minima if x.cat == cat), None)
    if m is None:
        return "", "", ""
    if m.na:
        return "N/A", "", ""
    if cat not in row.cats:
        return ("not read" if not (m.has_height and m.has_vis) or row.status == MANUAL else "check"), "", ""
    if m.da_ft is not None:
        h = f"DA {m.da_ft}'({m.dh_ft}')"
    elif m.mda_ft is not None:
        h = f"MDA {m.mda_ft}'({m.mdh_ft}')"
    else:
        h = "?"
    rvr = f"{m.rvr_value} {m.rvr_unit}" if m.rvr_value else ""
    vis = f"{m.vis_value} {m.vis_unit}" if m.vis_value else ""
    return h, rvr, vis


def minima_text(row: ImportRow, cat: str) -> str:
    """'DA 361'(200')  RVR 550 M  VIS -' for one category of an import row ('' if the category is not saved)."""
    h, rvr, vis = minima_parts(row, cat)
    if not (rvr or vis):
        return h
    return f"{h}  RVR {rvr or '-'}  VIS {vis or '-'}"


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


class _Downloader(QObject):
    progress = Signal(str, int, int)
    done = Signal(object, str, str)     # result, error kind ('' / expired / link / network / other), message

    def __init__(self, link: str, icaos: list, folder: str):
        super().__init__()
        self.link, self.icaos, self.folder = link, icaos, folder
        self.stop = False

    def run(self) -> None:
        try:
            res = download_tripkits(self.link, self.icaos, self.folder,
                                    lambda f, i, n: self.progress.emit(f, i, n), lambda: self.stop)
            self.done.emit(res, "", "")
        except TripkitLinkExpired:
            self.done.emit(None, "expired", EXPIRED_TEXT)
        except TripkitLinkError as e:
            self.done.emit(None, "link", str(e))
        except TripkitNetworkError as e:
            self.done.emit(None, "network", f"Jeppesen Trip Kit could not be reached ({e}). Check the internet "
                                            "connection and try again.")
        except Exception as e:  # never raised into Qt
            self.done.emit(None, "other", f"Trip kit download failed: {e}")


def _settings():
    from PySide6.QtCore import QSettings
    from .theme import SETTINGS_APP, SETTINGS_ORG
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


class TripkitLinkDialog(QDialog):
    """Paste the company trip kit link (OPR-TKD-001)."""

    def __init__(self, n_airports: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Download trip kit")
        self.resize(720, 200)
        lay = QVBoxLayout(self)
        info = QLabel(f"Paste the Jeppesen trip kit link (from the company's Jeppesen access). The terminal charts "
                      f"of the <b>{n_airports} authorised airports</b> are downloaded into the trip kit folder and "
                      "replace the previous trip kit. This takes a while (about 1 GB).")
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(info)
        saved = str(_settings().value(LINK_KEY, "") or "")
        self.link = QLineEdit(saved)
        self.link.setPlaceholderText("https://tripkit.jeppesen.com/?access_token=...")
        self.link.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        lay.addWidget(self.link)
        self.remember = QCheckBox("Remember the link on this PC (Windows user settings - it is a password: do not "
                                  "tick on a shared PC)")
        self.remember.setChecked(bool(saved))
        lay.addWidget(self.remember)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Download")
        ok.clicked.connect(self._ok)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _ok(self) -> None:
        try:
            parse_link(self.link.text())
        except TripkitLinkError as e:
            QMessageBox.warning(self, "Trip kit link", str(e))
            return
        s = _settings()
        if self.remember.isChecked():
            s.setValue(LINK_KEY, self.link.text().strip())
        else:
            s.remove(LINK_KEY)
        self.accept()


class ChartPageDialog(QDialog):
    """One chart page of the trip kit, to check the imported values against."""

    def __init__(self, path: str, page: int, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 980)
        lay = QVBoxLayout(self)
        area = QScrollArea()
        area.setWidgetResizable(True)
        lab = QLabel()
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        try:
            import pymupdf
            with pymupdf.open(path) as doc:
                pix = doc[page - 1].get_pixmap(dpi=140)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            lab.setPixmap(QPixmap.fromImage(img))
        except Exception as e:
            lab.setText(f"Chart page not available: {e}")
        area.setWidget(lab)
        lay.addWidget(area)


class TripkitImportDialog(QDialog):
    COLS = ["", "Airport", "Approach", "Chart", "Status", "CAT C DA/MDA(H)", "CAT C RVR", "CAT C VIS",
            "CAT D DA/MDA(H)", "CAT D RVR", "CAT D VIS", "Notes"]

    def __init__(self, services, parent=None, folder: str = ""):
        super().__init__(parent)
        self.services = services
        self.setWindowTitle("Import Jeppesen Trip Kit")
        self.resize(1350, 800)
        from ..config import tripkit_dir
        lay = QVBoxLayout(self)
        intro = QLabel(
            "Reads the published approach minima from the Jeppesen Trip Kit PDFs in the folder below (local files, "
            "licensed to the company - not copied or sent anywhere). Ticked approaches are saved to the Approach "
            "Minima Database as <b>NOT VERIFIED</b>: check each one against the chart (<i>Show chart page</i>) and "
            "mark it verified in the Approach Minima Database. Values that could not be read with certainty are "
            "never guessed - they are left for manual entry. Existing entries are never overwritten.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)

        top = QHBoxLayout()
        self.folder = QLineEdit(folder or str(tripkit_dir()))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        self.dl_btn = QPushButton("Download with trip kit link...")
        self.dl_btn.setToolTip("Download the terminal charts of the authorised airports from Jeppesen Trip Kit "
                               "(OPR-TKD-001)")
        self.dl_btn.clicked.connect(self.start_download)
        self.read_btn = QPushButton("Read charts")
        self.read_btn.clicked.connect(self.start_reading)
        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        top.addWidget(QLabel("Trip kit folder"))
        top.addWidget(self.folder, 1)
        for w in (browse, self.dl_btn, self.read_btn, self.cancel_btn):
            top.addWidget(w)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        lay.addWidget(self.bar)

        flt = QHBoxLayout()
        self.only_auth = QCheckBox("Authorized airports only")
        self.only_auth.setChecked(True)
        self.only_auth.toggled.connect(self.refill)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search ICAO / approach")
        self.search.textChanged.connect(self.refill)
        self.f_status = QComboBox()
        self.f_status.addItems(["All", READY, PARTIAL, MANUAL, EXISTS])
        self.f_status.currentTextChanged.connect(self.refill)
        for w in (self.only_auth, self.search, QLabel("Status"), self.f_status):
            flt.addWidget(w)
        flt.addStretch(1)
        lay.addLayout(flt)

        self.tabs = QTabWidget()
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        h = self.table.horizontalHeader()
        for c in range(len(self.COLS) - 1):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        h.setStretchLastSection(True)
        self.table.itemChanged.connect(self._ticked)
        self.tabs.addTab(self.table, "Approaches")
        self.manual = QTableWidget(0, 4)
        self.manual.setHorizontalHeaderLabels(["Airport", "Chart", "Title", "Why it was not read"])
        self.manual.verticalHeader().setVisible(False)
        self.manual.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.manual.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        mh = self.manual.horizontalHeader()
        for c in range(3):
            mh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        mh.setStretchLastSection(True)
        self.tabs.addTab(self.manual, "Pages to enter manually")
        lay.addWidget(self.tabs, 1)

        self.summary = QLabel("Press 'Read charts'.")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        bot = QHBoxLayout()
        show = QPushButton("Show chart page")
        show.clicked.connect(self.show_page)
        tick_ready = QPushButton("Tick all ready")
        tick_ready.clicked.connect(lambda: self._tick_all(True))
        untick = QPushButton("Untick all")
        untick.clicked.connect(lambda: self._tick_all(False))
        self.import_btn = QPushButton("Import ticked (not verified)")
        self.import_btn.clicked.connect(self.do_import)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        for w in (show, tick_ready, untick):
            bot.addWidget(w)
        bot.addStretch(1)
        bot.addWidget(self.import_btn)
        bot.addWidget(close)
        lay.addLayout(bot)

        self.rows: list[ImportRow] = []
        self.manual_pages: list = []
        self.shown: list[ImportRow] = []
        self.shown_manual: list = []
        self.read_problems: list[str] = []
        self.saved = 0
        self._thread: Optional[QThread] = None
        self._reader: Optional[_Reader] = None
        self._downloader: Optional[_Downloader] = None
        self.last_download = None
        self._filling = False
        self.authorised = {e.icao for e in services.repo.approval_entries() if e.icao}

    # ------------------------------------------------------------------ reading
    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Trip kit folder", self.folder.text())
        if d:
            self.folder.setText(d)

    def start_reading(self) -> None:
        folder = self.folder.text().strip()
        if not os.path.isdir(folder) or not any(f.lower().endswith(".pdf") for f in os.listdir(folder)):
            QMessageBox.information(self, "Trip kit", "No PDF files in this folder. Save the trip kit PDFs from "
                                                      "Jeppesen in it first.")
            return
        self.read_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.summary.setText("Reading the trip kit... (the first reading of a large trip kit takes several "
                             "minutes; it is remembered afterwards)")
        self._thread = QThread(self)
        self._reader = _Reader(folder)
        self._reader.moveToThread(self._thread)
        self._thread.started.connect(self._reader.run)
        self._reader.progress.connect(self._progress)
        self._reader.done.connect(self._read_done)
        self._reader.done.connect(self._thread.quit)
        self._thread.start()

    def start_download(self) -> None:
        icaos = sorted(self.authorised)
        if not icaos:
            QMessageBox.information(self, "Trip kit", "No authorised-airport list is loaded - nothing to download.")
            return
        dlg = TripkitLinkDialog(len(icaos), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        folder = self.folder.text().strip()
        os.makedirs(folder, exist_ok=True)
        self.dl_btn.setEnabled(False)
        self.read_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.summary.setText("Checking the trip kit link and downloading the charts from Jeppesen...")
        self._thread = QThread(self)
        self._downloader = _Downloader(dlg.link.text().strip(), icaos, folder)
        self._downloader.moveToThread(self._thread)
        self._thread.started.connect(self._downloader.run)
        self._downloader.progress.connect(self._progress)
        self._downloader.done.connect(self._download_done)
        self._downloader.done.connect(self._thread.quit)
        self._thread.start()

    def _download_done(self, res, kind: str, msg: str) -> None:
        self.dl_btn.setEnabled(True)
        self.read_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.bar.setVisible(False)
        self.show_download_result(res, kind, msg)

    def show_download_result(self, res, kind: str, msg: str) -> None:
        """Tell the dispatcher how the download went; read the new trip kit when it succeeded."""
        self.last_download = (res, kind)
        if kind == "expired":
            self.summary.setText("<span style='color:#c0392b'>Trip kit link expired.</span>")
            QMessageBox.critical(self, "Trip kit link expired", msg)
            return
        if kind:
            self.summary.setText(f"<span style='color:#c0392b'>{msg}</span>")
            QMessageBox.warning(self, "Trip kit download", msg)
            return
        if res.cancelled:
            self.summary.setText("Download stopped - the previous trip kit is unchanged.")
            return
        if res.failed or not res.files:
            text = ("The download did not complete - the previous trip kit is unchanged. Try again later."
                    + (f"\n\nFailed: {' '.join(res.failed)}" if res.failed else ""))
            self.summary.setText(text.split("\n")[0])
            QMessageBox.warning(self, "Trip kit download", text)
            return
        text = f"{len(res.files)} trip kit files downloaded."
        if res.not_covered:
            text += ("\n\nNot in the company's Jeppesen chart coverage (enter manually): "
                     + " ".join(sorted(set(res.not_covered))))
        QMessageBox.information(self, "Trip kit download", text + "\n\nThe charts are read now.")
        self.start_reading()

    def _cancel(self) -> None:
        if self._reader:
            self._reader.stop = True
        if self._downloader:
            self._downloader.stop = True

    def _progress(self, name: str, i: int, n: int) -> None:
        self.bar.setRange(0, max(n, 1))
        self.bar.setValue(i)
        self.bar.setFormat(f"{name}  %p%")

    def _read_done(self, reads: list, problems: list) -> None:
        self.read_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.bar.setVisible(False)
        self.load(reads, problems)

    def read_now(self) -> None:
        """Read synchronously (tests)."""
        reads, problems = read_folder(self.folder.text().strip())
        self.load(reads, problems)

    def closeEvent(self, ev) -> None:
        self._cancel()
        if self._thread and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(3000)
        super().closeEvent(ev)

    # ------------------------------------------------------------------ review
    def load(self, reads: list, problems: Optional[list] = None) -> None:
        repo = self.services.repo
        existing = {a.icao: a.charts for a in repo.list_airports() if a.charts}
        self.rows, self.manual_pages = plan_import(reads, existing)
        self.read_problems = list(problems or [])
        self.refill()

    def _visible(self, icao: str, text: str) -> bool:
        if self.only_auth.isChecked() and self.authorised and icao not in self.authorised:
            return False
        q = self.search.text().strip().upper()
        return not q or q in text.upper()

    def refill(self, *_a) -> None:
        st = self.f_status.currentText()
        self.shown = [r for r in self.rows if (st == "All" or r.status == st)
                      and self._visible(r.icao, f"{r.icao} {r.proposal.name}")]
        self._filling = True
        self.table.setRowCount(len(self.shown))
        for i, r in enumerate(self.shown):
            a = r.proposal
            tick = QTableWidgetItem()
            tick.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            if r.status == MANUAL:
                tick.setFlags(Qt.ItemFlag.ItemIsEnabled)  # nothing to import
            tick.setCheckState(Qt.CheckState.Checked if r.tick else Qt.CheckState.Unchecked)
            self.table.setItem(i, 0, tick)
            notes = list(r.reasons)
            if r.existing:
                notes.insert(0, "In database: " + ", ".join(r.existing[:4]) + (" ..." if len(r.existing) > 4 else "")
                             + " - not overwritten (tick to add this one as well)")
            notes += a.remarks[:2]
            cells = [a.icao, a.name, f"{a.chart_ref} {a.chart_date}", r.status, *minima_parts(r, "C"),
                     *minima_parts(r, "D"), " | ".join(notes)]
            for c, v in enumerate(cells, 1):
                it = QTableWidgetItem(v)
                if c == 4:
                    it.setForeground(Qt.GlobalColor.white)
                    it.setBackground(QColor(STATUS_COLOUR.get(r.status, "#888888")))
                self.table.setItem(i, c, it)
        self._filling = False
        self.shown_manual = [(r, why) for r, why in self.manual_pages if self._visible(r.icao, f"{r.icao} {r.title}")]
        self.manual.setRowCount(len(self.shown_manual))
        for i, (r, why) in enumerate(self.shown_manual):
            for c, v in enumerate([r.icao, f"{r.chart_ref} {r.chart_date}", r.title, why]):
                self.manual.setItem(i, c, QTableWidgetItem(v))
        self._update_summary()

    def _update_summary(self) -> None:
        counts = {s: sum(1 for r in self.shown if r.status == s) for s in (READY, PARTIAL, MANUAL, EXISTS)}
        ticked = sum(1 for r in self.rows if r.tick)
        airports = len({r.icao for r in self.shown})
        txt = (f"{len(self.shown)} approaches at {airports} airports: {counts[READY]} ready, {counts[PARTIAL]} partly "
               f"read, {counts[EXISTS]} already in database, {counts[MANUAL]} to enter manually; "
               f"{len(self.shown_manual)} chart pages to enter manually. <b>{ticked} ticked for import.</b>")
        if self.read_problems:
            txt += "<br><span style='color:#c0392b'>" + "; ".join(self.read_problems[:3]) + "</span>"
        self.summary.setText(txt)

    def _ticked(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 0 or item.row() >= len(self.shown):
            return
        self.shown[item.row()].tick = item.checkState() == Qt.CheckState.Checked
        self._update_summary()

    def _tick_all(self, on: bool) -> None:
        for r in self.shown:
            if on:
                r.tick = r.status in (READY, PARTIAL)
            else:
                r.tick = False
        self.refill()

    def show_page(self) -> None:
        if self.tabs.currentIndex() == 1:
            i = self.manual.currentRow()
            if i < 0 or i >= len(self.shown_manual):
                return
            r = self.shown_manual[i][0]
            src, page, title = r.source_file, r.page, f"{r.icao} {r.chart_ref} {r.title}"
        else:
            i = self.table.currentRow()
            if i < 0 or i >= len(self.shown):
                return
            a = self.shown[i].proposal
            src, page, title = a.source_file, a.page, f"{a.icao} {a.chart_ref} {a.title}"
        path = src if os.path.isabs(src) else os.path.join(self.folder.text().strip(), src)
        ChartPageDialog(path, page, title, self).exec()

    def do_import(self) -> int:
        rows = [r for r in self.rows if r.tick]
        if not rows:
            QMessageBox.information(self, "Import", "Nothing ticked.")
            return 0
        n, problems = apply_import(self.services.repo, rows)
        self.saved += n
        failed = {p.split(":")[0] for p in problems}
        for r in rows:  # imported: now in the database (a second import would duplicate it)
            r.tick = False
            if f"{r.icao} {r.proposal.name}" not in failed:
                r.status = EXISTS
                r.existing = [r.proposal.name + " (imported)"]
        msg = (f"{n} approaches saved to the Approach Minima Database as NOT VERIFIED. Check each against the chart "
               "and mark it verified there.")
        if problems:
            msg += "\n\nNot saved:\n" + "\n".join(problems[:15])
        QMessageBox.information(self, "Import", msg)
        self.refill()
        return n


__all__ = ["TripkitImportDialog", "TripkitLinkDialog", "ChartPageDialog", "minima_parts", "minima_text"]
