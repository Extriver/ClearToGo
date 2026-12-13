"""Re-check before departure window (operator 2026-12-14): paste the latest TAFs / NOTAMs, compare with the flight's
data, then apply (added to the flight, recalculated) or keep the flight as it is. engine/recheck.py decides nothing:
both results come from the same engine."""

from __future__ import annotations

from html import escape
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSplitter, QTextBrowser,
                               QVBoxLayout, QWidget)

from ..core.enums import Status
from ..engine.flow import RESULT
from ..engine.recheck import Recheck
from ..palette import c as pal, resolve
from .notam_decoder import _chip, _section
from .whatif_dialog import ROLE_LONG, status_chip

KIND_TONE = {"NEW": ("cond", "cond_bg"), "REPLACES": ("cond", "cond_bg"), "CANCELS": ("muted", "unknown_bg"),
             "AMENDED": ("cond", "cond_bg"), "CORRECTED": ("cond", "cond_bg"), "NEW ISSUE": ("muted", "unknown_bg"),
             "ADDED": ("accent", "accent_soft")}


def recheck_html(rc: Recheck, before: tuple[str, Status], after: tuple[str, Status]) -> str:
    worse, better = rc.worse, rc.better
    bad_now = any(a.after == Status.INVALID for a in worse)
    tone = ("invalid", "invalid_bg") if bad_now else ("cond", "cond_bg") if worse else (
        ("valid", "valid_bg") if better else ("accent", "accent_soft"))
    if worse:
        head = (f"{len(worse)} airport{'s' if len(worse) != 1 else ''} worse: " + ", ".join(
            f"{a.icao} {ROLE_LONG.get(a.role, a.role).lower()} {RESULT.get(a.before, '-')} \u2192 "
            f"{RESULT.get(a.after, '-')}" for a in worse[:3]))
    elif better:
        head = "Better: " + ", ".join(f"{a.icao} {RESULT.get(a.before, '-')} \u2192 {RESULT.get(a.after, '-')}"
                                      for a in better[:3])
    else:
        head = "No airport result changes"
    counts = " \u00b7 ".join(x for x in (f"{len(worse)} worse" if worse else "",
                                         f"{len(better)} better" if better else "",
                                         f"{len(rc.unchanged)} unchanged" if rc.unchanged else "") if x)
    flight = (f"Flight: {escape(before[0])} \u2192 {escape(after[0])}" if before[0] != after[0]
              else f"Flight: {escape(after[0])} (unchanged)")
    parts = ["<table width='100%' cellspacing='0' cellpadding='0'><tr>"
             f"<td width='4' style='background-color:var(--{tone[0]});'></td>"
             f"<td style='background-color:var(--{tone[1]}); padding:12px;'><span style='font-size:12pt; "
             f"font-weight:600; color:var(--{tone[0]});'>{escape(head)}</span><br>{escape(counts)} &nbsp;\u00b7&nbsp; "
             f"{flight}</td></tr></table>",
             _section("Airports")]
    rows = ["<tr style='color:var(--muted); font-size:8pt;'><td style='padding:6px 8px;'>AIRPORT</td>"
            "<td style='padding:6px 8px;'>BEFORE</td><td></td><td style='padding:6px 8px;'>NOW</td>"
            "<td style='padding:6px 8px;'>WHAT CHANGED</td></tr>"]
    for a in rc.airports:
        what = ("<br>".join(escape(w) for w in a.what[:4]) if a.what
                else "<span style='color:var(--muted);'>no change</span>")
        rows.append(f"<tr><td style='padding:6px 8px;' valign='top'><b>{escape(a.icao)}</b><br>"
                    f"<span style='color:var(--muted); font-size:8pt;'>{escape(ROLE_LONG.get(a.role, a.role))}</span></td>"
                    f"<td style='padding:6px 8px;' valign='top'>{status_chip(a.before) if a.before else '-'}</td>"
                    f"<td valign='top' style='padding-top:6px;'>→</td>"
                    f"<td style='padding:6px 8px;' valign='top'>{status_chip(a.after) if a.after else '-'}</td>"
                    f"<td style='padding:6px 8px;' valign='top'>{what}</td></tr>")
    parts.append("<table width='100%' cellspacing='0' cellpadding='0' style='border:1px solid var(--border);'>"
                 + "".join(rows) + "</table>")
    if rc.notams:
        parts.append(_section(f"NOTAMs ({len(rc.notams)} new message{'s' if len(rc.notams) != 1 else ''})"))
        items = []
        for n in rc.notams:
            tone_ = ("invalid", "invalid_bg") if n.closure else KIND_TONE.get(n.kind, ("muted", "unknown_bg"))
            ref = f" {n.ref}" if n.ref else ""
            col = "var(--invalid)" if n.closure else "var(--text)"
            items.append(f"<tr><td valign='top'>{_chip(n.kind + ref, *tone_)}</td><td valign='top' nowrap>"
                         f"<b>{escape(n.notam_id)}</b> {escape(n.icao)}</td><td style='color:{col};'>"
                         f"{'&#9679; ' if n.closure else ''}{escape(n.text)}</td></tr>")
        parts.append("<table cellspacing='0' cellpadding='3'>" + "".join(items) + "</table>")
    if rc.tafs:
        parts.append(_section("Weather"))
        items = [f"<tr><td>{_chip(t.kind, *KIND_TONE.get(t.kind, ('muted', 'unknown_bg')))}</td><td><b>{escape(t.icao)}"
                 f"</b> {escape(t.header)}</td><td style='color:var(--muted);'>"
                 f"{('replaces ' + escape(t.replaces)) if t.replaces else ''}</td></tr>" for t in rc.tafs]
        parts.append("<table cellspacing='0' cellpadding='3'>" + "".join(items) + "</table>")
    if not rc.notams and not rc.tafs:
        parts.append("<p style='margin-top:12px; color:var(--muted);'>No new TAF or NOTAM for this flight's airports "
                     "in the pasted text.</p>")
    return "".join(parts)


class RecheckDialog(QDialog):
    """``compare(text) -> html``; ``apply(text)`` adds the text to the flight and recalculates."""

    def __init__(self, title: str, compare: Callable[[str], str], apply: Callable[[str], None],
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Re-check before departure")
        self.resize(1200, 660)
        self._compare, self._apply = compare, apply
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 10)
        lay.addWidget(QLabel(title))
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("<b>Paste the latest TAFs / NOTAMs / SNOWTAMs</b>"))
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText("Any order, several airports. Only this flight's airports are used. Nothing "
                                    "changes in the flight until you press Apply.")
        self.box.setStyleSheet("font-family:Consolas,monospace;")
        ll.addWidget(self.box, 1)
        self.compare_btn = QPushButton("Compare with the flight")
        self.compare_btn.setObjectName("Primary")
        self.compare_btn.clicked.connect(self.run_compare)
        ll.addWidget(self.compare_btn)
        split.addWidget(left)
        self.view = QTextBrowser()
        self.view.setStyleSheet(f"QTextBrowser {{ border:1px solid {pal('border')}; background:{pal('panel')}; "
                                f"padding:14px; }}")
        self.view.setHtml(resolve("<p style='color:var(--muted);'>Paste the new data on the left and press "
                                  "<b>Compare with the flight</b>. The flight is calculated again with the new data "
                                  "added, and every airport is compared with the result before.</p>"))
        split.addWidget(self.view)
        split.setSizes([360, 840])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        note = QLabel("The flight is not changed until you apply the update. Both results are calculated now, with "
                      "the same rules.")
        note.setStyleSheet(f"color:{pal('muted')}; font-size:8pt;")
        row.addWidget(note, 1)
        keep = QPushButton("Keep the flight as it is")
        keep.clicked.connect(self.reject)
        self.apply_btn = QPushButton("Apply to the flight and recalculate")
        self.apply_btn.setObjectName("Primary")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.run_apply)
        row.addWidget(keep)
        row.addWidget(self.apply_btn)
        lay.addLayout(row)
        self._compared = ""

    def run_compare(self) -> None:
        text = self.box.toPlainText()
        if not text.strip():
            return
        self.view.setHtml(resolve(self._compare(text)))
        self._compared = text
        self.apply_btn.setEnabled(True)

    def run_apply(self) -> None:
        if self._compared != self.box.toPlainText():
            self.run_compare()
        self._apply(self.box.toPlainText())
        self.accept()
