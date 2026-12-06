"""North Atlantic Organised Track System (OTS) - are NAT tracks available for the flight? (operator 2026-11-30)

Pure: the caller supplies the track messages (FAA NMS 'datanat/nat.json' items, downloaded by online/nat_fetch.py -
rule OPR-NAT-001), the flight times and the flight plan. Information only: it never changes a flight status.

OTS validity times refer to the time the flight crosses 30W. That time is taken from the flight plan (item 18 EET/
of a 30W point, else of the oceanic FIR boundary); without it the whole flight STD-STA is compared and the answer is
'possible', never 'available'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

R_NAT = "OPR-NAT-001"
OCEANIC_FIRS = {"WEST": ("EGGX", "BIRD", "LPPO", "ENOB"), "EAST": ("CZQX", "KZWY", "BIRD", "LPPO")}
_TRACK = re.compile(r"^([A-Z]) (\S.*)$")
_LVLS = re.compile(r"^(EAST|WEST) LVLS\s+(.*)$")
_HALF = re.compile(r"^(\d{2})(\d{2})?/(\d{2,3})$")  # NAT message: 48/50 = 48N 050W; 4730/50 = 47 30N 050W


@dataclass
class NatTrack:
    ident: str
    points: list[str]
    east_levels: list[int] = field(default_factory=list)
    west_levels: list[int] = field(default_factory=list)
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    message: str = ""  # e.g. CZQX1130/26
    published: str = ""  # 'DDHHMM' (UTC) as given by the source
    tmi: str = ""
    raw: str = ""

    @property
    def direction(self) -> str:
        return "EAST" if self.east_levels and not self.west_levels else \
            "WEST" if self.west_levels and not self.east_levels else "BOTH" if self.east_levels else ""

    def levels(self, direction: str) -> list[int]:
        return self.east_levels if direction == "EAST" else self.west_levels

    def coords(self) -> list[tuple[float, float]]:
        out = []
        for p in self.points:
            m = _HALF.match(p)
            if m:
                out.append((int(m.group(1)) + int(m.group(2) or 0) / 60, -float(m.group(3))))
        return out


def _dt(text) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def parse_nat_items(items: list) -> tuple[list[NatTrack], list[str]]:
    """Tracks from the source's message parts (one item per part). Unreadable items are reported, never guessed."""
    tracks: list[NatTrack] = []
    notes: list[str] = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or it.get("transaction_type") not in (None, "NAT_TRACK"):
            continue
        msg = str(it.get("condition_message") or "").replace("\r", "")
        lines = [ln.strip() for ln in msg.split("\n")]
        tmi = next((m.group(1) for ln in lines for m in [re.search(r"TMI IS (\d+)", ln)] if m), "")
        cur: Optional[NatTrack] = None
        for i, ln in enumerate(lines):
            m = _TRACK.match(ln)
            if m and i + 1 < len(lines) and _LVLS.match(lines[i + 1]):
                cur = NatTrack(m.group(1), m.group(2).split(), valid_from=_dt(it.get("start_datetime")),
                               valid_to=_dt(it.get("end_datetime")), message=str(it.get("notam_number_formatted") or ""),
                               published=str(it.get("last_updated") or ""), tmi=tmi, raw=ln)
                tracks.append(cur)
                continue
            lv = _LVLS.match(ln)
            if lv and cur is not None:
                vals = [int(x) for x in lv.group(2).split() if x.isdigit()]
                if lv.group(1) == "EAST":
                    cur.east_levels = vals
                else:
                    cur.west_levels = vals
                cur.raw += "\n" + ln
        if tmi:
            for t in tracks:
                if t.message == str(it.get("notam_number_formatted") or "") and not t.tmi:
                    t.tmi = tmi
        if cur is None and "TRACK" in msg.upper() and not any(_TRACK.match(x) for x in lines):
            notes.append(f"{it.get('notam_number_formatted') or 'NAT message'} part {it.get('part_no')}: no track lines.")
    for t in tracks:
        if t.valid_from is None or t.valid_to is None:
            notes.append(f"Track {t.ident}: validity time not readable - not used as available.")
    return tracks, notes


def flight_direction(dep_lon: Optional[float], dest_lon: Optional[float]) -> str:
    """'WEST' / 'EAST' when the flight crosses the North Atlantic (Europe/Middle East <-> North America), else ''."""
    if dep_lon is None or dest_lon is None:
        return ""
    if dep_lon > -30 and dest_lon < -50:
        return "WEST"
    if dep_lon < -50 and dest_lon > -30:
        return "EAST"
    return ""


_COORD7 = re.compile(r"^(\d{2})(\d{2})?N(\d{3})(\d{2})?W$")  # 62N020W / 6230N02000W


def _route_coords(route_text: str) -> list[tuple[float, float]]:
    out = []
    for tok in route_text.upper().split():
        m = _COORD7.match(tok)
        if m:
            out.append((int(m.group(1)) + int(m.group(2) or 0) / 60, -(int(m.group(3)) + int(m.group(4) or 0) / 60)))
    return out


def time_at_30w(std: datetime, eet: dict[str, str], direction: str) -> tuple[Optional[datetime], str]:
    """Time over 30W from the flight plan EET/ (a 30W point, else the oceanic FIR boundary); (None, why) if not known."""
    def plus(hhmm: str) -> Optional[datetime]:
        return std + timedelta(hours=int(hhmm[:2]), minutes=int(hhmm[2:])) if re.match(r"^\d{4}$", hhmm) else None
    for k, v in eet.items():
        m = _COORD7.match(k.upper())
        if m and int(m.group(3)) == 30 and plus(v):
            return plus(v), f"flight plan EET/ {k} {v} after STD"
    firs = [(k, v) for k, v in eet.items() if k.upper() in OCEANIC_FIRS.get(direction, ()) and plus(v)]
    if firs:
        k, v = min(firs, key=lambda x: x[1])
        return plus(v), f"flight plan EET/ oceanic FIR {k} {v} after STD (entry, not 30W - approximate)"
    return None, "no 30W point or oceanic FIR in the flight plan EET/"


@dataclass
class NatAnswer:
    direction: str  # 'WEST' / 'EAST' / ''
    status: str  # 'AVAILABLE' / 'POSSIBLE' / 'NONE' / 'NOT NAT' / 'UNKNOWN'
    summary: str
    t30: Optional[datetime] = None
    t30_basis: str = ""
    available: list[NatTrack] = field(default_factory=list)
    same_direction: list[NatTrack] = field(default_factory=list)
    route_track: str = ""  # track named or followed in the flight plan
    notes: list[str] = field(default_factory=list)


def nat_for_flight(tracks: list[NatTrack], direction: str, std: Optional[datetime], sta: Optional[datetime],
                   eet: Optional[dict[str, str]] = None, route_text: str = "",
                   cruise_fl: Optional[int] = None) -> NatAnswer:
    """Are OTS tracks in the flight's direction valid when it crosses 30W?"""
    if not direction:
        return NatAnswer("", "NOT NAT", "The flight does not cross the North Atlantic (by departure / destination).")
    word = "Westbound" if direction == "WEST" else "Eastbound"
    same = [t for t in tracks if t.levels(direction)]
    t30, basis = time_at_30w(std, eet or {}, direction) if std else (None, "no STD")
    ans = NatAnswer(direction, "UNKNOWN", "", t30, basis, same_direction=same)
    m = re.search(r"\bNAT\s?([A-Z])\b", route_text.upper())
    rc = set((round(a, 2), round(b, 2)) for a, b in _route_coords(route_text))
    follows = [t.ident for t in tracks if sum((round(a, 2), round(b, 2)) in rc for a, b in t.coords()) >= 3]
    ans.route_track = m.group(1) if m else (follows[0] if follows else "")
    if not tracks:
        ans.status, ans.summary = "UNKNOWN", "No NAT track message available (download failed or empty)."
        return ans
    usable = [t for t in same if t.valid_from and t.valid_to]
    if t30 is not None:
        ans.available = [t for t in usable if t.valid_from <= t30 <= t.valid_to]
        when = f"{t30:%d %H%MZ} ({basis})"
        if ans.available and "approximate" in basis:
            near = [t.ident for t in ans.available
                    if min(t30 - t.valid_from, t.valid_to - t30) < timedelta(minutes=60)]
            if near:
                ans.notes.append(f"Time at 30W is approximate and within 60 min of the validity limit of track(s) "
                                 f"{', '.join(near)} - check the 30W time in the flight plan.")
        if ans.available:
            ans.status = "AVAILABLE"
            ans.summary = (f"{word} NAT tracks available at 30W {when}: "
                           + ", ".join(t.ident for t in ans.available) + ".")
        else:
            ans.status = "NONE"
            ans.summary = f"No {word.lower()} NAT tracks valid at 30W {when}."
    else:
        win = [t for t in usable if std and sta and t.valid_from <= sta and t.valid_to >= std]
        ans.available = []
        if win:
            ans.status = "POSSIBLE"
            ans.summary = (f"{word} tracks valid during the flight ({', '.join(t.ident for t in win)}) - time at 30W "
                           f"not known ({basis}): check the oceanic entry time.")
            ans.same_direction = win + [t for t in same if t not in win]
        else:
            ans.status = "NONE"
            ans.summary = f"No {word.lower()} NAT tracks valid during the flight (STD-STA); time at 30W not known."
    if not same:
        valid = sorted({(t.valid_from, t.valid_to) for t in tracks if t.valid_from and t.valid_to})
        other = "eastbound" if direction == "WEST" else "westbound"
        ans.notes.append(f"Only {other} tracks are published now"
                         + (" (valid " + "; ".join(f"{a:%d %H%MZ}-{b:%d %H%MZ}" for a, b in valid) + ")" if valid
                            else "") + f" - the {word.lower()} tracks are not published yet.")
    if ans.route_track:
        t = next((x for x in tracks if x.ident == ans.route_track), None)
        if t is None:
            ans.notes.append(f"The flight plan uses track {ans.route_track}, which is not in the current message.")
        elif t not in ans.available and ans.status == "AVAILABLE":
            ans.notes.append(f"The flight plan uses track {t.ident}, which is NOT valid for this crossing.")
        elif cruise_fl and t.levels(direction) and cruise_fl not in t.levels(direction):
            ans.notes.append(f"Track {t.ident}: FL{cruise_fl} is not one of its {word.lower()} levels "
                             f"({' '.join(str(x) for x in t.levels(direction))}).")
        else:
            ans.notes.append(f"The flight plan follows track {t.ident}.")
    elif rc:
        ans.notes.append("The flight plan route uses its own coordinates (random route) - not an OTS track.")
    return ans


# ---------------------------------------------------------------- map (operator 2026-12-04: show the tracks on the map)

TRACK_COLOURS = ("#E53935", "#1E88E5", "#43A047", "#FB8C00", "#8E24AA", "#00ACC1", "#D81B60", "#8D6E63",
                 "#9E9D24", "#5C6BC0", "#7CB342", "#FFB300")


def track_colour(index: int) -> str:
    """A different colour per track (repeats after 12 tracks)."""
    return TRACK_COLOURS[index % len(TRACK_COLOURS)]


def track_geometry(track: NatTrack, lookup) -> tuple[list[tuple[str, Optional[float], Optional[float]]], list[str]]:
    """Track points as (name, lat, lon). Coordinate points (57/20, 5630/20) are exact; named points (PIKIL, HOIST) are
    placed with ``lookup(ident) -> [(lat, lon, ...)]`` - the candidate nearest the neighbouring coordinate point is
    used. A named point that cannot be placed keeps lat/lon None and is listed in the returned names."""
    raw: list[tuple[str, Optional[tuple[float, float]]]] = []
    for p in track.points:
        m = _HALF.match(p)
        raw.append((p, (int(m.group(1)) + int(m.group(2) or 0) / 60, -float(m.group(3))) if m else None))
    out, missing = [], []
    for i, (name, pos) in enumerate(raw):
        if pos is None:
            near = next((q for _n, q in (raw[i + 1:] + raw[:i][::-1]) if q is not None), None)
            cands = [(c[0], c[1]) for c in (lookup(name) or []) if c and len(c) >= 2]
            if cands:
                pos = min(cands, key=lambda c: ((c[0] - near[0]) ** 2 + (c[1] - near[1]) ** 2) if near else 0)
                if near and ((pos[0] - near[0]) ** 2 + (pos[1] - near[1]) ** 2) ** 0.5 > 25:
                    pos = None  # same ident far away (another region): not this point
            if pos is None:
                missing.append(name)
        out.append((name, pos[0] if pos else None, pos[1] if pos else None))
    return out, missing
