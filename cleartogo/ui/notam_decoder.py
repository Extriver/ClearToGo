"""NOTAM decoder window (operator 2026-12-13): every NOTAM as received (unchanged, the authority) and, next to it,
the same NOTAM in plain language (parsers/notam_decode.py - for reading only, never used by the assessment).
Runway / aerodrome closures are shown in red."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSplitter,
                               QTextBrowser, QVBoxLayout, QWidget)

from ..palette import c as pal, resolve
from ..parsers.notam import NotamCategory, parse_notams
from ..parsers.notam_decode import Decoded, decode

CLOSURES = (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE)
READ_ONLY_NOTE = ("Plain-language version for reading only. The original NOTAM is the authority; ClearToGo's checks "
                  "use the original text. Words the decoder does not know are shown as written and underlined.")


def is_closure(d: Decoded) -> bool:
    return d.notam.category in CLOSURES and d.notam.notam_type != "C"


def _text_html(d: Decoded) -> str:
    out = []
    first = True
    for w in d.text:
        if first and w.text.strip() and w.known:
            w = type(w)(w.text[:1].upper() + w.text[1:], w.original, w.known)
        if w.text.strip():
            first = False
        if not w.known:
            out.append(f"<span style='text-decoration:underline; color:var(--review);' "
                       f"title='not decoded - as written'>{escape(w.text)}</span>")
        elif w.original and w.original != w.text:
            out.append(f"<span title='{escape(w.original)}'>{escape(w.text)}</span>")
        else:
            out.append(escape(w.text))
    return "".join(out).strip()


def title_html(d: Decoded) -> str:
    colour = "var(--invalid)" if is_closure(d) else "var(--text)"
    badge = ("<span style='background:var(--invalid); color:var(--badge_text); font-weight:bold;'>&nbsp;CLOSED&nbsp;"
             "</span>&nbsp; " if is_closure(d) else "")
    if d.notam.notam_type == "C":
        badge = ("<span style='background:var(--na); color:var(--badge_text); font-weight:bold;'>&nbsp;CANCELLED&nbsp;"
                 "</span>&nbsp; ")
    return f"{badge}<b style='color:{colour};'>{escape(d.title)}</b>"


def original_html(d: Decoded) -> str:
    return ("<div style='font-family:Consolas,monospace; white-space:pre-wrap; background:var(--panel2); "
            f"border:1px solid var(--border); padding:6px;'>{escape(d.notam.raw.strip())}</div>")


def decoded_html(d: Decoded) -> str:
    bg = "var(--invalid_bg)" if is_closure(d) else "var(--panel)"
    rows = "".join(f"<tr><td style='color:var(--muted); padding-right:10px;' valign='top' nowrap>{escape(k)}</td>"
                   f"<td>{escape(v)}</td></tr>" for k, v in d.lines)
    status = d.when_status
    st_col = ("var(--invalid)" if status.startswith("in force") and is_closure(d) else
              "var(--muted)" if status.startswith("valid") else
              "var(--valid)" if status.startswith("ended") or status == "cancellation" else "var(--text)")
    unknown = (f"<p style='color:var(--review); font-size:small;'>Not decoded (as written): "
               f"{escape(', '.join(d.unknown_words))}</p>" if d.unknown_words else "")
    review = ""
    if d.notam.requires_manual_review or d.notam.confidence == "LOW":
        review = ("<p style='color:var(--review);'><b>ClearToGo could not interpret this NOTAM automatically - read it "
                  "and decide (manual review).</b></p>")
    parts = [f"<a name='notam-{escape(d.notam.notam_id)}'></a>",
             f"<p style='font-size:large; margin-bottom:2px;'>{title_html(d)}</p>",
             f"<p style='color:{st_col}; margin-top:0;'><b>{escape(status[:1].upper() + status[1:])}</b></p>"]
    parts.append("<p style='color:var(--muted); margin-bottom:2px;'>ORIGINAL (as received)</p>" + original_html(d))
    parts += ["<p style='color:var(--muted); margin-bottom:2px;'>IN PLAIN LANGUAGE</p>",
              f"<table width='100%' cellspacing='0' cellpadding='8' style='background:{bg}; border:1px solid "
              f"var(--border);'><tr><td><p style='font-size:medium; font-weight:bold;'>{_text_html(d)}</p>"
              f"<table cellspacing='0' cellpadding='2'>{rows}</table>{unknown}{review}</td></tr></table>"]
    return "".join(parts)


class NotamDecoderDialog(QDialog):
    """NOTAMs listed on the left (closures in red); the selected one on the right: as received, then in plain
    language (operator 2026-12-13: list + detail)."""

    def __init__(self, raw_text: str, parent: Optional[QWidget] = None, focus_id: str = "",
                 airport_name: Optional[Callable[[str], Optional[str]]] = None, title: str = "NOTAM decoder",
                 now: Optional[datetime] = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1150, 720)
        now = now or datetime.now(timezone.utc)
        self.decoded = [decode(n, now, airport_name) for n in parse_notams(raw_text)]
        lay = QVBoxLayout(self)
        note = QLabel(READ_ONLY_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{pal('muted')};")
        lay.addWidget(note)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setSpacing(3)
        self.list.setWordWrap(True)
        for d in self.decoded:
            it = QListWidgetItem(f"{d.notam.notam_id or '?'}   {' '.join(d.notam.locations)}\n{d.title}")
            if is_closure(d):
                it.setForeground(QColor(pal("invalid")))
                it.setText("\u25cf " + it.text())
            self.list.addItem(it)
        self.list.currentRowChanged.connect(self._show)
        split.addWidget(self.list)
        split.addWidget(self.view)
        split.setSizes([330, 820])
        lay.addWidget(split, 1)
        if not self.decoded:
            self.view.setHtml(resolve("<p style='color:var(--muted);'>No NOTAM found in the text.</p>"))
        else:
            self.list.setCurrentRow(next((i for i, d in enumerate(self.decoded) if d.notam.notam_id == focus_id), 0))
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    @property
    def current(self) -> Optional[Decoded]:
        i = self.list.currentRow()
        return self.decoded[i] if 0 <= i < len(self.decoded) else None

    def _show(self, i: int) -> None:
        if 0 <= i < len(self.decoded):
            self.view.setHtml(resolve(decoded_html(self.decoded[i])))
