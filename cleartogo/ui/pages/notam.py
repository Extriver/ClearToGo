"""NOTAM analysis screen."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...engine.notam_analysis import analyze_notams
from ...parsers.notam import parse_notams
from ..widgets import fill_table, hbox, make_table, page_header


class NotamPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.items = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("NOTAM Analysis",
                                  "Deterministic interpretation of NOTAMs (Q-code first, keyword fallback). "
                                  "Original text is always retained; uninterpretable NOTAMs are flagged for "
                                  "manual review."))
        self.icao = QLineEdit()
        self.icao.setPlaceholderText("ICAO")
        self.icao.setMaximumWidth(80)
        self.ws = QDateTimeEdit(QDateTime.currentDateTimeUtc())
        self.we = QDateTimeEdit(QDateTime.currentDateTimeUtc().addSecs(3 * 3600))
        for w in (self.ws, self.we):
            w.setDisplayFormat("dd MMM yyyy HH:mm 'UTC'")
            w.setCalendarPopup(True)
        btn = QPushButton("Analyse")
        btn.setObjectName("Primary")
        btn.clicked.connect(self.analyse)
        dec = QPushButton("Decode...")
        dec.setToolTip("The pasted NOTAMs in plain language, in a separate window (the original text is kept)")
        dec.clicked.connect(self.decode)
        lay.addLayout(hbox(QLabel("Airport"), self.icao, QLabel("Period"), self.ws, QLabel("-"), self.we,
                           None, dec, btn))
        split = QSplitter(Qt.Orientation.Vertical)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Paste NOTAMs (ICAO format or FAA domestic '!' format)…")
        split.addWidget(self.input)
        self.table = make_table(["ID", "Type", "Locations", "Q-code", "Category", "Conf.", "Validity", "Activity",
                                 "Status", "Review", "Interpretation"])
        self.table.itemSelectionChanged.connect(self._show)
        split.addWidget(self.table)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        split.addWidget(self.detail)
        split.setSizes([180, 300, 200])
        lay.addWidget(split, 1)

    @staticmethod
    def _py(q: QDateTime) -> datetime:
        d, t = q.date(), q.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=timezone.utc)

    def analyse(self) -> None:
        notams = parse_notams(self.input.toPlainText())
        icao = self.icao.text().strip().upper()
        if not icao:
            locs = [loc for n in notams for loc in n.locations]
            icao = locs[0] if locs else ""
        eff = analyze_notams(notams, icao, self._py(self.ws.dateTime()), self._py(self.we.dateTime()))
        self.items = eff.items
        fill_table(self.table, [[i.notam.notam_id, i.notam.notam_type, " ".join(i.notam.locations), i.notam.q_code,
                                 i.notam.category.value, i.notam.confidence, i.notam.validity_text(),
                                 i.activity.value, i.status.value, "YES" if i.notam.requires_manual_review else "",
                                 i.notam.interpretation] for i in self.items], status_cols=(8,))
        # runway / aerodrome closures in red (operator 2026-12-13), as in Dispatch Flow and the decoder
        from PySide6.QtGui import QBrush, QColor
        from ...palette import c as pal
        from ..notam_decoder import CLOSURES
        for r, i in enumerate(self.items):
            if i.notam.category in CLOSURES and i.notam.notam_type != "C":
                for col in range(self.table.columnCount()):
                    it = self.table.item(r, col)
                    if it is not None and col != 8:  # the status column keeps its own colour
                        it.setForeground(QBrush(QColor(pal("invalid"))))
                        it.setBackground(QBrush(QColor(pal("invalid_bg"))))
                        f_ = it.font()
                        f_.setBold(True)
                        it.setFont(f_)
        self.detail.clear()

    def decode(self):
        """NOTAM decoder window for the pasted NOTAMs (operator 2026-12-13), at the NOTAM selected in the table."""
        from ..notam_decoder import NotamDecoderDialog
        text = self.input.toPlainText()
        if not text.strip():
            QMessageBox.information(self, "Decode NOTAMs", "Paste NOTAMs in the box first.")
            return None
        r = self.table.currentRow()
        focus = self.items[r].notam.notam_id if 0 <= r < len(self.items) else ""
        dlg = NotamDecoderDialog(text, self, focus_id=focus)
        self._decoder_dialog = dlg
        dlg.show()
        return dlg

    def _show(self) -> None:
        r = self.table.currentRow()
        if not (0 <= r < len(self.items)):
            return
        i = self.items[r]
        n = i.notam
        lines = [f"NOTAM {n.notam_id}  ({n.format})", f"Category: {n.category.value}  confidence {n.confidence}",
                 f"Interpretation: {n.interpretation}", f"Assessment: {i.status.value} - {i.note}",
                 f"Activity: {i.activity.value} - {i.activity_reason}", f"Validity: {n.validity_text()}",
                 f"Runways: {', '.join(n.runways) or '-'}   Navaids: {', '.join(n.navaids) or '-'}"
                 + (f"   RFF CAT: {n.rff_category}" if n.rff_category is not None else "")]
        if n.review_reasons:
            lines.append("Manual review: " + "; ".join(n.review_reasons))
        if n.messages:
            lines.append("Parser: " + "; ".join(str(m) for m in n.messages))
        lines += ["", "Original text:", n.raw]
        self.detail.setPlainText("\n".join(lines))
