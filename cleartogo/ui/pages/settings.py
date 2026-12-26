"""Settings / about."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QLabel,
                               QMessageBox, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from ... import AUTHOR, DISCLAIMER, ENGINE_VERSION, __version__
from ...config import data_dir, oma_library_dir, tripkit_dir
from ... import palette
from ...data.demo import seed_reference_data
from ..widgets import hbox, page_header


class SettingsPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_header("Settings", "Application configuration and data locations."))
        # the sections are taller than the window: scroll instead of squeezing them (operator 2026-12-05)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # text wraps to the width
        body = QWidget()
        body.setObjectName("DetailLeft")  # transparent background (theme)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 12, 0)
        ga = QGroupBox("Appearance")
        gal = QVBoxLayout(ga)
        self.theme_group = QButtonGroup(self)
        row = []
        for mode, text in palette.MODES.items():
            rb = QRadioButton(text)
            rb.setProperty("mode", mode)
            rb.setChecked(palette.mode() == mode)
            self.theme_group.addButton(rb)
            row.append(rb)
        self.theme_group.buttonToggled.connect(self._theme_toggled)
        gal.addLayout(hbox(*row, None))
        note = QLabel("Day is easier to read in a bright room; Night for low light. Saved for this Windows user.")
        note.setObjectName("Muted")
        gal.addWidget(note)
        from ..animations import enabled as _anim_on, set_enabled as _anim_set
        self.anim_cb = QCheckBox("Smooth animations (fade between tabs, button press)")
        self.anim_cb.setChecked(_anim_on())
        self.anim_cb.toggled.connect(_anim_set)
        gal.addWidget(self.anim_cb)
        from PySide6.QtCore import QSettings as _QS
        from ..title_bar import NATIVE_KEY
        self.native_bar_cb = QCheckBox("Standard Windows title bar (instead of the ClearToGo bar) - after a restart")
        self.native_bar_cb.setChecked(_QS().value(NATIVE_KEY, False, type=bool))
        self.native_bar_cb.toggled.connect(lambda on: (_QS().setValue(NATIVE_KEY, bool(on)), self.main.status(
            "Title bar: takes effect the next time ClearToGo starts.")))
        gal.addWidget(self.native_bar_cb)
        lay.addWidget(ga)
        g = QGroupBox("Application")
        f = QFormLayout(g)
        self.lbls = {k: QLabel() for k in ("version", "engine", "data", "db", "oma", "counts")}
        for lbl in self.lbls.values():
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lbl.setWordWrap(True)
            # long paths never widen the page: cut at the window edge (full text in the tooltip)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f.addRow("Version", self.lbls["version"])
        f.addRow("Engine", self.lbls["engine"])
        f.addRow("Data directory", self.lbls["data"])
        f.addRow("Database", self.lbls["db"])
        f.addRow("OM-A library folder", self.lbls["oma"])
        f.addRow("Contents", self.lbls["counts"])
        lay.addWidget(g)
        # operator 2026-12-24: packages saved by the flight planning system (or a mail rule) into one folder
        gp = QGroupBox("Flight packages (automatic import)")
        gpl = QVBoxLayout(gp)
        pn = QLabel("ClearToGo looks at this folder at start and every minute. Each new flight package (a sub-folder "
                    "per flight, or the files themselves) is added to the flights as 'New package'; open it to "
                    "choose the captain and calculate. Newer files for a flight mark it 'Package updated'. Flights "
                    "move to the Archive once their STA has passed. Files are only read - nothing is sent anywhere.")
        pn.setWordWrap(True)
        gpl.addWidget(pn)
        self.pkg_folder_lbl = QLabel()
        self.pkg_folder_lbl.setObjectName("Muted")
        self.pkg_folder_lbl.setWordWrap(True)
        self.pkg_folder_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pkg_folder_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        gpl.addWidget(self.pkg_folder_lbl)
        self.pkg_auto = QCheckBox("Add new packages from this folder automatically")
        self.pkg_auto.toggled.connect(self._pkg_auto_toggled)
        gpl.addWidget(self.pkg_auto)
        pk_choose, pk_open, pk_now = QPushButton("Choose folder..."), QPushButton("Open folder"), \
            QPushButton("Look now")
        pk_choose.clicked.connect(self.choose_packages_folder)
        pk_open.clicked.connect(self._open_packages_folder)
        pk_now.clicked.connect(self._scan_packages_now)
        gpl.addLayout(hbox(pk_choose, pk_open, pk_now, None))
        # operator 2026-12-25: archived flights' packages are moved out of the packages folder
        an = QLabel("Archive folder: when a flight moves to the Archive (its STA has passed, or archived by hand), its "
                    "package is moved here from the packages folder. Empty = the packages stay where they are.")
        an.setWordWrap(True)
        gpl.addWidget(an)
        self.arch_folder_lbl = QLabel()
        self.arch_folder_lbl.setObjectName("Muted")
        self.arch_folder_lbl.setWordWrap(True)
        self.arch_folder_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.arch_folder_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        gpl.addWidget(self.arch_folder_lbl)
        ar_choose, ar_open, ar_clear = (QPushButton("Choose archive folder..."), QPushButton("Open archive folder"),
                                        QPushButton("Do not move"))
        ar_choose.clicked.connect(lambda: self.choose_archive_folder())
        ar_open.clicked.connect(self._open_archive_folder)
        ar_clear.clicked.connect(lambda: self.choose_archive_folder(clear=True))
        self.arch_open_btn, self.arch_clear_btn = ar_open, ar_clear
        gpl.addLayout(hbox(ar_choose, ar_open, ar_clear, None))
        lay.addWidget(gp)
        self._show_packages_folder()
        self._show_archive_folder()
        gt = QGroupBox("Jeppesen Trip Kit (approach charts)")
        gtl = QVBoxLayout(gt)
        tn = QLabel("Download the approach charts of the authorised airports with the company's Jeppesen trip kit "
                    "link (e.g. on a new PC), then import their minima into the Approach Minima Database. Imported "
                    "minima are NOT VERIFIED until checked against the charts. The charts are licensed to the "
                    "company: they stay on this PC.")
        tn.setWordWrap(True)
        gtl.addWidget(tn)
        self.tripkit_lbl = QLabel()
        self.tripkit_lbl.setObjectName("Muted")
        self.tripkit_lbl.setWordWrap(True)
        gtl.addWidget(self.tripkit_lbl)
        self.tripkit_dl_btn = QPushButton("Download charts with trip kit link...")
        self.tripkit_dl_btn.clicked.connect(self.download_tripkit)
        tk_open = QPushButton("Open trip kit import...")
        tk_open.clicked.connect(lambda: self.open_tripkit(False))
        gtl.addLayout(hbox(self.tripkit_dl_btn, tk_open, None))
        lay.addWidget(gt)
        gr = QGroupBox("Runway records (OurAirports reference list)")
        grl = QVBoxLayout(gr)
        rn = QLabel("Used only for airports without runways entered in the Airport Database: true heading, length "
                    "and width from OurAirports (public). NOT VERIFIED - a wind result using them is 'check' at best. "
                    "'Import runway records' downloads the current list (no data is sent); without internet, "
                    "download runways.csv from ourairports.com/data on another computer and use 'From file...'.")
        rn.setWordWrap(True)
        grl.addWidget(rn)
        self.runway_lbl = QLabel()
        self.runway_lbl.setObjectName("Muted")
        self.runway_lbl.setWordWrap(True)
        grl.addWidget(self.runway_lbl)
        self.runway_btn = QPushButton("Import Runway Records")
        self.runway_btn.clicked.connect(lambda: self.import_runways())
        self.runway_file_btn = QPushButton("From file...")
        self.runway_file_btn.clicked.connect(lambda: self.import_runways_file())
        grl.addLayout(hbox(self.runway_btn, self.runway_file_btn, None))
        lay.addWidget(gr)
        go = QGroupBox("OM-A rules")
        gol = QVBoxLayout(go)
        on = QLabel("The installer is public, so it carries no OM-A content. On a work computer, import the OM-A rules "
                    "pack (exported on the development computer) or a data backup. Until then every result is UNKNOWN.")
        on.setWordWrap(True)
        gol.addWidget(on)
        self.oma_lbl = QLabel()
        self.oma_lbl.setWordWrap(True)
        gol.addWidget(self.oma_lbl)
        self.oma_import_btn = QPushButton("Import OM-A rules...")
        self.oma_import_btn.clicked.connect(lambda: self.import_oma_rules())
        self.oma_export_btn = QPushButton("Export OM-A rules pack...")
        self.oma_export_btn.clicked.connect(lambda: self.export_oma_rules())
        gol.addLayout(hbox(self.oma_import_btn, self.oma_export_btn, None))
        lay.addWidget(go)
        gb = QGroupBox("Data backup (move to another computer)")
        gbl = QVBoxLayout(gb)
        bn = QLabel("One file with the database (flights, airports, approach minima, rules), the OM-A library and the "
                    "OM-A rules. Trip kit charts are not included: download them again with the trip kit link. The "
                    "file holds company-confidential content - company computers only.")
        bn.setWordWrap(True)
        gbl.addWidget(bn)
        self.backup_btn = QPushButton("Export data backup...")
        self.backup_btn.clicked.connect(lambda: self.export_backup())
        self.restore_btn = QPushButton("Import data backup...")
        self.restore_btn.clicked.connect(lambda: self.import_backup())
        gbl.addLayout(hbox(self.backup_btn, self.restore_btn, None))
        lay.addWidget(gb)
        # operator 2026-12-06: ClearToGo is sold - license key (licensing.py)
        gl = QGroupBox("License")
        gll = QVBoxLayout(gl)
        self.license_lbl = QLabel()
        self.license_lbl.setWordWrap(True)
        gll.addWidget(self.license_lbl)
        self.license_btn = QPushButton("Enter license key...")
        self.license_btn.clicked.connect(lambda: self.enter_license())
        self.code_btn = QPushButton("Copy computer code")
        self.code_btn.clicked.connect(self.copy_computer_code)
        gll.addLayout(hbox(self.license_btn, self.code_btn, None))
        lay.addWidget(gl)
        gu = QGroupBox("Updates")
        gul = QVBoxLayout(gu)
        self.update_lbl = QLabel()
        self.update_lbl.setWordWrap(True)
        gul.addWidget(self.update_lbl)
        # operator 2026-12-05 (as in the SMS application): a newer version is installed at once - no question
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.setObjectName("Primary")
        self.update_btn.setToolTip("Checks for a newer version and, if there is one, installs it at once: a pop-up "
                                   "shows the download and the application restarts. Your data is not changed.")
        self.update_btn.clicked.connect(self.check_updates)
        gul.addLayout(hbox(self.update_btn, None))
        lay.addWidget(gu)
        gs = QGroupBox("Support")
        gsl = QVBoxLayout(gs)
        sl = QLabel("If something does not work, save a diagnostics file and email it to your ClearToGo supplier. It is a "
                    "text file you can read first: versions, license status (not the key), counts of rules and records, "
                    "and recent errors - no OM-A text, flight, weather or NOTAM data.")
        sl.setWordWrap(True)
        gsl.addWidget(sl)
        self.diag_btn = QPushButton("Save diagnostics...")
        self.diag_btn.clicked.connect(lambda: self.save_diagnostics())
        gsl.addLayout(hbox(self.diag_btn, None))
        lay.addWidget(gs)
        g2 = QGroupBox("Demo data")
        g2l = QVBoxLayout(g2)
        n = QLabel("Re-adds any missing FICTIONAL demo airports (XDMA-XDMD), demo aircraft types (DMO1, DMO2) and "
                   "built-in rules. Existing records are never overwritten.")
        n.setWordWrap(True)
        b = QPushButton("Restore missing demo / built-in data")
        b.clicked.connect(self._reseed)
        g2l.addWidget(n)
        g2l.addLayout(hbox(b, None))
        lay.addWidget(g2)
        g3 = QGroupBox("Operational status")
        g3l = QVBoxLayout(g3)
        d = QLabel(DISCLAIMER + "\n\nTime reference: UTC throughout.")
        d.setWordWrap(True)
        g3l.addWidget(d)
        lay.addWidget(g3)
        lay.addStretch(1)
        # credit at the bottom of the page, plain small text (operator 2026-12-26)
        self.credit_lbl = QLabel(f"ClearToGo was made by {AUTHOR}")
        self.credit_lbl.setObjectName("Muted")
        self.credit_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.credit_lbl.setContentsMargins(0, 12, 0, 4)
        lay.addWidget(self.credit_lbl)

    def refresh(self) -> None:
        repo = self.services.repo
        self.lbls["version"].setText(__version__)
        self.lbls["engine"].setText(ENGINE_VERSION)
        self.lbls["data"].setText(str(data_dir()))
        self.lbls["db"].setText(self.services.db_path)
        self.lbls["oma"].setText(str(oma_library_dir()))
        for lbl in self.lbls.values():
            lbl.setToolTip(lbl.text())
        self.lbls["counts"].setText(f"{len(repo.airport_codes())} airports, {len(repo.list_aircraft())} aircraft "
                                    f"types, {len(repo.list_rules())} rules, {len(repo.list_assessments(100000))} "
                                    "assessments")
        folder = tripkit_dir()
        pdfs = [f for f in folder.iterdir() if f.suffix.lower() == ".pdf"] if folder.is_dir() else []
        charts = sum(len(a.charts) for a in repo.list_airports())
        self.tripkit_lbl.setText(f"Trip kit folder: {folder} - {len(pdfs)} trip kit files. Approach Minima "
                                 f"Database: {charts} approaches.")
        self._refresh_oma()
        self._refresh_updates()
        self._refresh_license()
        from ...data.geodata import runway_list_summary
        self.runway_lbl.setText(runway_list_summary())

    # ------------------------------------------------------------------ OM-A rules / backup / updates

    def import_runways(self, fetcher=None) -> bool:
        """Download the current OurAirports runway list (OPR-RWY-001) and use it on this computer."""
        from ...online import runway_fetch
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = (fetcher or runway_fetch.fetch_runways)()
        finally:
            QApplication.restoreOverrideCursor()
        if res.errors:
            QMessageBox.warning(self, "Import runway records", res.errors[0] + chr(10) * 2 + "Nothing was changed. "
                                "Without internet: download runways.csv from ourairports.com/data and use 'From "
                                "file...'.")
            return False
        return self._install_runways(res.data, "downloaded from OurAirports")

    def import_runways_file(self, path: str | None = None) -> bool:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Import runway records", "",
                                                  "OurAirports runways (runways.csv *.csv)")
            if not path:
                return False
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            QMessageBox.warning(self, "Import runway records", f"The file cannot be read: {exc}")
            return False
        return self._install_runways(data, f"file {Path(path).name}")

    def _install_runways(self, data: bytes, source: str) -> bool:
        from ...data.geodata import airport_icaos
        from ...data.runway_ref import RunwayListError, install
        try:
            info = install(data, data_dir(), airport_icaos(), source)
        except (RunwayListError, OSError) as exc:
            QMessageBox.warning(self, "Import runway records", str(exc))
            return False
        self.main.status(f"Runway records imported: {info.text}. Used where no runways are entered - NOT VERIFIED.")
        self.refresh()
        return True

    def _refresh_oma(self) -> None:
        from ...rules.library import oma_source
        rules, _, where = oma_source()
        if where == "missing":
            self.oma_lbl.setText("<b style='color:#c0392b'>OM-A rules NOT imported on this computer</b> - every "
                                 "result is UNKNOWN. Import them with the button below.")
        else:
            oma = sum(1 for r in rules if r.rule_id.startswith("OMA-"))
            self.oma_lbl.setText(f"{oma} OM-A rules loaded ({'built into this source copy' if where == 'built-in' else 'imported pack'}).")
        self.oma_export_btn.setEnabled(where != "missing")

    def import_oma_rules(self, path: str | None = None) -> bool:
        from ...rules.oma_pack import PackError, install_pack
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Import OM-A rules", "", "OM-A rules pack (*.json)")
            if not path:
                return False
        try:
            pack = install_pack(Path(path))
        except (PackError, OSError) as exc:
            QMessageBox.warning(self, "Import OM-A rules", f"Nothing was imported.{chr(10) * 2}{exc}")
            return False
        added = self.services.repo.sync_default_rules()
        from ...data.demo import sync_oma_aircraft
        sync_oma_aircraft(self.services.repo)
        try:  # list corrections in the pack (OPR-APL-001) applied to the stored authorised airports lists
            lists = self.services.repo.reapply_approval_fixes()
        except Exception:
            lists = 0
        self.main.status(f"OM-A rules imported: {pack.summary} ({added} rule changes"
                         + (f", {lists} authorised airports list(s) corrected" if lists else "") + ").")
        self.refresh()
        if hasattr(self.main, "refresh_integrity"):
            self.main.refresh_integrity()
        return True

    def export_oma_rules(self, path: str | None = None) -> bool:
        from ...rules.library import oma_fleet, oma_source
        from ...rules.oma_pack import write_pack
        rules, supersedes, where = oma_source()
        if where == "missing":
            return False
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export OM-A rules pack", "oma_rules.json",
                                                  "OM-A rules pack (*.json)")
            if not path:
                return False
        write_pack(Path(path), rules, supersedes, oma_fleet())
        self.main.status(f"OM-A rules pack saved: {path} - company-confidential, company computers only.")
        return True

    def export_backup(self, path: str | None = None) -> bool:
        from ...data.backup import export_backup
        from ...rules.library import oma_fleet, oma_source
        from ...rules.oma_pack import make_pack
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export data backup", "dispatch-backup.zip", "Backup (*.zip)")
            if not path:
                return False
        rules, supersedes, where = oma_source()
        try:
            info = export_backup(Path(path), data_dir(), Path(self.services.db_path),
                                 oma_pack=make_pack(rules, supersedes, aircraft=oma_fleet()) if where == "built-in" else None,
                                 app_version=__version__)
        except Exception as exc:  # noqa: BLE001 - disk full, locked file, ...
            QMessageBox.warning(self, "Export data backup", f"The backup was not saved.{chr(10) * 2}{exc}")
            return False
        self.main.status(f"Backup saved: {path} ({', '.join(info.contents)}).")
        return True

    def import_backup(self, path: str | None = None, ask: bool = True) -> bool:
        from ...data.backup import BackupError, read_backup, stage_restore
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Import data backup", "", "Backup (*.zip)")
            if not path:
                return False
        try:
            info = read_backup(Path(path))
        except BackupError as exc:
            QMessageBox.warning(self, "Import data backup", f"Nothing was changed.{chr(10) * 2}{exc}")
            return False
        if ask and QMessageBox.question(
                self, "Import data backup",
                info.summary + chr(10) * 2 + "This REPLACES the data on this computer (flights, airports, minima, "
                "rules, OM-A library). The current data is kept in the data folder ('before-restore-...'). "
                "The application restarts to finish. Continue?") != QMessageBox.StandardButton.Yes:
            return False
        try:
            stage_restore(Path(path), data_dir())
        except (BackupError, OSError) as exc:
            QMessageBox.warning(self, "Import data backup", f"Nothing was changed.{chr(10) * 2}{exc}")
            return False
        if ask:
            self._restart()
        return True

    def _restart(self) -> None:
        args = [] if getattr(sys, "frozen", False) else ["-m", "cleartogo"]
        from ...config import program_exe
        exe = str(program_exe())
        if not getattr(sys, "frozen", False) and exe.lower().endswith("python.exe"):
            exe = exe[:-len("python.exe")] + "pythonw.exe"
        QProcess.startDetached(exe, args)
        QApplication.quit()

    def _refresh_license(self) -> None:
        from ... import licensing
        from ...config import data_dir
        st = licensing.installed_status(data_dir())
        if st.valid:
            text = st.text
        elif not licensing.required():
            text = "Running from the source code - no license needed. " + (
                "No license key installed." if not licensing.installed_key(data_dir()) else st.reason)
        else:
            text = st.reason
        self.license_lbl.setText(text + f" Computer code: {licensing.machine_code()}")

    def copy_computer_code(self) -> str:
        from PySide6.QtWidgets import QApplication
        from ... import licensing
        code = licensing.machine_code()
        QApplication.clipboard().setText(code)
        self.main.status(f"Computer code {code} copied - send it to your ClearToGo supplier.")
        return code

    def enter_license(self, key: Optional[str] = None) -> bool:
        """License window; ``key`` given (tests): activate it directly."""
        from ...config import data_dir
        from ..license_dialog import LicenseDialog
        dlg = LicenseDialog(data_dir(), self)
        ok = dlg.activate(key) if key is not None else dlg.exec() == LicenseDialog.DialogCode.Accepted
        self._refresh_license()
        if ok and dlg.status is not None:
            self.main.status(dlg.status.text)
        return bool(ok)

    def save_diagnostics(self, path: str | None = None) -> str | None:
        """Write the diagnostics text file (cleartogo/diagnostics.py); nothing is sent."""
        from datetime import datetime
        from ...diagnostics import report
        if path is None:
            default = Path.home() / "Desktop" / f"ClearToGo-diagnostics-{datetime.now():%Y%m%d-%H%M}.txt"
            path, _ = QFileDialog.getSaveFileName(self, "Save diagnostics", str(default), "Text file (*.txt)")
        if not path:
            return None
        try:
            Path(path).write_text(report(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Save diagnostics", f"The file could not be saved: {exc}")
            return None
        QMessageBox.information(self, "Save diagnostics", f"Saved:\n{path}\n\nOpen it to see what it contains, then "
                                "email it to your ClearToGo supplier.")
        return path

    def check_updates(self) -> None:
        ctl = getattr(self.main, "updates", None)
        if ctl is not None:
            ctl.check(manual=True)

    def _refresh_updates(self) -> None:
        from ...online.app_update import RELEASES_REPO
        ctl = getattr(self.main, "updates", None)
        last = getattr(ctl, "last", None)
        frozen = getattr(sys, "frozen", False)
        self.update_lbl.setText((last.text if last else
                                 ("Checked at start and every hour. 'Check for updates' installs a newer "
                                  "version at once." if frozen else
                                  "This copy runs from the source code: it is updated with git, not by the installer."))
                                + f" Releases: {RELEASES_REPO}")
        self.update_btn.setEnabled(frozen)

    def open_tripkit(self, download: bool):
        """Trip kit import window; with ``download`` the link dialog opens at once (OPR-TKD-001)."""
        from ..tripkit_import_dialog import TripkitImportDialog
        dlg = TripkitImportDialog(self.services, self)
        dlg.finished.connect(lambda *_: self._after_tripkit(dlg))
        dlg.show()
        self._tripkit_dlg = dlg
        if download:
            dlg.start_download()
        return dlg

    # ---- flight packages folder (operator 2026-12-24)
    def _show_packages_folder(self) -> None:
        from ..theme import app_settings
        from .dispatch_flow import PACKAGES_AUTO_KEY, packages_folder
        folder = packages_folder(auto_only=False)
        self.pkg_folder_lbl.setText(f"Folder: {folder}" + ("" if folder and folder.is_dir() else
                                                          "  (does not exist yet - it is created when chosen)"))
        self.pkg_folder_lbl.setToolTip(str(folder))
        self.pkg_auto.blockSignals(True)
        self.pkg_auto.setChecked(str(app_settings().value(PACKAGES_AUTO_KEY, "true")).lower() in ("true", "1"))
        self.pkg_auto.blockSignals(False)

    def _pkg_auto_toggled(self, on: bool) -> None:
        from ..theme import app_settings
        from .dispatch_flow import PACKAGES_AUTO_KEY
        app_settings().setValue(PACKAGES_AUTO_KEY, "true" if on else "false")

    def choose_packages_folder(self, folder: str = "") -> None:
        from ..theme import app_settings
        from .dispatch_flow import PACKAGES_FOLDER_KEY, packages_folder
        if not folder:
            cur = packages_folder(auto_only=False)
            folder = QFileDialog.getExistingDirectory(self, "Flight packages folder", str(cur) if cur else "")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            app_settings().setValue(PACKAGES_FOLDER_KEY, str(Path(folder)))
            self._show_packages_folder()
            self._scan_packages_now()

    def _show_archive_folder(self) -> None:
        from .dispatch_flow import archive_folder
        folder = archive_folder()
        self.arch_folder_lbl.setText(f"Archive folder: {folder}" if folder else "Archive folder: not set")
        self.arch_open_btn.setEnabled(folder is not None)
        self.arch_clear_btn.setEnabled(folder is not None)

    def choose_archive_folder(self, folder: str = "", clear: bool = False) -> None:
        from ..theme import app_settings
        from .dispatch_flow import ARCHIVE_FOLDER_KEY, archive_folder, packages_folder
        if clear:
            app_settings().setValue(ARCHIVE_FOLDER_KEY, "")
            self._show_archive_folder()
            return
        if not folder:
            cur = archive_folder()
            folder = QFileDialog.getExistingDirectory(self, "Archive folder", str(cur) if cur else "")
        if not folder:
            return
        new, pk = Path(folder).resolve(), packages_folder(auto_only=False)
        if pk is not None and (new == pk.resolve() or pk.resolve() in new.parents or new in pk.resolve().parents):
            QMessageBox.warning(self, "Archive folder", "Choose a folder outside the flight packages folder "
                                "(and not one that contains it).")
            return
        new.mkdir(parents=True, exist_ok=True)
        app_settings().setValue(ARCHIVE_FOLDER_KEY, str(new))
        self._show_archive_folder()
        page = self.main.page("Dispatch Flow") if hasattr(self.main, "page") else None
        if page is not None:
            page.refresh_flights()          # flights already archived move now

    def _open_archive_folder(self) -> None:
        import os
        from .dispatch_flow import archive_folder
        folder = archive_folder()
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # noqa: S606 - Windows Explorer on the user's own folder

    def _open_packages_folder(self) -> None:
        import os
        from .dispatch_flow import packages_folder
        folder = packages_folder(auto_only=False)
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # noqa: S606 - Windows Explorer on the user's own folder

    def _scan_packages_now(self) -> None:
        from .dispatch_flow import packages_folder
        page = self.main.page("Dispatch Flow") if hasattr(self.main, "page") else None
        folder = packages_folder(auto_only=False)
        if page is None or folder is None:
            return
        res = page.scan_packages(folder)
        if res is None:
            QMessageBox.information(self, "Flight packages", f"The folder does not exist:\n{folder}")
            return
        lines = [f"New: {', '.join(res.added)}" if res.added else "No new package.",
                 *([f"Updated: {', '.join(res.updated)}"] if res.updated else []),
                 *([f"Still being copied (next look in a minute): {res.waiting}"] if res.waiting else []),
                 *(["Not added:"] + [f"  {s}" for s in res.skipped] if res.skipped else [])]
        QMessageBox.information(self, "Flight packages", "\n".join(lines))

    def download_tripkit(self):
        return self.open_tripkit(True)

    def _after_tripkit(self, dlg) -> None:
        if dlg.saved:
            self.main.status(f"{dlg.saved} approaches imported from the Jeppesen trip kit - NOT VERIFIED until "
                             "checked against the charts.")
        self.refresh()
        for page in getattr(self.main, "pages", []):
            if page is not self and type(page).__name__ == "ApproachMinimaPage" and hasattr(page, "refresh"):
                page.refresh()

    def _reseed(self) -> None:
        res = seed_reference_data(self.services.repo)
        self.main.status(f"Added {res['airports']} airports, {res['aircraft']} aircraft types, {res['rules']} rules.")
        self.refresh()

    def on_theme(self) -> None:
        """Keep the Day / Night choice in step with the active theme."""
        self.theme_group.blockSignals(True)
        for b in self.theme_group.buttons():
            b.setChecked(b.property("mode") == palette.mode())
        self.theme_group.blockSignals(False)

    def _theme_toggled(self, button, checked: bool) -> None:
        if checked:
            self.main.apply_theme(button.property("mode"))
            self.main.status(f"Appearance: {button.text()}.")
