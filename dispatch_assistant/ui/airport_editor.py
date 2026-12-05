"""Quick manual entry of airport data, runways and approach minima (one dialog).

Minima are entered by the dispatcher from the approved charts (Jeppesen). The record is saved to the airport
database and reused for later flights. Nothing is filled in automatically.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.models import APPROACH_CATEGORIES, AirportInfo, Approach, Runway, default_approach_category

RWY_RE = re.compile(r"^\d{2}[LCR]?$")
RWY_COLS = ["RWY *", "Length m *", "Width m", "LDA m", "TORA m", "True hdg (opt.)", "Lighting (e.g. HIRL CL RCLM)"]
APP_COLS = ["RWY *", "Type *", "OM-A category", "DH/MDH ft *", "Vis/RVR m *", "Navaid idents", "Alt. minima auth (Y/N)",
            "ILS: G/S out MDH ft", "ILS: G/S out vis m"]
TYPES = ["ILS", "LOC", "GLS", "RNP", "VOR", "NDB", "CIRCLING"]


def _int(text: str, name: str, required: bool) -> Optional[int]:
    t = text.strip()
    if not t:
        if required:
            raise ValueError(f"{name} is required")
        return None
    try:
        return int(float(t))
    except ValueError:
        raise ValueError(f"{name}: '{t}' is not a number") from None


class AirportEditorDialog(QDialog):
    def __init__(self, services, icao: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.services = services
        self.icao = icao.upper()
        self.setWindowTitle(f"Airport data & minima - {self.icao}")
        self.resize(1000, 820)
        existing = services.repo.get_airport(self.icao, reference_runways=False)  # only entered runways
        self.existing = existing
        lay = QVBoxLayout(self)
        note = QLabel("Enter runways and approach minima from the approved charts (Jeppesen). Fields marked * are "
                      "needed for the assessment. True heading is optional - if empty, the runway number x 10 is used "
                      "and wind results are marked CONDITIONAL. For ILS approaches also enter the G/S out (LOC) minima "
                      "- they are used for alternate planning (OM-A 10.1.5.4, CAT I row). The data is saved for later "
                      "flights.")
        note.setWordWrap(True)
        note.setObjectName("Banner")
        lay.addWidget(note)
        if existing and existing.type_approvals:
            lay.addWidget(QLabel("Authorised for: " + ", ".join(sorted(existing.type_approvals))))

        g = QGroupBox("Airport")
        f = QFormLayout(g)
        self.name = QLineEdit(existing.name if existing and not existing.reference_stub else "")
        self.country = QLineEdit(existing.country if existing else "")
        self.country.setToolTip("Used only for OM-A 'USA only' / 'Canada only' provisions.")
        self.elev = QLineEdit("" if not existing or existing.elevation_ft is None else str(existing.elevation_ft))
        self.hours = QLineEdit(existing.operating_hours if existing and existing.operating_hours else "H24")
        self.hours.setToolTip("H24 or HHMM-HHMM (UTC)")
        self.rff = QSpinBox()
        self.rff.setRange(0, 10)
        self.rff.setSpecialValueText("unknown")
        self.rff.setValue((existing.rff_category or 0) if existing else 0)
        self.cat = QComboBox()
        self.cat.addItems(["", "A", "B", "C"])
        self.cat.setCurrentText(existing.oma_category if existing else "")
        self.source = QLineEdit(existing.data_source if existing and existing.data_source and not existing.reference_stub
                                else f"Manual entry (dispatcher) {datetime.now(timezone.utc):%d %b %Y}")
        for label, w in (("Name *", self.name), ("Country", self.country), ("Elevation ft", self.elev),
                         ("Operating hours (UTC)", self.hours), ("RFF category *", self.rff),
                         ("OM-A category (A/B/C)", self.cat), ("Data source / chart date", self.source)):
            f.addRow(label, w)
        lay.addWidget(g)

        self.rwy = self._table("Runways", RWY_COLS, lay)
        for r in (existing.runways if existing else []):
            self._add_row(self.rwy, [r.designator, r.length_m, r.width_m, r.lda_m, r.tora_m, r.true_heading_deg,
                                     r.lighting])
        self.app = self._table("Approaches / minima", APP_COLS, lay)
        for a in (existing.approaches if existing else []):
            self._add_row(self.app, [a.runway, a.approach_type, a.category, a.minimum_height_ft,
                                     a.minimum_visibility_m, ", ".join(a.required_navaids),
                                     "Y" if a.alternate_minima_authorized else "N"])

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _table(self, title: str, cols: list[str], lay) -> QTableWidget:
        g = QGroupBox(title)
        v = QVBoxLayout(g)
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.horizontalHeader().setStretchLastSection(True)
        t.verticalHeader().setVisible(False)
        t.setMinimumHeight(150)
        add = QPushButton("Add row")
        add.clicked.connect(lambda: self._add_row(t, [""] * len(cols)))
        rem = QPushButton("Remove selected")
        rem.clicked.connect(lambda: [t.removeRow(i.row()) for i in sorted(t.selectedIndexes(), key=lambda x: -x.row())])
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(t)
        lay.addWidget(g, 1)
        return t

    @staticmethod
    def _add_row(t: QTableWidget, values: list) -> None:
        r = t.rowCount()
        t.insertRow(r)
        for c, v in enumerate(values):
            t.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))

    @staticmethod
    def _cell(t: QTableWidget, r: int, c: int) -> str:
        it = t.item(r, c)
        return it.text().strip() if it else ""

    def build(self) -> AirportInfo:
        if not self.name.text().strip():
            raise ValueError("Airport name is required")
        runways: list[Runway] = []
        for r in range(self.rwy.rowCount()):
            vals = [self._cell(self.rwy, r, c) for c in range(len(RWY_COLS))]
            if not any(vals):
                continue
            d = vals[0].upper()
            if not RWY_RE.match(d):
                raise ValueError(f"Runway row {r + 1}: designator '{vals[0]}' must look like 09, 27L ...")
            hdg = vals[5].strip()
            runways.append(Runway(d, float(hdg) if hdg else None, _int(vals[1], f"RWY {d} length", True),
                                  _int(vals[2], f"RWY {d} width", False), _int(vals[4], f"RWY {d} TORA", False), None,
                                  None, _int(vals[3], f"RWY {d} LDA", False), "", vals[6]))
        codes = {rw.designator for rw in runways}
        approaches: list[Approach] = []
        for r in range(self.app.rowCount()):
            vals = [self._cell(self.app, r, c) for c in range(len(APP_COLS))]
            if not any(vals):
                continue
            rw, typ, cat = vals[0].upper(), vals[1].upper(), vals[2].upper()
            if not typ:
                raise ValueError(f"Approach row {r + 1}: type is required ({', '.join(TYPES)})")
            if typ != "CIRCLING" and rw not in codes:
                raise ValueError(f"Approach row {r + 1}: runway '{rw}' is not in the runway table")
            cat = cat or default_approach_category(typ)
            if cat not in APPROACH_CATEGORIES:
                raise ValueError(f"Approach row {r + 1}: category must be one of {', '.join(APPROACH_CATEGORIES)}")
            navs = [x.strip().upper() for x in vals[5].split(",") if x.strip()]
            auth = vals[6].upper() != "N"
            approaches.append(Approach(
                rw, typ, f"{typ} RWY {rw}" if typ != "CIRCLING" else "CIRCLING",
                _int(vals[3], f"approach row {r + 1} DH/MDH", True), _int(vals[4], f"approach row {r + 1} vis/RVR", True),
                navs, cat in ("CAT I", "CAT II", "CAT III"), cat, auth))
            # ILS G/S-out (localizer only) minima -> non-precision approach on the same runway (Q5)
            gh = _int(vals[7], f"approach row {r + 1} G/S out MDH", False) if len(vals) > 7 else None
            gv = _int(vals[8], f"approach row {r + 1} G/S out vis", False) if len(vals) > 8 else None
            if (gh is None) != (gv is None):
                raise ValueError(f"Approach row {r + 1}: enter both G/S out MDH and visibility, or neither")
            if gh is not None:
                if typ != "ILS":
                    raise ValueError(f"Approach row {r + 1}: G/S out minima apply to ILS rows only")
                approaches.append(Approach(rw, "LOC", f"ILS RWY {rw} (G/S OUT)", gh, gv, navs, False, "NPA", auth))
        ex = self.existing
        return AirportInfo(
            icao=self.icao, name=self.name.text().strip(), iata=ex.iata if ex else "",
            country=self.country.text().strip(), jurisdiction=ex.jurisdiction if ex and not ex.reference_stub else "",
            elevation_ft=_int(self.elev.text(), "Elevation", False), latitude=ex.latitude if ex else None,
            longitude=ex.longitude if ex else None, operating_hours=self.hours.text().strip().upper(),
            rff_category=self.rff.value() or None, runways=runways, approaches=approaches, is_demo=False,
            data_source=self.source.text().strip() or "Manual entry (dispatcher)",
            notes=ex.notes if ex and not ex.reference_stub else "", oma_category=self.cat.currentText(),
            authorized_uses=list(ex.authorized_uses) if ex else [], isolated=ex.isolated if ex else False,
            us_special_pic=ex.us_special_pic if ex else False)

    def _save(self) -> None:
        try:
            info = self.build()
        except ValueError as exc:
            QMessageBox.warning(self, "Check the data", str(exc))
            return
        self.services.repo.save_airport(info)
        self.accept()
