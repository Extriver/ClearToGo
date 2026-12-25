"""Flight Summary window (operator 2026-12-24): everything the flight package holds, on one screen.

Tabs: Overview, Message, Weather (airports + SIGMETs), SIGWX (charts), Winds, Closures (NOTAMs), NAT tracks. The
texts are shown as written in the package with short highlights; charts are pictures of the PDF pages (nothing is
read from them - open the PDF for full size). No business logic here: the package is read by
``parsers.flight_package``.
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea, QTabWidget, QTextBrowser,
                               QVBoxLayout, QWidget)

from ..parsers.flight_package import (FlightPackage, sigmet_timing, weather_highlights, wind_extremes)
from ..palette import c as pal

_CSS = ("<style>table{border-collapse:collapse;margin:4px 0 10px 0;} td,th{padding:3px 8px;vertical-align:top;"
        "border-bottom:1px solid #8884;} th{text-align:left;} .mono{font-family:Consolas,monospace;} "
        "h3{margin:12px 0 4px 0;}</style>")


def _t(dt: Optional[datetime], fmt: str = "%d %b %H%MZ") -> str:
    return dt.strftime(fmt) if dt else "-"


def _table(head: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "<p><i>None.</i></p>"
    h = "".join(f"<th>{escape(x)}</th>" for x in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{body}</table>"


def overview_html(pkg: FlightPackage, roles: dict[str, str]) -> str:
    f = pkg.flight
    out = [_CSS]
    out.append(f"<h2>{escape(f.get('number', '?'))} &nbsp; {escape(f.get('dep', '?'))} &rarr; "
               f"{escape(f.get('dest', '?'))}</h2>")
    out.append(_table(["Date", "STD", "STA", "Block", "Registration", "Type"],
                      [[escape(f.get("date", "-")), escape(f.get("std", "-")) + "Z", escape(f.get("sta", "-")) + "Z",
                        escape(f.get("block", "-")), escape(f.get("reg", "-")), escape(f.get("type", "-"))]]))
    alts = f.get("fpl_alts") or []
    out.append(f"<p><b>Destination alternates:</b> {escape(', '.join(alts) or '-')}</p>")
    if pkg.edto:
        e = pkg.edto
        rows = [[escape(a.icao), f"{a.window_from}-{a.window_to}Z", f"{a.gcd_nm} NM", f"FL{a.fl:03d}", escape(a.wind),
                 escape(a.temp), str(a.minf), escape(a.time)] for a in e.airports]
        out.append(f"<h3>EDTO {e.threshold_min}/{e.max_diversion_min} min</h3>"
                   f"<p>From {escape(pkg.edto_source)}. " + " ".join(f"Point: {escape(p)}." for p in e.points) + "</p>")
        out.append(_table(["Airport", "WX window", "GCD", "FL", "Wind", "Temp", "MINF", "Time"], rows))
        out += [f"<p>RMK {escape(r)}</p>" for r in e.remarks]
    if pkg.fuel:
        out.append("<h3>Fuel (OFP)</h3>" + _table(["Item", "Fuel", "Time"],
                                                   [[escape(a), escape(b), escape(c)] for a, b, c in pkg.fuel]))
    if pkg.masses:
        out.append(_table(["Mass", "Planned", "Maximum", "Margin"],
                          [[escape(a), escape(b), escape(c), f"{int(c) - int(b)}"] for a, b, c in pkg.masses]))
    if pkg.mel:
        out.append(f"<p><b>MEL:</b> {escape(', '.join(pkg.mel))}</p>")
    if pkg.remarks:
        out.append("<p><b>OFP remarks:</b><br>" + "<br>".join(escape(r) for r in pkg.remarks) + "</p>")
    if pkg.fpl:
        out.append(f"<h3>ATC flight plan</h3><pre class='mono'>{escape(pkg.fpl)}</pre>")
    out.append("<h3>Package files</h3>" + _table(
        ["File", "Kind", "Printed"], [[escape(x.name), escape(x.kind or "?"), _t(x.printed)] for x in pkg.files]))
    if pkg.problems:
        out.append(f"<h3 style='color:{pal('cond')};'>Not read</h3>"
                   + "<br>".join(escape(p) for p in pkg.problems))
    return "".join(out)


def message_html(pkg: FlightPackage) -> str:
    if not pkg.message:
        return _CSS + "<p><i>No dispatcher message in the package.</i></p>"
    return _CSS + f"<pre class='mono'>{escape(pkg.message)}</pre>"


def weather_html(pkg: FlightPackage, roles: dict[str, str]) -> str:
    order = {"DEP": 0, "DEST": 1, "ALTN": 2, "EDTO": 3}
    icaos = sorted(pkg.airport_wx, key=lambda c: (order.get(roles.get(c, ""), 9), c))
    rows = []
    for c in icaos:
        w = pkg.airport_wx[c]
        hl = weather_highlights(w["taf"], w["metar"])
        rows.append([f"<b>{escape(c)}</b><br>{escape(roles.get(c, 'en-route'))}<br><small>{escape(w['name'])}</small>",
                     "<br>".join(escape(x) for x in hl) or "<i>nothing significant in the groups</i>",
                     f"<span class='mono'>{escape(w['metar'])}</span>",
                     f"<span class='mono'>{escape(w['taf'])}</span>"])
    out = [_CSS, "<h3>Airports</h3>", _table(["Airport", "Highlights (as written)", "METAR", "TAF"], rows)]
    std = pkg.flight.get("std_dt")
    srows = [[escape(s.fir) + f"<br><small>{escape(s.fir_name)}</small>", escape(s.kind),
              escape(s.phenomenon or "-"), escape(s.levels or "-"), f"{_t(s.valid_from)} - {_t(s.valid_to)}",
              escape(sigmet_timing(s, pkg.fir_entry.get(s.fir), std)),
              f"<small class='mono'>{escape(s.text)}</small>"] for s in pkg.sigmets]
    out += ["<h3>SIGMET / AIRMET</h3>",
            "<p><small>Timing uses the FIR entry times of the ATC plan (EET). FIRs without an EET: check the time "
            "over the area.</small></p>",
            _table(["FIR", "Type", "Phenomenon", "Levels", "Valid", "For this flight", "Text"], srows)]
    return "".join(out)


def winds_html(pkg: FlightPackage) -> str:
    out = [_CSS]
    ex = wind_extremes(pkg.winds)
    if ex:
        out.append("<p><b>" + "<br>".join(escape(x) for x in ex) + "</b></p>")
    if pkg.descent_winds:
        out.append("<h3>Descent winds</h3>" + _table(["FL", "Wind"], [[escape(a), escape(b)]
                                                                     for a, b in pkg.descent_winds]))
    out.append("<h3>En-route winds (filed level)</h3>" + _table(
        ["Point", "FL", "Temp", "Wind"],
        [[escape(r.point), escape(r.fl), escape(r.temp), escape(r.filed)] for r in pkg.winds if r.filed]))
    return "".join(out)


def closures_html(pkg: FlightPackage, roles: dict[str, str]) -> str:
    def rows(items):
        return [[f"<b>{escape(n.where)}</b><br><small>{escape(roles.get(n.where, ''))}</small>", escape(n.nid),
                 f"{_t(n.start)} - {_t(n.end) if n.end else 'PERM'}", escape(n.why), escape(n.text)] for n in items]
    return (_CSS + "<p><small>NOTAMs in force around the flight (1 h before STD to 3 h after STA). The full list is "
            "in the NOTAM box and on each airport's NOTAMs tab.</small></p>"
            + "<h3>Airports: runway / aerodrome closures and aids out of service</h3>"
            + _table(["Airport", "NOTAM", "Valid", "Why listed", "Text"], rows(pkg.closures))
            + "<h3>En-route: NOTAMs naming an airway or point of the route</h3>"
            + _table(["FIR", "NOTAM", "Valid", "Why listed", "Text"], rows(pkg.route_notams)))


def nat_html(pkg: FlightPackage) -> str:
    if not pkg.nat_text:
        return _CSS + "<p><i>No NAT track message in the package.</i></p>"
    return (_CSS + _table(["Track", "Route"], [[escape(a), f"<span class='mono'>{escape(b)}</span>"]
                                                for a, b in pkg.nat_tracks])
            + f"<h3>Message</h3><pre class='mono'>{escape(pkg.nat_text)}</pre>")


class _Charts(QScrollArea):
    """Chart pictures, rendered when the tab is first shown."""

    def __init__(self, charts, note: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.charts, self.note, self.loaded = charts, note, False
        self.setWidgetResizable(True)
        self.inner = QWidget()
        self.box = QVBoxLayout(self.inner)
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)  # the panel grows with the charts
        self.setWidget(self.inner)
        if not charts:
            self.box.addWidget(QLabel("No chart of this kind in the package."))
            self.loaded = True

    def load(self) -> None:
        from ..parsers.pdf_text import PdfTextError, render_page_png
        if self.loaded:
            return
        self.loaded = True
        if self.note:
            n = QLabel(self.note)
            n.setWordWrap(True)
            self.box.addWidget(n)
        for c, extra in self.charts:
            row = QHBoxLayout()
            t = QLabel(f"<b>{escape(c.title)}</b> {escape(extra)}")
            row.addWidget(t, 1)
            b = QPushButton("Open PDF")
            b.clicked.connect(lambda _=False, p=c.path: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            row.addWidget(b)
            self.box.addLayout(row)
            pic = QLabel()
            try:
                pm = QPixmap()
                pm.loadFromData(render_page_png(c.path, dpi=130))
                pm = pm.scaledToWidth(min(pm.width(), 1180), Qt.TransformationMode.SmoothTransformation)
                pic.setPixmap(pm)
                pic.setFixedSize(pm.size())  # never squeezed by the layout
            except (PdfTextError, OSError, ValueError) as exc:
                pic.setText(f"Chart not shown: {exc}")
            self.box.addWidget(pic)
        self.box.addStretch(1)


class FlightSummaryView(QWidget):
    """The package summary as tabs (Overview, Message, Weather, SIGWX, Winds, charts, Closures, NAT). Used inside the
    flight screen (redesign 2026-12-24) and in the Flight Summary window."""

    def __init__(self, pkg: FlightPackage, roles: Optional[dict[str, str]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.pkg = pkg
        roles = roles or {}
        f = pkg.flight
        lay = QVBoxLayout(self)
        # a gap under the flight's own tab bar: the second-level tabs must not cover it (operator 2026-12-25)
        lay.setContentsMargins(6, 8, 6, 0)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("SubTabs")  # second-level tabs: underlined, not boxed (operator 2026-12-24)
        self.tabs.setDocumentMode(True)
        # no base line under / over the bar: it showed as a line broken by the selected tab (operator 2026-12-25)
        self.tabs.tabBar().setDrawBase(False)
        lay.addWidget(self.tabs)
        std, sta = f.get("std_dt"), f.get("sta_dt")
        self.views: dict[str, QTextBrowser] = {}
        for title, html in (("Overview", overview_html(pkg, roles)), ("Message", message_html(pkg)),
                            ("Weather", weather_html(pkg, roles))):
            self._text_tab(title, html)
        sig = []
        for c in [c for c in pkg.charts if c.kind == "SIGWX"]:
            during = bool(c.valid and std and sta and std <= c.valid <= sta)
            sig.append((c, "- during the flight" if during else ""))
        self.sigwx = _Charts(sig, "SIGWX charts as issued (pictures). Check jet streams, CAT areas and CB along "
                                  "the route at the times you pass.")
        self.tabs.addTab(self.sigwx, f"SIGWX ({len(sig)})")
        self._text_tab("Winds", winds_html(pkg))
        self.wind_charts = _Charts([(c, "") for c in pkg.charts if c.kind in ("WIND", "ROUTE")])
        self.tabs.addTab(self.wind_charts, "Wind / route charts")
        self._text_tab(f"Closures ({len(pkg.closures) + len(pkg.route_notams)})", closures_html(pkg, roles))
        self._text_tab("NAT tracks", nat_html(pkg))
        self.tabs.currentChanged.connect(self._shown)

    def _text_tab(self, title: str, html: str) -> None:
        v = QTextBrowser()
        v.setOpenExternalLinks(False)
        v.setHtml(html)
        self.views[title.split(" (")[0]] = v
        self.tabs.addTab(v, title)

    def _shown(self, i: int) -> None:
        w = self.tabs.widget(i)
        if isinstance(w, _Charts):
            w.load()


class FlightSummaryDialog(QDialog):
    def __init__(self, pkg: FlightPackage, roles: Optional[dict[str, str]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.pkg = pkg
        f = pkg.flight
        self.setWindowTitle(f"Flight Summary - {f.get('number', '')} {f.get('dep', '')}-{f.get('dest', '')}")
        self.resize(1250, 850)
        lay = QVBoxLayout(self)
        self.view = FlightSummaryView(pkg, roles, self)
        self.tabs, self.views = self.view.tabs, self.view.views
        self.sigwx, self.wind_charts = self.view.sigwx, self.view.wind_charts
        lay.addWidget(self.view)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        bl = QHBoxLayout()
        bl.addWidget(QLabel(f"<small>Package: {escape(str(Path(pkg.files[0].path).parent)) if pkg.files else ''}"
                            "</small>"), 1)
        bl.addWidget(close)
        lay.addLayout(bl)

    def _shown(self, i: int) -> None:
        self.view._shown(i)
