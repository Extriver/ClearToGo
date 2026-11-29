"""'NAT tracks' window (Dispatch Flow, operator 2026-11-30): downloads the current North Atlantic track messages
(FAA NMS, rule OPR-NAT-001) and says whether tracks are available for the flight. Information only."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QDialogButtonBox, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..engine.nat import R_NAT, NatAnswer, NatTrack, flight_direction, nat_for_flight, parse_nat_items

STATUS_TEXT = {"AVAILABLE": "NAT TRACKS AVAILABLE", "POSSIBLE": "NAT TRACKS POSSIBLY AVAILABLE",
               "NONE": "NO NAT TRACKS FOR THIS FLIGHT", "NOT NAT": "NOT A NORTH ATLANTIC FLIGHT",
               "UNKNOWN": "NAT TRACKS UNKNOWN"}


STATUS_COLOUR = {"AVAILABLE": "#2e9e5b", "POSSIBLE": "#d08a1e", "NONE": "#c0392b"}  # else: no colour


LEGEND = [("AVAILABLE", "Green", "NAT tracks in your direction are valid when you cross 30W."),
          ("NONE", "Red", "No NAT track in your direction is valid at your 30W time (or none published yet)."),
          ("POSSIBLE", "Amber", "Tracks are valid during the flight, but the time at 30W is not known - paste the AFP "
                                "(EET/ to 30W or the oceanic FIR).")]


def legend_html() -> str:
    """Colour key of the 'NAT tracks' button."""
    rows = [f"<span style='background:{STATUS_COLOUR[k]};color:white;font-weight:700;padding:1px 6px'>&nbsp;{name}"
            f"&nbsp;</span> {text}" for k, name, text in LEGEND]
    rows.append("<span style='border:1px solid #888888;padding:1px 6px'>&nbsp;No colour&nbsp;</span> Not a North "
                "Atlantic flight, or the tracks could not be downloaded (unknown).")
    return ("<b>Button colours</b> ('NAT tracks' on the Dispatch Flow board, set after Calculate):<br>"
            + "<br>".join(rows))


def nat_direction(flow) -> str:
    """'WEST' / 'EAST' if the open flight crosses the North Atlantic, else ''."""
    from ..data.geodata import airport_position
    repo = flow.services.repo
    dep, dest = flow.dep.text().strip().upper(), flow.dest.text().strip().upper()
    pd, pa = airport_position(dep, repo) if dep else None, airport_position(dest, repo) if dest else None
    return flight_direction(pd[1] if pd else None, pa[1] if pa else None)


def check_nat(flow, fetcher=None):
    """Download the NAT messages (OPR-NAT-001) and answer for the open flight: (answer, tracks, notes, fetch, url)."""
    from ..edto_map.route import parse_fpl
    rules = flow.services.repo.load_ruleset()
    url = rules.param(R_NAT, "source_url", "https://nms.aim.faa.gov/datanat/nat.json")
    timeout = float(rules.param(R_NAT, "timeout_s", 15) or 15)
    if fetcher is None:
        from ..online.nat_fetch import fetch_nat
        fetcher = lambda u, t: fetch_nat(u, t)  # noqa: E731
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        fetch = fetcher(url, timeout)
    finally:
        QApplication.restoreOverrideCursor()
    tracks, notes = parse_nat_items(fetch.items)
    fl, _p = flow.build_flight()
    afp = flow.afp.toPlainText().strip()
    fpl = parse_fpl(afp) if afp else None
    route = fpl.route_text if fpl and not fpl.errors else ""
    m = re.search(r"[NKM]\d{3,4}F(\d{3})", route)
    answer = nat_for_flight(tracks, nat_direction(flow), fl.std or fl.etd, fl.sta or fl.eta,
                            fpl.eet if fpl and not fpl.errors else {}, route, int(m.group(1)) if m else None)
    return answer, tracks, notes, fetch, url


def _published(p: str) -> str:
    return f"{p[:2]} {p[2:6]}Z" if re.match(r"^\d{6}$", p or "") else p or "?"


class NatDialog(QDialog):
    def __init__(self, flow, parent=None):
        super().__init__(parent or flow)
        self.flow = flow
        self.setWindowTitle("NAT tracks")
        self.resize(1150, 600)
        lay = QVBoxLayout(self)
        self.head = QLabel()
        self.head.setTextFormat(Qt.TextFormat.RichText)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        # colour key of the 'NAT tracks' button on the Dispatch Flow board (operator 2026-11-30)
        self.legend = QLabel(legend_html())
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setWordWrap(True)
        lay.addWidget(self.legend)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Track", "Direction", "Valid (at 30W)", "Route", "Levels",
                                              "Message / published", "For this flight"])
        h = self.table.horizontalHeader()
        for c in (0, 1, 2, 4, 5, 6):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        lay.addWidget(self.table, 1)
        bb = QDialogButtonBox()
        refresh = QPushButton("Download again")
        refresh.clicked.connect(lambda: self.compute())
        bb.addButton(refresh, QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.tracks: list[NatTrack] = []
        self.answer: Optional[NatAnswer] = None
        self.fetch = None

    def compute(self, fetcher=None) -> Optional[NatAnswer]:
        """Download (``fetcher(url, timeout_s)`` replaces it in tests), parse and answer for the open flight."""
        flow = self.flow
        self.answer, self.tracks, notes, self.fetch, url = check_nat(flow, fetcher)
        a = self.answer
        if hasattr(flow, "set_nat_status"):
            flow.set_nat_status(a)
        dep, dest = flow.dep.text().strip().upper(), flow.dest.text().strip().upper()
        afp = flow.afp.toPlainText().strip()
        colour = STATUS_COLOUR.get(a.status, "#888888")
        host = url.split("//")[-1].split("/")[0]
        lines = [f"<span style='font-size:15px;font-weight:700;color:{colour}'>{STATUS_TEXT[a.status]}</span>",
                 f"<b>{dep or '?'}-{dest or '?'}</b>: {a.summary}"]
        lines += a.notes
        if not afp:
            lines.append("Paste the AFP in Dispatch Flow for the time at 30W and the route / level check.")
        lines += notes + (self.fetch.errors if self.fetch else [])
        if self.fetch and self.fetch.fetched_at:
            lines.append(f"<span style='color:#888888'>Downloaded {self.fetch.fetched_at:%d %H%MZ} from {host} "
                         "(FAA NMS NAT messages, OPR-NAT-001). Information only - the oceanic clearance decides."
                         "</span>")
        self.head.setText("<br>".join(lines))
        self._fill(a)
        return a

    def _fill(self, a: NatAnswer) -> None:
        order = sorted(self.tracks, key=lambda t: (t.direction != (a.direction or "WEST"), t.ident))
        self.table.setRowCount(len(order))
        for r, t in enumerate(order):
            use = ("AVAILABLE" if t in a.available else "wrong direction" if a.direction and not t.levels(a.direction)
                   else "not valid at 30W" if a.status in ("AVAILABLE", "NONE") and a.t30 else "")
            if a.route_track == t.ident:
                use = (use + " - in the flight plan").strip(" -")
            lv = t.levels(t.direction if t.direction in ("EAST", "WEST") else "EAST")
            valid = (f"{t.valid_from:%d %H%MZ} - {t.valid_to:%d %H%MZ}" if t.valid_from and t.valid_to
                     else "not readable")
            cells = [t.ident, {"EAST": "Eastbound", "WEST": "Westbound"}.get(t.direction, t.direction or "?"), valid,
                     " ".join(t.points), " ".join(str(x) for x in lv), f"{t.message}  {_published(t.published)}"
                     + (f"  TMI {t.tmi}" if t.tmi else ""), use]
            for c, v in enumerate(cells):
                it = QTableWidgetItem(v)
                if c == 6 and use.startswith("AVAILABLE"):
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(r, c, it)
        self.table.resizeRowsToContents()


__all__ = ["NatDialog", "datetime"]
