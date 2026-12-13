"""Airport timeline (operator 2026-12-14): per airport, on one UTC time axis, the time the flight needs it, the TAF
periods and the relevant NOTAMs, each coloured by its effect on the check.

Display only. The TAF period results come from the weather check itself (flags['taf_timeline'], the same
comparison with the minima used); NOTAM results are the NOTAM analysis items. Nothing is decided here.
Pure (no Qt / DB).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from ..core.enums import Status
from ..core.models import FlightAssessment
from ..parsers.notam import NotamCategory, parse_notam
from .flow import ROLE, flow_summary

CLOSURES = (NotamCategory.AERODROME_CLOSURE.value, NotamCategory.RUNWAY_CLOSURE.value)
ROLE_NAME = {"DEP": "Departure", "DEST": "Destination", "ALTN": "Alternate", "T/O ALTN": "Take-off alternate",
             "EDTO": "EDTO airport", "60 MIN": "60-min airport"}


@dataclass
class Bar:
    lane: str               # TAF / NOTAM
    start: datetime
    end: datetime
    label: str
    status: Status
    note: str = ""          # tooltip
    closure: bool = False


@dataclass
class Lane:
    icao: str
    role: str
    status: Status
    window: tuple[Optional[datetime], Optional[datetime]]
    subtitle: str = ""
    bars: list[Bar] = field(default_factory=list)
    verdict: str = ""       # what happens inside the window


@dataclass
class Timeline:
    start: datetime
    end: datetime
    lanes: list[Lane] = field(default_factory=list)


def _dt(s) -> Optional[datetime]:
    if isinstance(s, datetime):
        return s
    try:
        return datetime.fromisoformat(s) if s else None
    except (TypeError, ValueError):
        return None


def _short(raw: str, n: int = 40) -> str:
    t = " ".join((raw or "").split())
    return t if len(t) <= n else t[: n - 3].rsplit(" ", 1)[0] + "..."


def _notam_bars(item: dict, lo: datetime, hi: datetime) -> list[Bar]:
    raw = item.get("raw") or ""
    try:
        n = parse_notam(raw)
    except Exception:
        return []
    start = n.start or lo
    end = n.end or hi  # PERM / no end: to the edge of the timeline
    st = Status(item.get("status")) if item.get("status") in {s.value for s in Status} else Status.UNKNOWN
    closure = item.get("category") in CLOSURES and item.get("type") != "CANCEL"
    label = f"{item.get('id', '')}  {_short(n.text or item.get('interpretation', ''), 46)}"
    note = f"{item.get('id', '')} {n.validity_text()}\n{' '.join((n.text or raw).split())}"
    pieces: list[tuple[datetime, datetime]] = []
    if n.schedule_windows:  # D) daily hours: one bar per day inside the validity
        day = datetime(lo.year, lo.month, lo.day, tzinfo=lo.tzinfo) - timedelta(days=1)
        while day < hi:
            for a, b in n.schedule_windows:
                s = day + timedelta(minutes=a)
                e = day + timedelta(minutes=b if b > a else b + 1440)
                s, e = max(s, start), min(e, end)
                if e > s:
                    pieces.append((s, e))
            day += timedelta(days=1)
    else:
        pieces.append((start, end))
    return [Bar("NOTAM", max(s, lo), min(e, hi), label, st, note, closure) for s, e in pieces
            if e > lo and s < hi]


def build(fa: FlightAssessment, acks: Optional[dict] = None, margin_h: float = 2.0) -> Optional[Timeline]:
    rows = flow_summary(fa, acks)
    wins = [(r.assessment.window_start, r.assessment.window_end) for r in rows
            if r.assessment and r.assessment.window_start and r.assessment.window_end]
    if not wins:
        return None
    lo = min(w[0] for w in wins) - timedelta(hours=margin_h)
    hi = max(w[1] for w in wins) + timedelta(hours=margin_h)
    lo = lo.replace(minute=0, second=0, microsecond=0)
    hi = hi.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    tl = Timeline(lo, hi)
    for r in rows:
        a = r.assessment
        if a is None:
            continue
        ws, we = a.window_start, a.window_end
        if ws and we and we <= ws:
            we = ws + timedelta(minutes=1)
        lane = Lane(r.icao, r.role, r.status, (ws, we),
                    f"{ROLE_NAME.get(r.role, r.role)} · {r.window}")
        for p in a.flags.get("taf_timeline") or []:
            s, e = _dt(p["start"]), _dt(p["end"])
            if not s or not e or e <= lo or s >= hi:
                continue
            st = Status(p["status"]) if p["status"] in {x.value for x in Status} else Status.UNKNOWN
            lane.bars.append(Bar("TAF", max(s, lo), min(e, hi), _short(p["raw"], 44), st,
                                 f"{p['kind']} {s:%d/%H%MZ}-{e:%d/%H%MZ}\n{p['raw']}"))
        for item in a.notam_items:
            if item.get("not_relevant") or item.get("type") == "CANCEL":
                continue
            st = item.get("status")
            closure = item.get("category") in CLOSURES
            if st in (Status.VALID.value, Status.NOT_APPLICABLE.value) and not closure:
                continue  # no effect on the check: not drawn
            lane.bars.extend(_notam_bars(item, lo, hi))
        inside = [b for b in lane.bars if ws and we and b.start < we and b.end > ws]
        if any(b.status == Status.INVALID for b in inside):
            lane.verdict = "fails in the window"
        elif r.status == Status.INVALID:
            lane.verdict = "not suitable"
        elif r.status == Status.UNKNOWN:
            lane.verdict = "insufficient data"
        elif r.status == Status.CONDITIONAL:
            lane.verdict = "suitable (conditions)"
        else:
            lane.verdict = "suitable"
        tl.lanes.append(lane)
    return tl


__all__ = ["Bar", "Lane", "Timeline", "build", "ROLE"]
