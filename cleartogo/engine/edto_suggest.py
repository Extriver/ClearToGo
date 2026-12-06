"""Suggest replacement EDTO airports (operator request 2026-11-29).

Pure: no Qt, no database, no network. The caller supplies the authorised airports with positions, the route, the
120 min distance and the TAFs (pasted or fetched online, rule OPR-WXN-001). Every candidate is assessed by the SAME
engine as a step 3 EDTO airport; nothing is computed differently here.

Safety:
- The candidate's real EDTO weather window is not known yet (it depends on the ETP). The whole flight (STD to STA) is
  used instead - longer than any real window, so stricter, never more permissive. The dispatcher enters the real
  window after choosing.
- NOTAMs are not fetched online: a candidate without pasted NOTAMs is never shown better than CONDITIONAL.
- A suggestion is only a suggestion: nothing is added to the flight without the dispatcher choosing it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Callable, Optional

from ..core.enums import Status
from ..core.models import AirportDataInput, Flight
from ..edto_map.geo import distance_nm, great_circle

R_WXN = "OPR-WXN-001"
_RANK = {Status.VALID: 0, Status.CONDITIONAL: 1, Status.UNKNOWN: 2, Status.INVALID: 3}


@dataclass
class Candidate:
    icao: str
    name: str
    lat: float
    lon: float
    dist_nm: float  # EDTO: closest distance to the route; ALTN: distance from the destination
    cover_from_nm: float = 0  # EDTO: part of the route (distance from departure) within the 120 min distance
    cover_to_nm: float = 0
    role: str = "EDTO"  # 'EDTO' / '60 MIN' (step 3 en-route airports) or 'ALTN' (destination alternate, step 2)


@dataclass
class Suggestion:
    candidate: Candidate
    status: Status  # shown status (VALID capped to CONDITIONAL when NOTAMs were not checked)
    engine_status: Status
    summary: str
    why: list[str] = field(default_factory=list)
    taf: str = ""
    taf_source: str = ""  # 'pasted' / 'online <source> <time>' / ''
    notams_checked: bool = False
    replaces: str = ""  # EDTO: how much of the failed airport's part of the route it covers
    overlap: float = 0.0
    replaces_icao: str = ""  # the failed airport it would replace (step 3 row taken over when added)


def route_samples(route: list[tuple[float, float]], step_nm: float = 20.0) -> list[tuple[float, float, float]]:
    """(lat, lon, distance from the start) about every ``step_nm`` along the route legs."""
    out: list[tuple[float, float, float]] = []
    along = 0.0
    for (a, b), (c, d) in zip(route, route[1:]):
        pts = great_circle(a, b, c, d, step_nm)
        for i, (lat, lon) in enumerate(pts):
            if i == 0 and out:
                continue
            if out:
                along += distance_nm(out[-1][0], out[-1][1], lat, lon)
            out.append((lat, lon, along))
    if len(route) == 1:
        out.append((route[0][0], route[0][1], 0.0))
    return out


def find_candidates(airports: list[tuple[str, str, float, float]], route: list[tuple[float, float]],
                    radius_nm: float, exclude: tuple[str, ...] = (), limit: int = 60) -> list[Candidate]:
    """Authorised airports (icao, name, lat, lon) within ``radius_nm`` of some part of the route, nearest first."""
    samples = route_samples(route)
    if not samples or not radius_nm:
        return []
    skip = {x.upper() for x in exclude}
    out = []
    for icao, name, lat, lon in airports:
        if icao.upper() in skip:
            continue
        d = [(distance_nm(lat, lon, s[0], s[1]), s[2]) for s in samples]
        inside = [along for dist, along in d if dist <= radius_nm]
        if not inside:
            continue
        out.append(Candidate(icao.upper(), name, lat, lon, round(min(x[0] for x in d)), round(min(inside)),
                             round(max(inside))))
    out.sort(key=lambda c: c.dist_nm)
    return out[:limit]


def find_near(airports: list[tuple[str, str, float, float]], lat: float, lon: float, radius_nm: float,
              exclude: tuple[str, ...] = (), limit: int = 15) -> list[Candidate]:
    """Destination alternate candidates: authorised airports within ``radius_nm`` of the destination, nearest first.
    The radius is a SEARCH setting (OPR-WXN-001), not a regulatory limit: fuel / alternate time stay the
    dispatcher's check."""
    if not radius_nm:
        return []
    skip = {x.upper() for x in exclude}
    out = []
    for icao, name, a, b in airports:
        if icao.upper() in skip:
            continue
        d = distance_nm(lat, lon, a, b)
        if d <= radius_nm:
            out.append(Candidate(icao.upper(), name, a, b, round(d), role="ALTN"))
    out.sort(key=lambda c: c.dist_nm)
    return out[:limit]


def evaluate(flight: Flight, candidates: list[Candidate], airport_lookup: Callable, aircraft,
             inputs: dict[str, AirportDataInput], rules, tafs: dict[str, str], taf_source: str = "",
             fetched_at: Optional[datetime] = None, now: Optional[datetime] = None,
             windows: Optional[dict[str, tuple[list[int], str]]] = None) -> list[Suggestion]:
    """Assess each candidate with the flight's own data; best first. ``windows``: EDTO candidate -> (WX window in
    minutes after ETD, what it is), e.g. the window of the failed airport it replaces; otherwise STD-STA."""
    from .flight_engine import assess_flight
    from .flow import flow_headline, flow_summary
    if not candidates or flight.etd is None or flight.eta is None:
        return []
    whole = [0, max(int((flight.eta - flight.etd).total_seconds() // 60), 1)]
    edto_c = [c for c in candidates if c.role == "EDTO"]
    enr_c = [c for c in candidates if c.role == "60 MIN"]
    altn_c = [c for c in candidates if c.role == "ALTN"]
    extra = [c.icao for c in edto_c if c.icao not in flight.edto_alternates]
    extra_enr = [c.icao for c in enr_c if c.icao not in flight.enroute_alternates]
    extra_alt = [c.icao for c in altn_c if c.icao not in flight.alternates]
    wins = dict(flight.edto_alternate_windows)
    enr_wins = dict(flight.enroute_alternate_windows)
    windows = windows or {}
    for c in extra:
        wins[c] = list(windows[c][0]) if c in windows else whole
    for c in extra_enr:  # 60-min airports (not EDTO): same rule for the WX window as an EDTO candidate
        enr_wins[c] = list(windows[c][0]) if c in windows else whole
    fl = replace(flight, edto=flight.edto or bool(extra), edto_alternates=list(flight.edto_alternates) + extra,
                 edto_alternate_windows=wins, alternates=list(flight.alternates) + extra_alt,
                 enroute_alternates=list(flight.enroute_alternates) + extra_enr,
                 enroute_alternate_windows=enr_wins)
    data = dict(inputs)
    src: dict[str, str] = {}
    for c in candidates:
        have = data.get(c.icao)
        if have is not None and have.taf_raw:
            src[c.icao] = "pasted"
            continue
        raw = tafs.get(c.icao, "")
        if raw:
            notams = have.notam_raw if have is not None else ""
            runways = have.runways_raw if have is not None else ""
            data[c.icao] = AirportDataInput(c.icao, taf_raw=raw, notam_raw=notams, runways_raw=runways,
                                            source=f"Online TAF ({taf_source})" if taf_source else "Online TAF",
                                            **({"entered_at": fetched_at} if fetched_at else {}))
            src[c.icao] = f"online {taf_source}".strip()
    fa = assess_flight(fl, airport_lookup, aircraft, data, rules, now=now)
    rows = {(r.icao, r.role): r for r in flow_summary(fa) if r.role in ("EDTO", "60 MIN", "ALTN")}
    out = []
    for c in candidates:
        r = rows.get((c.icao, c.role))
        inp = data.get(c.icao)
        notams = bool(inp and inp.notam_raw.strip())
        if r is None:
            out.append(Suggestion(c, Status.UNKNOWN, Status.UNKNOWN, "not assessed", taf=inp.taf_raw if inp else ""))
            continue
        st = r.status
        why = list(r.why)
        if c.role in ("EDTO", "60 MIN") and c.icao in extra + extra_enr:
            what = "EDTO" if c.role == "EDTO" else "60-min"
            why.append(f"WX checked in {windows[c.icao][1]} - adjust the window after choosing." if c.icao in windows
                       else f"WX checked for the whole flight (STD-STA) - enter the real {what} window after "
                            "choosing.")
        if not notams:
            why.append("NOTAMs not checked - paste the NOTAMs before using this airport.")
            if st == Status.VALID:
                st = Status.CONDITIONAL
        out.append(Suggestion(c, st, r.status, flow_headline(r), why, inp.taf_raw if inp else "",
                              src.get(c.icao, ""), notams))
    out.sort(key=lambda s: (s.candidate.role != "ALTN", _RANK.get(s.engine_status, 9), s.candidate.dist_nm))
    return out


Interval = tuple[float, float]


def subtract(seg: Interval, others: list[Interval]) -> list[Interval]:
    """Parts of ``seg`` not inside any of ``others`` (NM along the route)."""
    out = [seg]
    for a, b in others:
        nxt = []
        for x, y in out:
            if b <= x or a >= y:
                nxt.append((x, y))
                continue
            if a > x:
                nxt.append((x, a))
            if b < y:
                nxt.append((b, y))
        out = nxt
    return [(x, y) for x, y in out if y - x >= 1]


def intersect(parts: list[Interval], area: list[Interval]) -> list[Interval]:
    out = []
    for a, b in parts:
        for x, y in area:
            lo, hi = max(a, x), min(b, y)
            if hi - lo >= 1:
                out.append((lo, hi))
    return out


def edto_area(route: list[tuple[float, float]], adequate: list[tuple[float, float]], r60_nm: float,
              step_nm: float = 20.0) -> list[Interval]:
    """Parts of the route (NM from departure) farther than the 60 min distance from every adequate airport - the
    EDTO part of the route, where an EDTO alternate is needed (operator 2026-11-29: airports inside North America
    are not relevant - over land the route is within 60 min of airports)."""
    samples = route_samples(route, step_nm)
    out: list[Interval] = []
    start = None
    for lat, lon, along in samples:
        far = all(distance_nm(lat, lon, a, b) > r60_nm for a, b in adequate) if adequate else True
        if far and start is None:
            start = along
        elif not far and start is not None:
            out.append((start, along))
            start = None
    if start is not None and samples:
        out.append((start, samples[-1][2]))
    return [(a, b) for a, b in out if b - a >= 1]


def gaps_left(failed: dict[str, Interval], kept: list[Interval],
              area: Optional[list[Interval]] = None) -> dict[str, list[Interval]]:
    """For each failed EDTO airport: the part of its section of the route that is in the EDTO area (``area``, if
    given) and that no other (kept) EDTO airport covers. If the others already cover all of it, its whole EDTO part
    is kept (a replacement is then judged on it). Empty: its section is not in the EDTO area at all."""
    out = {}
    for icao, seg in failed.items():
        own = intersect([seg], area) if area is not None else [seg]
        left = [x for part in own for x in subtract(part, kept)]
        out[icao] = left or own
    return out


def gap_cover(c: Candidate, gaps: dict[str, list[Interval]]) -> tuple[float, str]:
    """Best share (0-1) of a failed airport's gap that the candidate's circle (120 min EDTO / 60 min) covers, and
    which airport."""
    best, who = 0.0, ""
    for icao, parts in gaps.items():
        total = sum(b - a for a, b in parts) or 1.0
        got = sum(max(0.0, min(b, c.cover_to_nm) - max(a, c.cover_from_nm)) for a, b in parts)
        if got / total > best:
            best, who = got / total, icao
    return best, who


def needs_approach_only(s: Suggestion) -> bool:
    """UNKNOWN only because no approach is entered (TAF there, nothing below minima / closed)."""
    text = [s.summary] + s.why
    return (s.status == Status.UNKNOWN and bool(s.taf) and any("No approach entered" in t for t in text))


def pick_relevant(suggestions: list[Suggestion], gaps: Optional[dict[str, list[Interval]]] = None,
                  limit: int = 5) -> list[Suggestion]:
    """Only the airports worth showing (operator 2026-11-29: 'an airport that replaces the one under the minima and
    covers the EDTO circle'). EDTO with a failed airport: the candidate's 120 min circle must cover part of the gap
    that airport leaves - most of the gap first. Usable airports (VALID / CONDITIONAL) first, then airports whose
    approach is simply not entered yet (to be entered and checked). ``limit`` per role, except EDTO
    replacements: every airport covering part of the gap is shown."""
    out: list[Suggestion] = []
    for role in ("ALTN", "EDTO", "60 MIN"):
        rs = [s for s in suggestions if s.candidate.role == role
              and (s.status in (Status.VALID, Status.CONDITIONAL) or needs_approach_only(s))]
        for s in rs:  # rebuilt on every call (the list may be filtered again)
            s.replaces = ("approach not entered - enter it (Approach DB) to check the minima"
                          if needs_approach_only(s) else "")
            s.overlap = 0.0
            s.replaces_icao = ""
        if role in ("EDTO", "60 MIN") and gaps:
            keep = []
            for s in rs:
                f, who = gap_cover(s.candidate, gaps)
                if f > 0:
                    s.overlap = f
                    s.replaces_icao = who
                    s.replaces = (f"covers {f:.0%} of the gap left by {who}"
                                  + ("; " + s.replaces if s.replaces else ""))
                    keep.append(s)
            rs = keep
            # the whole gap covered first; then usable before 'approach not entered'; then most of the gap
            rs.sort(key=lambda s: (s.overlap < 0.99, needs_approach_only(s), -round(s.overlap, 2),
                                   _RANK.get(s.status, 9), s.candidate.dist_nm))
            out += rs  # every airport that covers part of the gap is relevant - no limit (operator 2026-11-29)
            continue
        rs.sort(key=lambda s: (needs_approach_only(s), _RANK.get(s.status, 9), s.candidate.dist_nm))
        out += rs[:limit]
    return out
