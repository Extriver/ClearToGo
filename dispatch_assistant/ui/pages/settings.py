"""Settings / about."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFormLayout, QGroupBox, QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget

from ... import DISCLAIMER, ENGINE_VERSION, __version__
from ...config import data_dir, oma_library_dir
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
