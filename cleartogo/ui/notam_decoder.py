"""NOTAM decoder window (operator 2026-12-13): every NOTAM as received (unchanged, the authority) and, next to it,
the same NOTAM in plain language (parsers/notam_decode.py - for reading only, never used by the assessment).
Runway / aerodrome closures are shown in red."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Callable, Optional

from PySide6.QtCore import Qt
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
    for w in d.text:
        if not w.known:
            out.append(f"<span style='text-decoration:underline; color:var(--review);' "
                       f"title='not decoded - as written'>{escape(w.text)}</span>")
        elif w.meaning:
            out.append(f"<span title='{escape(w.meaning)}'>{escape(w.text)}</span>")
        elif w.original and w.original != w.text:
            out.append(f"<span title='{escape(w.original)}'>{escape(w.text)}</span>")
        else:
            out.append(escape(w.text))
    return "".join(out).strip()


def _chip(text: str, fg: str, bg: str) -> str:
    return (f"<span style='background-color:var(--{bg}); color:var(--{fg}); font-size:8pt; font-weight:bold;'>"
            f"&nbsp;&nbsp;{escape(text)}&nbsp;&nbsp;</span>")


def status_chip(d: Decoded) -> str:
    fg, bg = {"active": ("invalid", "invalid_bg") if is_closure(d) else ("cond", "cond_bg"),
              "future": ("accent", "accent_soft"), "review": ("review", "cond_bg")}.get(d.tone, ("muted", "unknown_bg"))
    return _chip(d.chip, fg, bg)


def _type_chip(d: Decoded) -> str:
    n = d.notam
    kind = {"N": "NEW", "R": "REPLACES", "C": "CANCELS"}.get(n.notam_type, n.notam_type or "NOTAM")
    return _chip(kind + (f" {n.referenced_id}" if n.referenced_id else ""), "muted", "unknown_bg")


def title_html(d: Decoded) -> str:
    colour = "var(--invalid)" if is_closure(d) else "var(--text)"
    badge = (_chip("CLOSED", "badge_text", "invalid") + "&nbsp; ") if is_closure(d) else ""
    if d.notam.notam_type == "C":
        badge = _chip("CANCELLED", "badge_text", "na") + "&nbsp; "
    return f"{badge}<span style='color:{colour}; font-weight:600;'>{escape(d.title)}</span>"


def original_html(d: Decoded) -> str:
    return ("<table width='100%' cellspacing='0' cellpadding='10' style='background-color:var(--panel2); "
            "border:1px solid var(--border);'><tr><td style='font-family:Consolas,monospace; font-size:9pt; "
            f"white-space:pre-wrap; color:var(--text);'>{escape(d.notam.raw.strip())}</td></tr></table>")


def _section(name: str) -> str:
    return (f"<p style='margin-top:16px; margin-bottom:4px; color:var(--muted); font-size:8pt; font-weight:bold;'>"
            f"{escape(name.upper())}</p>")


def _grid(rows: list[tuple[str, str]]) -> str:
    body = "".join(f"<tr><td width='120' valign='top' style='color:var(--muted);'>{escape(k)}</td>"
                   f"<td valign='top'>{v}</td></tr>" for k, v in rows if v)
    return f"<table cellspacing='0' cellpadding='3'>{body}</table>"


def decoded_html(d: Decoded) -> str:
    n = d.notam
    closure = is_closure(d)
    loc = escape(d.location or ", ".join(n.locations) or "-")
    head = ("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td valign='middle'><span style='font-size:13pt; font-weight:bold;'>{escape(n.notam_id or 'NOTAM')}"
            f"</span>&nbsp;&nbsp;{_type_chip(d)}<br><span style='color:var(--muted);'>{loc}</span></td>"
            f"<td align='right' valign='top'>{status_chip(d)}"
            + ("&nbsp;" + _chip("CLOSED", "badge_text", "invalid") if closure else "") + "</td></tr></table>")
    title_col = "var(--invalid)" if closure else "var(--text)"
    title = (f"<p style='margin-top:12px; margin-bottom:10px; font-size:16pt; font-weight:600; color:{title_col};'>"
             f"{escape(d.title)}</p>")
    extra = ""
    if d.unknown_words:
        extra += (f"<p style='margin-top:6px; color:var(--review); font-size:9pt;'>Not decoded, shown as written: "
                  f"{escape(', '.join(d.unknown_words))}</p>")
    if n.requires_manual_review or n.confidence == "LOW":
        extra += ("<p style='margin-top:6px; color:var(--review); font-weight:bold;'>ClearToGo could not interpret "
                  "this NOTAM automatically - read it and decide (manual review).</p>")
    bar = "invalid" if closure else "accent"
    summary = ("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
               f"<td width='4' style='background-color:var(--{bar});'></td>"
               f"<td style='background-color:var(--{'invalid_bg' if closure else 'accent_soft'}); padding:12px;'>"
               f"<span style='font-size:11pt;'>{_text_html(d) or escape(d.title)}</span>{extra}</td></tr></table>")
    status = d.when_status[:1].upper() + d.when_status[1:]
    validity = _grid([("From", escape(d.valid_from)), ("To", escape(d.valid_to)),
                      ("Schedule", escape(d.schedule)), ("Status", escape(status))])
    q = n.q_code or ""
    if not q:
        subject = "No Q-code"
    elif d.q_known:
        subject = (f"{escape(d.subject[:1].upper() + d.subject[1:])} - {escape(d.condition)}"
                   f"&nbsp; <span style='color:var(--muted); font-family:Consolas,monospace;'>{escape(q)}</span>")
    else:
        subject = (f"<span style='color:var(--review);'>{escape(q)} - not in the decoder's ICAO list, read the "
                   f"text</span>")
    details = _grid([("Subject", subject),
                     ("Levels", escape(d.levels) if d.levels and d.levels != "all levels" else ""),
                     ("Area", escape(d.area)), ("Q-line", escape(d.q_summary))])
    gloss = ""
    if d.glossary:
        gloss = ("<p style='margin-top:14px; color:var(--muted); font-size:8pt;'>"
                 + " &nbsp;\u00b7&nbsp; ".join(f"<b>{escape(k)}</b> {escape(v)}" for k, v in d.glossary) + "</p>")
    return "".join([f"<a name='notam-{escape(n.notam_id)}'></a>", head, title, summary,
                    _section("Validity"), validity, _section("Details"), details,
                    _section("Original NOTAM (as received)"), original_html(d), gloss])


def _list_html(d: Decoded) -> str:
    title = d.title if len(d.title) <= 46 else d.title[:44].rsplit(" ", 1)[0] + "..."
    col = "var(--invalid)" if is_closure(d) else "var(--text)"
    dot = "\u25cf " if is_closure(d) else ""
    return ("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td><b>{escape(d.notam.notam_id or '?')}</b>&nbsp;&nbsp;<span style='color:var(--muted);'>"
            f"{escape(' '.join(d.notam.locations))}</span></td><td align='right'>{status_chip(d)}</td></tr></table>"
            f"<div style='margin-top:3px; color:{col};{' font-weight:600;' if is_closure(d) else ''}'>"
            f"{dot}{escape(title)}</div>")


def snowtam_html(t) -> str:
    """A SNOWTAM decoded (operator 2026-12-14): the runway condition codes per third in words, as received below."""
    from ..parsers.snowtam import RWYCC_TERM, decode_lines
    low = min((r.lowest for r in t.runways), default=None)
    tone = ("invalid", "invalid_bg") if low is not None and low <= 2 else (
        ("cond", "cond_bg") if low is not None and low <= 4 else ("muted", "unknown_bg"))
    head = ("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td><span style='font-size:13pt; font-weight:bold;'>SNOWTAM {escape(t.number or '')}</span>&nbsp;&nbsp;"
            f"{_chip('RUNWAY CONDITION', 'muted', 'unknown_bg')}<br><span style='color:var(--muted);'>"
            f"{escape(t.location or '-')}</span></td><td align='right' valign='top'>"
            + (_chip(f'LOWEST RWYCC {low} - {RWYCC_TERM[low].upper()}', *tone) if low is not None else "")
            + "</td></tr></table>")
    title = ", ".join(f"RWY {r.runway} {r.codes_text}" for r in t.runways) or "Runway condition not read"
    parts = [f"<a name='notam-SNOWTAM {escape(t.number)}'></a>", head,
             f"<p style='margin-top:12px; margin-bottom:10px; font-size:16pt; font-weight:600;'>{escape(title)}</p>"]
    for r in t.runways:
        parts.append(_section(f"Runway {r.runway}"))
        parts.append(_grid([(k, escape(v)) for k, v in decode_lines(r)]))
    if t.remarks:
        parts += [_section("Situational awareness (as written)"), f"<p>{escape(t.remarks)}</p>"]
    if t.problems:
        parts.append("<p style='margin-top:8px; color:var(--review); font-weight:bold;'>Not read - check the original: "
                     + escape("; ".join(t.problems)) + "</p>")
    parts += [_section("Original SNOWTAM (as received)"),
              "<table width='100%' cellspacing='0' cellpadding='10' style='background-color:var(--panel2); "
              "border:1px solid var(--border);'><tr><td style='font-family:Consolas,monospace; font-size:9pt; "
              f"white-space:pre-wrap;'>{escape(t.raw)}</td></tr></table>",
              "<p style='margin-top:14px; color:var(--muted); font-size:8pt;'>RWYCC words: ICAO runway condition "
              "assessment matrix. ClearToGo uses a reported code only when it is lower than the code assumed from "
              "the weather (crosswind limits, OM-A table).</p>"]
    return "".join(parts)


def _snowtam_list_html(t) -> str:
    low = min((r.lowest for r in t.runways), default=None)
    col = "var(--invalid)" if low is not None and low <= 2 else "var(--text)"
    rw = ", ".join(f"{r.runway} {r.codes_text}" for r in t.runways) or "not read"
    return ("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td><b>SNOWTAM {escape(t.number)}</b>&nbsp;&nbsp;<span style='color:var(--muted);'>{escape(t.location)}"
            f"</span></td><td align='right'>{_chip('RWYCC', 'accent', 'accent_soft')}</td></tr></table>"
            f"<div style='margin-top:3px; color:{col};'>RWY {escape(rw)}</div>")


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
        from ..parsers.snowtam import parse_snowtams, strip_snowtams
        notam_text, blocks = strip_snowtams(raw_text)
        self.decoded = [decode(n, now, airport_name) for n in parse_notams(notam_text)]
        self.snowtams = parse_snowtams("\n\n".join(blocks), now)  # SNOWTAMs after the NOTAMs (2026-12-14)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 10)
        head = QLabel(f"<span style='font-size:12pt; font-weight:600;'>{escape(title)}</span>&nbsp;&nbsp;"
                      f"<span style='color:{pal('muted')};'>{len(self.decoded)} NOTAM"
                      f"{'' if len(self.decoded) == 1 else 's'}"
                      + (f" \u00b7 {len(self.snowtams)} SNOWTAM{'' if len(self.snowtams) == 1 else 's'}"
                         if self.snowtams else "")
                      + (f" \u00b7 <span style='color:{pal('invalid')};'>{sum(map(is_closure, self.decoded))} "
                         f"closure{'' if sum(map(is_closure, self.decoded)) == 1 else 's'}</span>"
                         if any(map(is_closure, self.decoded)) else "") + "</span>")
        lay.addWidget(head)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setStyleSheet(f"QTextBrowser {{ border:1px solid {pal('border')}; background:{pal('panel')}; "
                                f"padding:14px; }}")
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(10)
        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget {{ border:1px solid {pal('border')}; background:{pal('panel')}; outline:0; }}"
            f"QListWidget::item {{ border-bottom:1px solid {pal('border')}; }}"
            f"QListWidget::item:selected {{ background:{pal('sel')}; border-left:3px solid {pal('accent')}; }}"
            f"QListWidget::item:hover:!selected {{ background:{pal('hover')}; }}")
        for d in self.decoded:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, f"{d.notam.notam_id or '?'} {' '.join(d.notam.locations)} {d.title}")
            it.setToolTip(d.title)
            lbl = QLabel(resolve(_list_html(d)))
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setContentsMargins(10, 8, 10, 8)
            lbl.setStyleSheet("background:transparent;")
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            it.setSizeHint(lbl.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, lbl)
        for t in self.snowtams:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, f"SNOWTAM {t.number} {t.location}")
            lbl = QLabel(resolve(_snowtam_list_html(t)))
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setContentsMargins(10, 8, 10, 8)
            lbl.setStyleSheet("background:transparent;")
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            it.setSizeHint(lbl.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, lbl)
        self.list.currentRowChanged.connect(self._show)
        split.addWidget(self.list)
        split.addWidget(self.view)
        split.setSizes([340, 810])
        lay.addWidget(split, 1)
        keys = [d.notam.notam_id for d in self.decoded] + [f"SNOWTAM {t.number}" for t in self.snowtams]
        if not keys:
            self.view.setHtml(resolve("<p style='color:var(--muted);'>No NOTAM found in the text.</p>"))
        else:
            self.list.setCurrentRow(next((i for i, k in enumerate(keys) if k == focus_id), 0))
        row = QHBoxLayout()
        note = QLabel(READ_ONLY_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{pal('muted')}; font-size:8pt;")
        row.addWidget(note, 1)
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
        elif 0 <= i - len(self.decoded) < len(self.snowtams):
            self.view.setHtml(resolve(snowtam_html(self.snowtams[i - len(self.decoded)])))
