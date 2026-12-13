"""'What would make it valid' window (operator 2026-12-14). Shows engine/whatif.py results; changes nothing."""

from __future__ import annotations

from html import escape
from typing import Callable, Optional

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from ..core.enums import Status
from ..engine.flow import RESULT
from ..engine.whatif import WhatIf
from ..palette import c as pal, resolve
from .notam_decoder import _chip, _grid, _section

TONE = {Status.VALID: ("valid", "valid_bg"), Status.CONDITIONAL: ("cond", "cond_bg"),
        Status.INVALID: ("invalid", "invalid_bg"), Status.UNKNOWN: ("unknown", "unknown_bg")}
ROLE_LONG = {"DEP": "Departure", "DEST": "Destination", "ALTN": "Destination alternate", "T/O ALTN": "Take-off alternate",
             "EDTO": "EDTO airport", "60 MIN": "60-min en-route airport"}


def status_chip(s: Optional[Status], text: str = "") -> str:
    if s is None:
        return _chip(text or "INFORMATION", "muted", "unknown_bg")
    return _chip(text or RESULT.get(s, s.value), *TONE.get(s, ("muted", "unknown_bg")))


def whatif_html(w: WhatIf, name: str = "", window: str = "") -> str:
    fg, bg = TONE.get(w.status, ("muted", "unknown_bg"))
    head = ("<table width='100%' cellspacing='0' cellpadding='0'><tr><td>"
            f"<span style='font-size:13pt; font-weight:bold;'>{escape(w.icao)}</span>&nbsp;&nbsp;"
            f"<span style='color:var(--muted);'>{escape(' · '.join(x for x in (name, ROLE_LONG.get(w.role, w.role), window) if x))}"
            f"</span></td><td align='right'>{status_chip(w.status)}</td></tr></table>")
    if w.status == Status.VALID:
        return head + "<p style='margin-top:14px;'>This airport is suitable - nothing to change.</p>"
    if w.figures and w.figures.short:
        title = "Forecast below the planning minimum"
    else:
        title = (w.why[0] if w.why else (w.to_check[0] if w.to_check else RESULT.get(w.status, "")))
        if len(title) > 110:
            title = title[:107].rsplit(" ", 1)[0] + "..."
    parts = [head, f"<p style='margin-top:12px; margin-bottom:8px; font-size:13pt; font-weight:600; "
                   f"color:var(--{fg});'>{escape(title)}</p>"]
    rows = []
    if w.figures and w.figures.required:
        rows.append(("Required", f"<b>{escape(w.figures.required)}</b> <span style='color:var(--muted);'>"
                                 f"({escape(w.figures.table)})</span>"))
        if w.figures.forecast:
            rows.append(("Worst forecast", f"<b>{escape(w.figures.forecast)}</b> <span style='color:var(--muted);'>"
                                           "(in the window, TEMPO / PROB included)</span>"))
        if w.figures.short:
            rows.append(("Short by", f"<b style='color:var(--invalid);'>{escape(', '.join(w.figures.short))}</b>"))
    body = _grid(rows) if rows else ""
    shown = w.why[:3] if title != (w.why[0] if w.why else None) else w.why[1:4]
    why = "".join(f"<li>{escape(x)}</li>" for x in shown)
    if why:
        body += f"<ul style='margin-top:6px;'>{why}</ul>"
    if w.to_check:
        body += ("<p style='margin-top:6px; color:var(--muted);'>To check: "
                 + escape("; ".join(w.to_check[:3])) + ("..." if len(w.to_check) > 3 else "") + "</p>")
    if body:
        parts.append("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                     f"<td width='4' style='background-color:var(--{fg});'></td>"
                     f"<td style='background-color:var(--{bg}); padding:12px;'>{body}</td></tr></table>")
    parts.append(_section("What would make it valid"))
    if not w.options:
        parts.append("<p style='color:var(--muted);'>No change found that ClearToGo can test - see the Checks tab "
                     "for what is missing.</p>")
    else:
        rows = []
        for k, o in enumerate(w.options, 1):
            right = ("<a href='suggest' style='color:var(--accent);'>Suggest airports…</a>" if o.action == "suggest"
                     else status_chip(o.status) if o.status is not None else "")
            rows.append(f"<tr><td width='28' valign='top' style='padding:8px 0;'>{_chip(str(k), 'accent', 'accent_soft')}"
                        f"</td><td valign='top' style='padding:8px 6px; border-bottom:1px solid var(--border);'>"
                        f"<b>{escape(o.title)}</b><br><span style='color:var(--muted);'>{escape(o.text)}</span></td>"
                        f"<td align='right' valign='top' style='padding:8px 0; border-bottom:1px solid var(--border);'>"
                        f"{right}</td></tr>")
        parts.append("<table width='100%' cellspacing='0' cellpadding='0'>" + "".join(rows) + "</table>")
    parts.append("<p style='margin-top:14px; color:var(--muted); font-size:8pt;'>Suggestions only - each one is the "
                 "same calculation run again with that single change (same rules, data and time). Nothing is changed "
                 "until you change the flight.</p>")
    return "".join(parts)


class WhatIfDialog(QDialog):
    def __init__(self, w: WhatIf, parent: Optional[QWidget] = None, name: str = "", window: str = "",
                 suggest: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        self.setWindowTitle(f"What would make it valid - {w.icao}")
        self.resize(980, 640)
        self.w = w
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 10)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setStyleSheet(f"QTextBrowser {{ border:1px solid {pal('border')}; background:{pal('panel')}; "
                                f"padding:14px; }}")
        self.view.setHtml(resolve(whatif_html(w, name, window)))
        self._suggest = suggest
        self.view.anchorClicked.connect(self._link)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    def _link(self, url) -> None:
        if url.toString() == "suggest" and self._suggest:
            self.accept()
            self._suggest()


__all__ = ["WhatIfDialog", "whatif_html", "QLabel"]
