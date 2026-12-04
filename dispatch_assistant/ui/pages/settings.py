"""Settings / about."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFormLayout, QGroupBox, QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget

from ... import DISCLAIMER, ENGINE_VERSION, __version__
from ...config import data_dir, oma_library_dir, tripkit_dir
from ... import palette
from ...data.demo import seed_reference_data
from ..widgets import hbox, page_header


class SettingsPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Settings", "Application configuration and data locations."))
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
        lay.addWidget(ga)
        g = QGroupBox("Application")
        f = QFormLayout(g)
        self.lbls = {k: QLabel() for k in ("version", "engine", "data", "db", "oma", "counts")}
        for lbl in self.lbls.values():
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow("Version", self.lbls["version"])
        f.addRow("Engine", self.lbls["engine"])
        f.addRow("Data directory", self.lbls["data"])
        f.addRow("Database", self.lbls["db"])
        f.addRow("OM-A library folder", self.lbls["oma"])
        f.addRow("Contents", self.lbls["counts"])
        lay.addWidget(g)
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

    def refresh(self) -> None:
        repo = self.services.repo
        self.lbls["version"].setText(__version__)
        self.lbls["engine"].setText(ENGINE_VERSION)
        self.lbls["data"].setText(str(data_dir()))
        self.lbls["db"].setText(self.services.db_path)
        self.lbls["oma"].setText(str(oma_library_dir()))
        self.lbls["counts"].setText(f"{len(repo.airport_codes())} airports, {len(repo.list_aircraft())} aircraft "
                                    f"types, {len(repo.list_rules())} rules, {len(repo.list_assessments(100000))} "
                                    "assessments")
        folder = tripkit_dir()
        pdfs = [f for f in folder.iterdir() if f.suffix.lower() == ".pdf"] if folder.is_dir() else []
        charts = sum(len(a.charts) for a in repo.list_airports())
        self.tripkit_lbl.setText(f"Trip kit folder: {folder} - {len(pdfs)} trip kit files. Approach Minima "
                                 f"Database: {charts} approaches.")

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
