"""Reference (redesign 2026-12-24, operator): databases, OM-A, rules and the single-airport tools in one place, so the
rail keeps five entries. Also the rules still waiting for OM-A content and the information required (moved here from
the old Home page) and the disclaimer."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from ... import DISCLAIMER
from ...core.enums import VerificationStatus
from ...palette import c as pal

GROUPS = [
    ("AIRPORTS & MINIMA", [
        ("Airport Database", "Airports, runways, approaches and authorisations",
         '<path d="M4 20h16M7 20V9l5-5 5 5v11"/><path d="M10 20v-4h4v4"/>'),
        ("Approach Minima", "Published minima per airport (Jeppesen entries, trip kit import)",
         '<path d="M3 20l7-7 4 4 7-9"/><path d="M15 8h6v6"/>'),
    ]),
    ("OM-A & RULES", [
        ("OM-A Library", "The registered OM-A and its pages",
         '<path d="M5 4h11l3 3v13H5z"/><path d="M8 10h8M8 14h8M8 18h5"/>'),
        ("Operational Rules", "Every rule with its source, chapter and revision",
         '<path d="M4 6h16M4 12h16M4 18h10"/><circle cx="18" cy="18" r="2"/>'),
    ]),
    ("TOOLS", [
        ("NOTAM Analysis", "Decode and classify NOTAMs on their own",
         '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17v.5"/>'),
        ("EDTO Assessment", "EDTO check of single airports",
         '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
        ("Flight Assessment", "The previous flight check page (classic) and the demo scenario",
         '<path d="M9 4h6v3H9z"/><path d="M7 5H5v16h14V5h-2"/><path d="M8 13l3 3 5-6"/>'),
        ("Assessment History", "Saved Flight Assessment results",
         '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/>'),
    ]),
]


class RefTile(QPushButton):
    def __init__(self, title: str, sub: str, icon: str):
        super().__init__()
        self.setObjectName("RefTile")
        self.icon_paths = icon
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(64)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        self.ico = QLabel()
        self.ico.setFixedSize(QSize(24, 24))
        lay.addWidget(self.ico)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        t = QLabel(title)
        t.setObjectName("TileTitle")
        s = QLabel(sub)
        s.setObjectName("TileSub")
        s.setWordWrap(True)
        tv.addWidget(t)
        tv.addWidget(s)
        lay.addLayout(tv, 1)
        for w in (self.ico, t, s):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(title)
        self.restyle()

    def restyle(self) -> None:
        from ..main_window import svg_icon
        self.ico.setPixmap(svg_icon(self.icon_paths, pal("accent"), 22))


class ReferencePage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        sa.setWidget(inner)
        outer.addWidget(sa)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)
        title = QLabel("Reference")
        title.setObjectName("PageTitle")
        lay.addWidget(title)
        self.tiles: dict[str, RefTile] = {}
        for head, items in GROUPS:
            h = QLabel(head)
            h.setObjectName("ListHead")
            lay.addSpacing(4)
            lay.addWidget(h)
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(12)
            for i, (name, sub, icon) in enumerate(items):
                t = RefTile(name, sub, icon)
                t.clicked.connect(lambda _c=False, n=name: self.main.navigate(n))
                grid.addWidget(t, i // 3, i % 3)
                self.tiles[name] = t
            for c in range(3):
                grid.setColumnStretch(c, 1)
            lay.addLayout(grid)

        lay.addSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.rules_card, self.rules_lbl = self._card("RULES WAITING FOR YOU")
        self.required_card, _ = self._card("INFORMATION REQUIRED FROM YOU")
        self.required = QListWidget()
        self.required.setObjectName("PlainList")
        self.required.setWordWrap(True)
        self.required.setMinimumHeight(140)
        self.required_card.layout().addWidget(self.required, 1)
        self.rules_card.layout().addStretch(1)
        self.required_card.layout().itemAt(1).widget().hide()
        row.addWidget(self.rules_card, 1)
        row.addWidget(self.required_card, 2)
        lay.addLayout(row)
        disc = QLabel(DISCLAIMER)
        disc.setObjectName("Muted")
        disc.setWordWrap(True)
        lay.addWidget(disc)
        lay.addStretch(1)

    @staticmethod
    def _card(title: str):
        card = QFrame()
        card.setObjectName("HomeCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        h = QLabel(title)
        h.setObjectName("ListHead")
        v.addWidget(h)
        lbl = QLabel("")
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        v.addWidget(lbl, 0, Qt.AlignmentFlag.AlignTop)
        return card, lbl

    def refresh(self) -> None:
        rules = self.services.repo.list_rules()
        pending = [r for r in rules if r.verification_status == VerificationStatus.PLACEHOLDER]
        demo = [r for r in rules if r.verification_status == VerificationStatus.DEMO]
        self.rules_lbl.setText(f"<span style='font-size:20pt; font-weight:700; color:{pal('cond')}'>"
                               f"{len(pending) + len(demo)}</span><br>{len(pending)} pending OM-A content · "
                               f"{len(demo)} demo parameters<br><span style='color:{pal('muted')}'>Open "
                               "Operational Rules to complete them.</span>")
        self.required.clear()
        self.required.addItem("OM-A (PDF) - all applicable chapters and current revision. Register it in OM-A Library.")
        for r in pending + demo:
            if r.required_information:
                self.required.addItem(f"[{r.rule_id}] {r.required_information}")

    def on_theme(self) -> None:
        for t in self.tiles.values():
            t.restyle()
        self.refresh()


__all__ = ["ReferencePage"]
