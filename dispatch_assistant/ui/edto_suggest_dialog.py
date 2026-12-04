"""'Suggest EDTO airports' window (Dispatch Flow step 3, operator 2026-11-29).

Gathers the inputs (authorised list, route, 120 min distance, flight data), downloads the TAFs (OPR-WXN-001) and
shows the engine's assessment of each candidate. The dispatcher chooses; nothing is added otherwise.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QDialogButtonBox, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..core.enums import Status
from ..engine.edto_suggest import (R_WXN, Suggestion, edto_area, evaluate, find_candidates, find_near, gap_cover,
                                   gaps_left,
                                   pick_relevant)
from ..palette import status_color

# operator 2026-11-29 (Q45a): a downloaded TAF is acceptable for the dispatch - the source line stays for the record
DOWNLOAD_MARK = "-- TAF downloaded online ({src}) {at:%d%H%M}Z --"


def authorised_airports(repo, family: str) -> tuple[list[tuple[str, str, float, float]], list[str]]:
    """(icao, name, lat, lon) of the airports on the family's authorised list; messages."""
    from ..data.geodata import airport_position
    if family not in repo.approval_families_loaded():
        return [], [f"The {family} authorised airports list is not loaded (Airport Database) - nothing to suggest "
                    "from."]
    out, nopos = [], []
    for code in sorted({e.icao.upper() for e in repo.approval_entries(family)}):
        pos = airport_position(code, repo)
        if pos is None:
            nopos.append(code)
        else:
            out.append((code, pos[2], pos[0], pos[1]))
    msgs = [f"Position unknown, not considered: {', '.join(nopos)}."] if nopos else []
    return out, msgs


def route_for(flow) -> tuple[list[tuple[float, float]], str]:
    """Route points from the EDTO Map (pasted flight plan), else the great circle departure - destination."""
    from ..data.geodata import airport_position
    m = flow.main.page("EDTO Map") if hasattr(flow.main, "page") else None
    if m is not None and hasattr(m, "_route") and m.fpl.toPlainText().strip():
        pts, _ralt, _msg = m._route()
        placed = [(p.lat, p.lon) for p in pts if p.placed]
        if len(placed) >= 2:
            return placed, f"route from the flight plan ({len(placed)} points)"
    ends = [airport_position(c, flow.services.repo) for c in (flow.dep.text().strip(), flow.dest.text().strip())]
    if all(ends):
        return [(ends[0][0], ends[0][1]), (ends[1][0], ends[1][1])], \
            "great circle departure - destination (no flight plan on the EDTO Map)"
    return [], "no route: paste the AFP / flight plan, or enter departure and destination with known positions"


def _unique(items: list[str]) -> list[str]:
    out: list[str] = []
    for x in items:
        x = (x or "").strip().rstrip(":;").strip()
        if x and x not in out:
            out.append(x)
    return out


def short_why(s: Suggestion, n: int = 3) -> str:
    """The first few distinct reasons (the full list is in the tooltip)."""
    items = _unique([s.summary] + s.why)
    text = " | ".join(items[:n])
    return text + (f"  (+{len(items) - n} more - hover)" if len(items) > n else "")


ROLE_TEXT = {"EDTO": "EDTO (step 3)", "ALTN": "Dest. alternate (step 2)"}


class EdtoSuggestDialog(QDialog):
    """Suggestions for EDTO airports (``roles`` 'EDTO') and / or destination alternates ('ALTN')."""

    def __init__(self, flow, parent=None, reason: str = "", roles: tuple[str, ...] = ("EDTO",),
                 replace: tuple[str, ...] = (), replace_alt: tuple[str, ...] = ()):
        super().__init__(parent or flow)
        self.flow = flow
        self.replace_alt = tuple(replace_alt)  # failed destination alternates: a chosen alternate takes their place
        self.replace = tuple(replace)  # failed EDTO airports: suggestions must cover their part of the route
        self.reason = reason  # why it opened (e.g. after Calculate: which airport failed)
        self.roles = tuple(roles)
        self.setWindowTitle("Suggest " + " and ".join(
            {"EDTO": "EDTO airports", "ALTN": "destination alternates"}[r] for r in self.roles))
        self.resize(1150, 560)
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.info)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["For", "Airport", "Status", "Distance", "Covers route (NM from dep.)",
                                              "TAF", "Why"])
        h = self.table.horizontalHeader()
        for c in range(6):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        lay.addWidget(self.table, 1)
        # operator 2026-11-29: only the relevant airports by default; the full checked list on request
        self.show_all = QCheckBox("Show all checked airports (also not usable / no data)")
        self.show_all.toggled.connect(lambda _on: self._refill())
        lay.addWidget(self.show_all)
        bb = QDialogButtonBox()
        self.add_btn = QPushButton("Use selected - replaces the failed airport")
        self.add_btn.setObjectName("Primary")
        self.add_btn.clicked.connect(self.add_selected)
        bb.addButton(self.add_btn, QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.suggestions: list[Suggestion] = []  # rows shown
        self.checked: list[Suggestion] = []  # every airport checked
        self.relevant: list[Suggestion] = []
        self._text = ""
        self.fetch = None
        self.added: list[str] = []

    # ---------------------------------------------------------------- compute
    def compute(self, fetcher=None) -> list[Suggestion]:
        """Find, download and assess. ``fetcher(codes, url, timeout_s)`` replaces the download (tests)."""
        from ..data.geodata import airport_position
        from ..edto_map.route import aircraft_family
        flow, repo = self.flow, self.flow.services.repo
        fl, problems = flow.build_flight()
        if not fl.departure or not fl.destination or not fl.commander_category:
            self._show([], "Enter the flight (departure, destination, captain) first.<br>" + "<br>".join(problems))
            return []
        rules = repo.load_ruleset()
        aircraft = repo.get_aircraft(fl.aircraft_type)
        fam = aircraft.oma_family if aircraft and getattr(aircraft, "oma_family", "") else aircraft_family(
            fl.aircraft_type)
        airports, msgs = authorised_airports(repo, fam)
        heads: list[str] = []
        cands = []
        self.windows: dict = {}
        self.gaps: dict = {}
        if "ALTN" in self.roles:
            # operator 2026-11-29 (Q45c): destination alternates within the 120 min distance of the route,
            # nearest to the destination first
            m0 = flow.main.page("EDTO Map") if hasattr(flow.main, "page") else None
            r120 = m0.radii(fam)["EA"] if m0 is not None and hasattr(m0, "radii") else None
            limit = int(rules.param(R_WXN, "dest_alt_max", 15) or 15)
            pos = airport_position(fl.destination, repo)
            route0, _rt = route_for(flow)
            if pos is None or not r120 or not route0:
                msgs.append(f"{fl.destination}: position, route or 120 min distance unknown - no destination "
                            "alternates suggested.")
            else:
                near_route = {c.icao for c in find_candidates(airports, route0, r120, limit=10000)}
                found = find_near([a for a in airports if a[0] in near_route], pos[0], pos[1], 1e9,
                                  exclude=tuple(flow._alternates()) + (fl.destination, fl.departure), limit=limit)
                cands += found
                heads.append(f"Destination alternates: {fam} authorised airports within {r120:.0f} NM (120 min) of the "
                             f"route, nearest to {fl.destination} first; WX for arrival +/- 1 h as in step 2 (check "
                             "fuel and alternate time).")
        if "EDTO" in self.roles:
            m = flow.main.page("EDTO Map") if hasattr(flow.main, "page") else None
            radius = m.radii(fam)["EA"] if m is not None and hasattr(m, "radii") else None
            if not radius:
                msgs.append(f"No 120 min distance configured for {fam or 'this aircraft'} (OM-A 10.5.2) - no EDTO "
                            "airports suggested.")
            else:
                route, route_text = route_for(flow)
                limit = int(rules.param(R_WXN, "max_airports", 60) or 60)
                found = find_candidates(airports, route, radius, exclude=tuple(r[0] for r in flow._edto_rows()),
                                        limit=limit)
                # sections of the route: failed EDTO airports (to replace) and the other step 3 airports (kept)
                failed, kept = {}, []
                for icao in [r[0] for r in flow._edto_rows()]:
                    pos = airport_position(icao, repo)
                    own = find_candidates([(icao, "", pos[0], pos[1])], route, radius) if pos else []
                    if own:
                        seg = (own[0].cover_from_nm, own[0].cover_to_nm)
                        if icao in self.replace:
                            failed[icao] = seg
                        else:
                            kept.append(seg)
                self.ranges = failed
                # the EDTO part of the route: beyond the 60 min distance of every authorised airport (and the
                # departure / destination) - over land no EDTO alternate is needed (operator 2026-11-29)
                r60 = m.radii(fam).get("IA")
                ends = [airport_position(x, repo) for x in (fl.departure, fl.destination)]
                adequate = [(a[2], a[3]) for a in airports] + [(e[0], e[1]) for e in ends if e]
                self.area = edto_area(route, adequate, r60) if r60 else None
                if r60:
                    heads.append("EDTO part of the route (beyond " + f"{r60:.0f} NM = 60 min of every authorised "
                                 "airport): " + (", ".join(f"{a:.0f}-{b:.0f} NM" for a, b in self.area) or "none")
                                 + " from departure.")
                self.gaps = gaps_left(failed, kept, self.area) if failed else {}
                for icao, g in list(self.gaps.items()):
                    if not g:
                        msgs.append(f"{icao}'s part of the route is not in the EDTO area (within 60 min of authorised "
                                    "airports) - no replacement needed there.")
                        del self.gaps[icao]
                # a replacement is checked in the WX window of the airport it replaces (not the whole flight)
                for c in found:
                    f, who = gap_cover(c, self.gaps) if self.gaps else (0, "")
                    w = fl.edto_alternate_windows.get(who) if who else None
                    if f > 0 and w:
                        rows = {r[0]: r for r in flow._edto_rows()}
                        self.windows[c.icao] = (w, f"{who}'s WX window ({rows[who][2]}-{rows[who][3]}Z)")
                cands += found
                heads.append(f"EDTO airports: {len(found)} {fam} authorised airports within {radius:.0f} NM (120 min) "
                             f"of the {route_text}, WX for the whole flight (STD-STA) - enter the real window after "
                             "choosing.")
        if not cands:
            self._show([], "<br>".join(heads + msgs) or "Nothing to suggest.")
            return []
        inputs = flow.build_inputs(fl)
        need = list(dict.fromkeys(c.icao for c in cands if not (inputs.get(c.icao) and inputs[c.icao].taf_raw)))
        url = rules.param(R_WXN, "source_url", "https://aviationweather.gov/api/data/taf")
        timeout = float(rules.param(R_WXN, "timeout_s", 15) or 15)
        if fetcher is None:
            from ..online.taf_fetch import fetch_tafs
            fetcher = lambda codes, u, t: fetch_tafs(codes, url=u, timeout_s=t)  # noqa: E731
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.fetch = fetcher(need, url, timeout) if need else None
            host = url.split("//")[-1].split("/")[0]
            tafs = self.fetch.tafs if self.fetch else {}
            at = self.fetch.fetched_at if self.fetch else None
            self.checked = evaluate(fl, cands, repo.get_airport, aircraft, inputs, rules, tafs, host, at,
                                    windows=self.windows)
            limit_show = int(rules.param(R_WXN, "show_max", 5) or 5)
            self.relevant = pick_relevant(self.checked, self.gaps or None, limit_show)
        finally:
            QApplication.restoreOverrideCursor()
        if self.fetch:
            msgs += self.fetch.errors
            if self.fetch.missing:
                msgs.append(f"No TAF online for: {', '.join(self.fetch.missing)} (UNKNOWN).")
            msgs.append(f"TAFs downloaded {self.fetch.fetched_at:%d%H%MZ} from {host} (OPR-WXN-001).")
        gap_txt = "; ".join(f"{k}: " + ", ".join(f"{a:.0f}-{b:.0f} NM" for a, b in v) for k, v in self.gaps.items())
        rel = (f"Shown: {len(self.relevant)} relevant of {len(self.checked)} checked - usable (VALID / CONDITIONAL) "
               "or with only the approach missing"
               + (f", whose 120 min circle covers the gap left in the route ({gap_txt} from departure), checked in "
                  "the WX window of the airport they replace" if self.gaps else "")
               + (". Best first (whole gap covered first)." if self.gaps else f". Best first, at most {limit_show} each.")
               if self.relevant else
               f"<b>None of the {len(self.checked)} checked airports can replace it</b>"
               + (f" (gap {gap_txt})" if self.gaps else "") + " - tick 'Show all' to see why.")
        common = ("Checked by the same engine as the flight. NOTAMs are not downloaded: without pasted NOTAMs an "
                  "airport is at best CONDITIONAL. A suggestion only - choose, add its NOTAMs and recalculate.")
        self._text = "<br>".join([rel] + heads + [common] + msgs)
        self._refill()
        return self.suggestions

    def _refill(self) -> None:
        self.suggestions = self.checked if self.show_all.isChecked() else self.relevant
        self._show(self.suggestions, self._text)

    def _show(self, sugg: list[Suggestion], text: str) -> None:
        self.info.setText((f"<b>{self.reason}</b><br>" if self.reason else "") + text)
        self.table.setRowCount(len(sugg))
        for r, s in enumerate(sugg):
            c = s.candidate
            edto = c.role == "EDTO"
            cells = [ROLE_TEXT.get(c.role, c.role), f"{c.icao}  {c.name}", s.status.value,
                     f"{c.dist_nm:.0f} NM " + ("from route" if edto else "from dest."),
                     f"{c.cover_from_nm:.0f} - {c.cover_to_nm:.0f}" if edto else "-",
                     ("none" if not s.taf else s.taf_source or "yes"),
                     (s.replaces + " | " if s.replaces else "") + short_why(s)]
            for col, val in enumerate(cells):
                it = QTableWidgetItem(val)
                if col == 6:
                    it.setToolTip("\n".join(_unique([s.summary] + s.why)))
                if col == 2:
                    it.setForeground(QColor(status_color(s.status)))
                if col == 5 and s.taf:
                    it.setToolTip(s.taf)
                self.table.setItem(r, col, it)
        self.table.resizeRowsToContents()
        self.add_btn.setEnabled(bool(sugg))

    # ---------------------------------------------------------------- add
    def add_selected(self) -> list[str]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        chosen = [self.suggestions[r] for r in rows if r < len(self.suggestions)]
        self.added = add_to_flow(self.flow, chosen, self.fetch, self.replace_alt, self.replace)
        if self.added:
            self.accept()
        return self.added


def _replace_edto_row(flow, old: str, new: str) -> bool:
    """Step 3: the failed airport's row becomes the new airport - same type and WX window (operator 2026-11-29)."""
    t = flow.edto_table
    for r in range(t.rowCount()):
        it = t.item(r, 0)
        if it is not None and it.text().strip().upper() == old:
            t.blockSignals(True)
            it.setText(new)
            t.blockSignals(False)
            return True
    return False


def _replace_alternate(flow, old: str, new: str) -> bool:
    for i in range(flow.alt_list.count()):
        if flow.alt_list.item(i).text().strip().upper() == old:
            flow.alt_list.item(i).setText(new)
            return True
    return False


def add_to_flow(flow, chosen: list[Suggestion], fetch, replace_alt: tuple[str, ...] = (),
                replace: tuple[str, ...] = ()) -> list[str]:
    """Put the chosen airports in the flight (operator 2026-11-29: 'replace the existing one'):
    - EDTO: takes over the row of the failed airport it replaces (its WX window is kept - the suggestion was checked
      in it); a second choice for the same airport, or one replacing nothing, is added as a new row (empty window);
    - destination alternate: takes the place of a failed alternate (in order), otherwise added;
    downloaded TAFs go into the TAF box under their source line. Returns e.g. ['CYQX (replaces CYYR)', 'BGSF']."""
    have = {r[0] for r in flow._edto_rows()}
    alts = set(flow._alternates())
    failed_alts = [a for a in replace_alt if a in alts]
    added, tafs = [], []
    kind = flow.edto_kind.currentIndex()
    flow.edto_kind.setCurrentIndex(max(flow.edto_kind.findData("EDTO"), 0))
    for s in chosen:
        icao = s.candidate.icao
        note = ""
        if s.candidate.role == "ALTN":
            if icao in alts:
                continue
            old = failed_alts.pop(0) if failed_alts else ""
            if old and _replace_alternate(flow, old, icao):
                note = f" (replaces {old})"
                alts.discard(old)
            else:
                flow.alt_in.setText(icao)
                flow._add_alt()
            alts.add(icao)
        else:
            if icao in have:
                continue
            # the airport it covers the gap of; opened to replace ONE airport -> always that one (operator
            # 2026-11-30: 'it didn't replace the old one' - e.g. chosen from 'Show all')
            old = s.replaces_icao or (replace[0] if len(replace) == 1 else "")
            if old and old in have and _replace_edto_row(flow, old, icao):
                note = f" (replaces {old}, its WX window kept)"
                have.discard(old)
            else:
                flow.edto_in.setText(icao)
                flow.edto_from.clear()
                flow.edto_to.clear()
                flow._add_edto()
            have.add(icao)
        added.append(icao + note)
        if s.taf and s.taf_source.startswith("online") and s.taf not in flow.wx.toPlainText() and s.taf not in tafs:
            tafs.append(s.taf)
    flow.edto_kind.setCurrentIndex(kind)
    flow._refresh_airports()
    if tafs:
        at: Optional[datetime] = fetch.fetched_at if fetch and fetch.fetched_at else datetime.now(UTC)
        host = (fetch.source.split("//")[-1].split("/")[0]) if fetch and fetch.source else "online"
        text = flow.wx.toPlainText().rstrip()
        flow.wx.setPlainText((text + "\n\n" if text else "") + DOWNLOAD_MARK.format(src=host, at=at) + "\n"
                             + "\n".join(tafs))
    return added


__all__ = ["EdtoSuggestDialog", "add_to_flow", "authorised_airports", "route_for", "Status"]
