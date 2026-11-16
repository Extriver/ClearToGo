"""Split a pasted briefing (METARs, TAFs and NOTAMs in any order) into per-airport texts.

Operator decision 2026-11-16: no live data feeds - the dispatcher pastes the weather and NOTAMs and the app
extracts what is relevant. This module only sorts the text; nothing is changed or invented:
* METAR / SPECI and TAF are assigned by their station identifier;
* NOTAMs are assigned by their A) location(s) (FAA domestic: by location);
* if several METARs / TAFs exist for one airport, the latest (observation / issue time) is used and the others
  are reported as not used;
* every report that cannot be assigned to a flight airport is listed - never silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .metar import parse_metar
from .notam import parse_notam
from .taf import parse_taf

_NOTAM_START = re.compile(r"^\(?[A-Z]\d{4}/\d{2}\s+NOTAM[NRC]\b|^!")
_TAF_START = re.compile(r"^TAF\b")
_METAR_KEYWORD = re.compile(r"^(METAR|SPECI)\b")
_METAR_BARE = re.compile(r"^(COR\s+)?[A-Z][A-Z0-9]{3}\s+\d{6}Z\b")
# bare TAF without the 'TAF' keyword: station, issue time, validity period ('KJFK 162030Z 1620/1724 ...')
_TAF_BARE = re.compile(r"^(AMD\s+|COR\s+)?[A-Z][A-Z0-9]{3}\s+\d{6}Z\s+\d{4}/\d{4}\b")


@dataclass
class BriefingResult:
    per_airport: dict[str, dict[str, str]] = field(default_factory=dict)  # icao -> {"metar","taf","notam"}
    notes: list[str] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)


_HEADER = re.compile(r"^([A-Z]{4})\s*-\s*[A-Z0-9]{0,4}\s*-\s*\S")  # "CYYR -YYR - GOOSE BAY"
_RWY_LINE = re.compile(r"^\d{2}[LCR]?/\d{2}[LCR]?\s+\d{3,5}(\s+\d{2}[LCR]?/\d{2}[LCR]?\s+\d{3,5})*\s*$")
_SA_FT = re.compile(r"^(SA|SP|FT|FC)\s+(\d{6}Z\b.*)$")  # SA/SP = METAR/SPECI, FT/FC = TAF (long/short)


def normalize_briefing(text: str, default_station: Optional[str] = None) -> str:
    """Convert the company briefing layout into standard reports.

        CYYR -YYR - GOOSE BAY          header: sets the station for the following SA / FT reports
        08/26  11052 15/33  9584       runway / length (ft) line -> 'RUNWAYS CYYR 08/26 11052 15/33 9584'
        SA 161800Z 30010KT ...=        METAR  -> 'METAR CYYR 161800Z ...'
        FT 161740Z 1618/1724 ...=      TAF    -> 'TAF CYYR 161740Z 1618/1724 ...'

    Without a header, ``default_station`` (e.g. the airport whose box the text was pasted into) is used.
    """
    out: list[str] = []
    station = default_station.upper() if default_station else None
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        s = line.strip()
        h = _HEADER.match(s)
        if h:
            station = h.group(1)
            out.append("")  # a header always starts a new report group
            continue
        if _RWY_LINE.match(s):
            if station:
                out.append(f"RUNWAYS {station} {' '.join(s.split())}")
            continue
        m = _SA_FT.match(s)
        if m and station:
            kind = {"SA": "METAR", "SP": "SPECI", "FT": "TAF", "FC": "TAF"}[m.group(1)]
            out.append(f"{kind} {station} {m.group(2)}")
            continue
        out.append(line)
    return "\n".join(out)


def _blocks(text: str) -> list[tuple[str, str]]:
    """Split into (kind, raw) blocks: METAR, TAF, NOTAM or TEXT."""
    lines = normalize_briefing(text).replace("\r\n", "\n").split("\n")
    out: list[list] = []
    for line in lines:
        s = line.strip()
        if not s:
            if out and out[-1][0] in ("METAR", "TAF"):  # blank line ends a weather report
                out[-1][2] = True
            continue
        kind = None
        if s.startswith("RUNWAYS "):
            out.append(["RUNWAYS", [s[8:]], True])
            continue
        if _NOTAM_START.match(s):
            kind = "NOTAM"
        elif s.startswith("SPECI "):
            kind = "METAR"
        elif _TAF_START.match(s):
            kind = "TAF"
        elif _METAR_KEYWORD.match(s):
            kind = "METAR"
        elif _TAF_BARE.match(s) and not (out and out[-1][0] == "NOTAM"):
            kind = "TAF"
            s = "TAF " + s  # keyword added so the TAF parser reads it; the report text is otherwise unchanged
        elif _METAR_BARE.match(s) and not (out and out[-1][0] == "NOTAM"):
            kind = "METAR"  # bare 'XXXX DDHHMMZ' inside a NOTAM text is treated as NOTAM text
        if kind:
            out.append([kind, [s], s.endswith("=")])
        elif out and not out[-1][2]:
            out[-1][1].append(s)
            if s.endswith("=") and out[-1][0] != "NOTAM":
                out[-1][2] = True
        else:
            out.append(["TEXT", [s], True])
    return [(k, "\n".join(ls) if k == "NOTAM" else " ".join(ls)) for k, ls, _ in out]


def _station(raw: str) -> str:
    toks = [t for t in raw.replace("=", " ").split() if t not in ("METAR", "SPECI", "TAF", "AMD", "COR", "RTD")]
    return toks[0].upper() if toks and re.match(r"^[A-Z][A-Z0-9]{3}$", toks[0].upper()) else ""


def split_briefing(text: str, airports: list[str], reference: Optional[datetime] = None) -> BriefingResult:
    reference = reference or datetime.now(timezone.utc)
    codes = [a.upper() for a in airports if a]
    res = BriefingResult(per_airport={c: {"metar": "", "taf": "", "notam": "", "runways": ""} for c in codes})
    metars: dict[str, list[tuple[Optional[datetime], str]]] = {}
    tafs: dict[str, list[tuple[Optional[datetime], str]]] = {}
    notams: dict[str, list[str]] = {}
    for kind, raw in _blocks(text):
        if kind == "RUNWAYS":
            st, _, rwys = raw.partition(" ")
            if st in codes:
                res.per_airport[st]["runways"] = rwys
            continue
        if kind in ("METAR", "TAF"):
            st = _station(raw)
            if st not in codes:
                res.unassigned.append(f"{kind} {st or '(station not recognised)'}: {raw[:80]}")
                continue
            if kind == "METAR":
                metars.setdefault(st, []).append((parse_metar(raw, reference).observed_at, raw))
            else:
                tafs.setdefault(st, []).append((parse_taf(raw, reference).issued_at, raw))
        elif kind == "NOTAM":
            n = parse_notam(raw)
            hits = [c for c in codes if n.applies_to(c)]
            if not hits:
                res.unassigned.append(f"NOTAM {n.notam_id or '(no id)'} {' '.join(n.locations) or '(no location)'}")
                continue
            for c in hits:
                notams.setdefault(c, []).append(raw)
        else:
            res.unassigned.append(f"Text not recognised: {raw[:80]}")

    def latest(items: list[tuple[Optional[datetime], str]], label: str, icao: str) -> str:
        if len(items) == 1:
            return items[0][1]
        known = [x for x in items if x[0] is not None]
        if not known:
            res.notes.append(f"{icao}: {len(items)} {label}s without readable time - the last one pasted is used.")
            return items[-1][1]
        best = max(known, key=lambda x: x[0])
        res.notes.append(f"{icao}: {len(items)} {label}s pasted - latest ({best[0]:%d %H:%MZ}) used, "
                         f"{len(items) - 1} older not used.")
        return best[1]

    for c in codes:
        if c in metars:
            res.per_airport[c]["metar"] = latest(metars[c], "METAR", c)
        if c in tafs:
            res.per_airport[c]["taf"] = latest(tafs[c], "TAF", c)
        if c in notams:
            res.per_airport[c]["notam"] = "\n\n".join(notams[c])
    return res


_RWY_PAIR = re.compile(r"(\d{2}[LCR]?)/(\d{2}[LCR]?)\s+(\d{3,5})")


def parse_runway_line(text: str) -> list[tuple[str, str, int]]:
    """'08/26 11052 15/33 9584' -> [('08', '26', 11052), ('15', '33', 9584)] (length in feet, as briefed)."""
    return [(a, b, int(n)) for a, b, n in _RWY_PAIR.findall(text or "")]


def extract_runways(text: str, default_station: Optional[str] = None) -> tuple[str, dict[str, str]]:
    """Normalise a pasted box and take the runway lines out of it: (report text, {icao: runway line})."""
    keep, rwys = [], {}
    for line in normalize_briefing(text, default_station).split("\n"):
        if line.startswith("RUNWAYS "):
            st, _, r = line[8:].partition(" ")
            rwys[st] = r
        else:
            keep.append(line)
    return "\n".join(keep).strip(), rwys
