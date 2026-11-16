"""METAR / TAF decoder."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...parsers.metar import parse_metar
from ...parsers.taf import parse_taf
from ..widgets import hbox, page_header


class WeatherPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Weather",
                                  "Decode METAR/TAF text with the application's deterministic parsers. "
                                  "Automatic retrieval from an authorised source is planned for Phase 3."))
        self.kind = QComboBox()
        self.kind.addItems(["Auto-detect", "METAR", "TAF"])
        self.ref = QDateTimeEdit(QDateTime.currentDateTimeUtc())
        self.ref.setDisplayFormat("dd MMM yyyy HH:mm 'UTC'")
        self.ref.setToolTip("Reference time used to resolve day/time groups (normally the retrieval time).")
        self.win_start = QDateTimeEdit(QDateTime.currentDateTimeUtc())
        self.win_end = QDateTimeEdit(QDateTime.currentDateTimeUtc().addSecs(3 * 3600))
        for w in (self.win_start, self.win_end):
            w.setDisplayFormat("dd MMM HH:mm 'UTC'")
        btn = QPushButton("Decode")
        btn.setObjectName("Primary")
        btn.clicked.connect(self.decode)
        lay.addLayout(hbox(QLabel("Type"), self.kind, QLabel("Reference time"), self.ref, None, btn))
        lay.addLayout(hbox(QLabel("TAF window"), self.win_start, QLabel("-"), self.win_end, None))
        split = QSplitter(Qt.Orientation.Vertical)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Paste one or more METARs / TAFs (several airports allowed)…")
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        split.addWidget(self.input)
        split.addWidget(self.output)
        split.setSizes([180, 520])
        lay.addWidget(split, 1)

    @staticmethod
    def _py(q: QDateTime) -> datetime:
        d, t = q.date(), q.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=timezone.utc)

    def decode(self) -> None:
        text = self.input.toPlainText().strip()
        if not text:
            return
        from ...parsers.briefing import _blocks
        blocks = [raw for k, raw in _blocks(text) if k in ("METAR", "TAF")]
        if len(blocks) > 1:  # several reports / airports pasted: decode each one
            sections = []
            for raw in blocks:
                sections.append("=" * 90 + "\n" + raw + "\n" + "-" * 90 + "\n" + self._decode_one(raw))
            self.output.setPlainText(f"{len(blocks)} reports decoded\n\n" + "\n\n".join(sections))
            return
        self.output.setPlainText(self._decode_one(text))

    def _decode_one(self, text: str) -> str:
        kind = self.kind.currentText()
        if kind == "Auto-detect":
            first = text.split()[0].upper()
            # a TAF has a DDHH/DDHH validity group; a METAR does not
            kind = "TAF" if first == "TAF" or re.search(r"\b\d{4}/\d{4}\b", text) else "METAR"
        ref = self._py(self.ref.dateTime())
        out: list[str] = []
        if kind == "METAR":
            m = parse_metar(text, ref)
            out += m.summary_lines()
            age = m.age_minutes(datetime.now(timezone.utc))
            if age is not None:
                out.append(f"Age now: {age:.0f} min")
            msgs = m.messages
        else:
            t = parse_taf(text, ref)
            out += t.summary_lines()
            ws, we = self._py(self.win_start.dateTime()), self._py(self.win_end.dateTime())
            if we <= ws:
                we = ws + timedelta(hours=1)
            out.append("")
            out.append(f"Periods applicable {ws:%d %H:%MZ} - {we:%d %H:%MZ}:")
            if not t.covers(ws, we):
                out.append("  ! TAF validity does not fully cover this window")
            for p in t.periods_overlapping(ws, we):
                tag = f"{'TEMPORARY' if p.is_temporary else 'PREVAILING'}"
                ceil, known = p.conditions.ceiling
                c = "none" if ceil is None and known else (f"{ceil} ft" if known else "UNKNOWN")
                out.append(f"  {tag:<10} {p.source_label:<12} {p.start:%d/%H%MZ}-{p.end:%d/%H%MZ}  "
                           f"{p.conditions.describe()}  | ceiling {c}")
            msgs = t.messages
        out.append("")
        out.append("Parser messages:" if msgs else "Parser messages: none")
        out += [f"  {m}" for m in msgs]
        return "\n".join(out)
