"""Flight package from the flight planning system (operator 2026-12-24). Pure (no Qt).

A package is a set of files, one per document, named '<KIND>_<flight>_<date>_(<print time>).PDF':

    OFP    operational flight plan (header, fuel, masses, MEL, remarks, filed ATC plan, EDTO table)
    AFP    ATC flight plan                     ETOP   EDTO critical fuel scenario
    MET    METAR / TAF per airport + SIGMET / AIRMET per FIR
    MSG    the dispatcher's message to the crew
    NOTAM  pilot briefing (aerodrome + en-route NOTAMs, SNOWTAMs)
    TRACK  NAT track message               WIND   winds and temperature summary
    SIG    SIGWX charts (pictures)         GRAPH  route / wind charts (pictures)

Everything that can be read as text is read; charts are shown as pictures (nothing is read from them). The kind is
taken from the file name and, when the name does not say, from the text. Nothing is guessed: what cannot be read is
listed in ``problems``. Company information items of the briefing are not shown (they may hold internal details).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .edto_page import EdtoPage, parse_edto_page

UTC = timezone.utc
KINDS = ("OFP", "AFP", "ETOP", "MET", "MSG", "NOTAM", "TRACK", "WIND", "SIG", "GRAPH")
CHART_KINDS = ("SIG", "GRAPH")

_STAMP = re.compile(r"\((\d{2})([A-Z]{3})_(\d{2})(\d{2})\)", re.I)          # '(23DEC_2214)'
_NAME_DATE = re.compile(r"_(\d{2}[A-Z]{3}\d{4})_", re.I)                    # '_23DEC2026_'
_MARK = re.compile(r"^\s*\$?B\s*$")                                          # '$B' / 'B' page markers


@dataclass
class PackageFile:
    path: str
    kind: str
    printed: Optional[datetime] = None
    text: str = ""
    problem: str = ""

    @property
    def name(self) -> str:
        return Path(self.path).name


@dataclass
class Sigmet:
    fir: str
    fir_name: str
    kind: str                      # SIGMET / AIRMET
    issued: str
    valid_from: Optional[datetime]
    valid_to: Optional[datetime]
    text: str
    phenomenon: str = ""
    levels: str = ""
    cancelled: bool = False


@dataclass
class Notice:
    """A NOTAM item of the briefing used in the summary (closures / outages)."""
    where: str                     # airport ICAO or FIR
    nid: str
    start: Optional[datetime]
    end: Optional[datetime]
    text: str
    why: str = ""                  # 'runway / aerodrome closure', 'route: UL619', ...


@dataclass
class WindRow:
    point: str
    fl: str
    temp: str
    filed: str


@dataclass
class Chart:
    kind: str                      # SIGWX / ROUTE / WIND
    title: str
    path: str
    valid: Optional[datetime] = None


@dataclass
class FlightPackage:
    files: list[PackageFile] = field(default_factory=list)
    flight: dict = field(default_factory=dict)       # number, date, dep, dest, std, sta, reg, type, block
    fpl: str = ""
    edto: Optional[EdtoPage] = None
    edto_source: str = ""
    taf_text: str = ""                               # airport blocks of the MET file (for the TAF box)
    airport_wx: dict = field(default_factory=dict)   # icao -> {"name", "metar", "taf"}
    sigmets: list[Sigmet] = field(default_factory=list)
    message: str = ""
    notam_text: str = ""                             # aerodrome NOTAMs + SNOWTAMs, converted (for the NOTAM box)
    notam_count: int = 0
    closures: list[Notice] = field(default_factory=list)
    route_notams: list[Notice] = field(default_factory=list)
    nat_text: str = ""
    nat_tracks: list[tuple[str, str]] = field(default_factory=list)
    descent_winds: list[tuple[str, str]] = field(default_factory=list)
    winds: list[WindRow] = field(default_factory=list)
    fuel: list[tuple[str, str, str]] = field(default_factory=list)
    masses: list[tuple[str, str, str]] = field(default_factory=list)
    mel: list[str] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)
    charts: list[Chart] = field(default_factory=list)
    # the OFP route log, departure to destination: (name, airway, lat, lon) of every point with a printed position
    route_points: list[tuple[str, str, float, float]] = field(default_factory=list)
    fir_entry: dict = field(default_factory=dict)    # FIR -> estimated entry time (from the ATC plan EET)
    route_firs: set = field(default_factory=set)     # FIRs listed in the briefing's en-route part
    problems: list[str] = field(default_factory=list)

    def file(self, kind: str) -> Optional[PackageFile]:
        """Newest file of a kind (by its print time)."""
        fs = [f for f in self.files if f.kind == kind]
        return max(fs, key=lambda f: f.printed or datetime.min.replace(tzinfo=UTC)) if fs else None


# ------------------------------------------------------------------------------------------------ files
def classify(name: str, text: str = "") -> str:
    head = Path(name).name.upper()
    m = re.match(r"^([A-Z]+)", head)
    word = m.group(1) if m else ""
    if word in KINDS:
        return word
    if word.startswith("AFP"):
        return "AFP"
    t = (text or "")[:4000].upper()
    for kind, key in (("OFP", "OPERATIONAL FLIGHTPLAN"), ("NOTAM", "OFFICIAL PILOT BRIEFING"),
                      ("MET", "DISPATCH MET"), ("WIND", "WINDS AND TEMP SUMMARY"), ("TRACK", "TRACKS FLS"),
                      ("GRAPH", "ROUTE CHART"), ("SIG", "PROGNOSTIC CHART"), ("ETOP", "CRITICAL FUEL SCENARIO"),
                      ("AFP", "(FPL-")):
        if key in t:
            return kind
    return ""


def printed_time(name: str) -> Optional[datetime]:
    """Print time from the file name: '..._23DEC2026_(23DEC_2214).PDF' -> 2026-12-23 22:14Z."""
    s, d = _STAMP.search(name), _NAME_DATE.search(name)
    if not s:
        return None
    year = int(d.group(1)[-4:]) if d else datetime.now(UTC).year
    try:
        t = datetime.strptime(f"{s.group(1)}{s.group(2).title()}{year} {s.group(3)}{s.group(4)}", "%d%b%Y %H%M")
    except ValueError:
        return None
    t = t.replace(tzinfo=UTC)
    if d:  # printed in late December for a flight in early January: previous year
        try:
            fd = datetime.strptime(d.group(1).title(), "%d%b%Y").replace(tzinfo=UTC)
            if t - fd > timedelta(days=200):
                t = t.replace(year=t.year - 1)
        except ValueError:
            pass
    return t


def _clean(text: str) -> str:
    return "\n".join(l.rstrip() for l in (text or "").replace("\r", "\n").split("\n") if not _MARK.match(l)).strip()


# ------------------------------------------------------------------------------------------------ OFP
_OFP_L1 = re.compile(r"^\s*(?P<num>[A-Z0-9]{3,8})\s+/\d+\s+(?P<date>\d{2}[A-Z]{3}\d{2})\s+(?P<dep>[A-Z]{4})/[A-Z0-9]{3}"
                     r"\s+(?P<std>\d{4})\b")
_OFP_L2 = re.compile(r"^\s*(?P<reg>[A-Z0-9]{4,7})\s+(?P<type>[A-Z0-9]{4,8})\s+(?P<dest>[A-Z]{4})/[A-Z0-9]{3}"
                     r"\s+(?P<sta>\d{4})\b")
_OFP_BLOCK = re.compile(r"^\s*\S+\s+(\d{1,2}:\d{2})\b")
_FUEL = re.compile(r"^\s*(TAXI|-?[A-Z]{4}|CONT\S*|ADD|FR|CF|MINBL|PEF|SUGBL|XTRA|EXTRA)\s+(\d{2,6})(?:\s+(\d{1,2}:\d{2}))?"
                   r"\s*$")
_MASS = re.compile(r"^\s*(ZFM|TOM|LM|ZFW|TOW|LW)\s+(\d{4,7})\s+(\d{4,7})")


def _read_ofp(pkg: FlightPackage, f: PackageFile) -> None:
    lines = f.text.split("\n")
    for i, ln in enumerate(lines[:12]):
        m = _OFP_L1.match(ln)
        if m and "number" not in pkg.flight:
            pkg.flight.update(number=m["num"], date=m["date"], dep=m["dep"], std=m["std"])
            if i + 1 < len(lines) and (m2 := _OFP_L2.match(lines[i + 1])):
                pkg.flight.update(reg=m2["reg"], type=m2["type"], dest=m2["dest"], sta=m2["sta"])
            if i + 2 < len(lines) and (m3 := _OFP_BLOCK.match(lines[i + 2])):
                pkg.flight["block"] = m3.group(1)
    if "number" not in pkg.flight:
        pkg.problems.append(f"{f.name}: flight header not read")
    section = ""
    for ln in lines:
        s = ln.strip()
        if s in ("REMARKS", "STANDARD", "RTNG", "FMS INIT LOAD", "ADD INFO"):
            section = s
            continue
        if s.startswith("MEL:"):
            pkg.mel = [x.strip() for x in s[4:].split("//") if x.strip()]
            continue
        if section == "REMARKS" and s and s != "--":
            pkg.remarks.append(s)
        if section == "STANDARD" and (m := _FUEL.match(ln)):
            pkg.fuel.append((m.group(1).lstrip("-"), m.group(2), m.group(3) or ""))
        if (m := _MASS.match(ln)):
            pkg.masses.append((m.group(1), m.group(2), m.group(3)))
        if s.startswith("OPERATIONAL FLIGHTPLAN") or s.startswith("DEST "):
            section = ""
    if not pkg.fpl:
        m = re.search(r"\(FPL-.*?\)", f.text, re.S)
        if m:
            pkg.fpl = m.group(0)
    pkg.route_points = ofp_route(lines, pkg.flight.get("dest", ""))


_LOG_NAME = re.compile(r"^(\S{1,7})?\s{2,}(\*?[A-Z0-9]{2,7})\b")
_LOG_POS = re.compile(r"^\s+(\d{2})(\d{2})([NS])(\d{3})(\d{2})([EW])\b")


def ofp_route(lines: list[str], dest: str) -> list[tuple[str, str, float, float]]:
    """The route log of the OFP ('AW  PSN  DST ...'): each point's line, then a line starting with its position
    (3159N03445E). Main route only - it ends at the destination (the alternate route follows). Positions as printed
    (degrees + minutes); points printed without a position (navaids by name) are left out."""
    out: list[tuple[str, str, float, float]] = []
    started, name, via = False, "", ""
    for ln in lines:
        if ln.lstrip().startswith("AW ") and "PSN" in ln:
            started = True
            continue
        if not started:
            continue
        mp = _LOG_POS.match(ln)
        if mp and name:
            lat = int(mp[1]) + int(mp[2]) / 60
            lon = int(mp[4]) + int(mp[5]) / 60
            if re.fullmatch(r"\d{4}[NS]", name):  # oceanic point in the short form '6310N' -> '63N010W'
                name = (f"{mp[1]}{mp[3]}{mp[4]}{mp[6]}" if mp[2] == mp[5] == "00"
                        else f"{mp[1]}{mp[2]}{mp[3]}{mp[4]}{mp[5]}{mp[6]}")
            out.append((name, via, -lat if mp[3] == "S" else lat, -lon if mp[6] == "W" else lon))
            name = ""
            continue
        mn = _LOG_NAME.match(ln)
        if mn and not ln.startswith(("SID:", "STAR:")):
            name, via = mn[2].lstrip("*"), (mn[1] or "")
            if out and dest and name == dest:
                break
            if name.isdigit() or len(name) < 2:
                name = ""
        elif not ln.startswith(" "):
            name = ""
    return out


# ------------------------------------------------------------------------------------------------ MET
_MET_PAGE = re.compile(r"^\s*(Dispatch MET\s*|\d{2}[A-Z]{3}\d{2}\s+\S+\s+[A-Z]{4}\s*-\s*[A-Z]{4}\s+page \d+/\d+\s*|_{10,}\s*)$",
                       re.I)
_MET_HDR = re.compile(r"^([A-Z]{4})\s+-\s*([A-Z0-9]{0,3})\s*-\s*(.+?)\s*$")
_SIG_START = re.compile(r"^(WS|WA|WC|WV)\s+(\d{6}Z)\s+(.*)$")
_PHEN = ("SEV TURB", "MOD TURB", "SEV ICE", "MOD ICE", "SEV MTW", "EMBD TS", "OBSC TS", "FRQ TS", "SQL TS", "ISOL TS",
         "OCNL TS", "TC ", "VA ", "VA CLD", "HVY DS", "HVY SS", "RDOACT CLD", "SFC VIS", "SFC WIND", "BKN CLD",
         "OVC CLD", "MT OBSC", "ISOL CB", "OCNL CB", "FRQ CB", "ISOL TCU", "OCNL TCU", "FRQ TCU")


def _valid(s: str, ref: Optional[datetime]) -> Optional[datetime]:
    """'231730' (DDhhmm) -> datetime in the month of the reference."""
    ref = ref or datetime.now(UTC)
    try:
        d, h, mi = int(s[:2]), int(s[2:4]), int(s[4:6])
        t = ref.replace(day=d, hour=h % 24, minute=mi, second=0, microsecond=0)
        if h == 24:
            t += timedelta(days=1)
        if (t - ref).days > 15:
            t = (t.replace(day=1) - timedelta(days=1)).replace(day=d)
        elif (ref - t).days > 15:
            t = (t.replace(day=28) + timedelta(days=4)).replace(day=d)
        return t
    except ValueError:
        return None


def _read_met(pkg: FlightPackage, f: PackageFile, ref: Optional[datetime]) -> None:
    lines = [l for l in f.text.split("\n") if not _MET_PAGE.match(l)]
    blocks: list[tuple[str, str, list[str]]] = []
    for ln in lines:
        m = _MET_HDR.match(ln.strip())
        if m and not _SIG_START.match(ln.strip()):
            blocks.append((m.group(1), m.group(3), [ln]))
        elif blocks:
            blocks[-1][2].append(ln)
    airport_parts = []
    for icao, name, body in blocks:
        joined = "\n".join(body).strip()
        if re.search(r"^\s*(SA|SP|FT|FC)\s+\d{6}Z", joined, re.M):
            airport_parts.append(joined)
            metar = re.search(r"^\s*(?:SA|SP)\s+(\d{6}Z.*?=)", joined, re.M | re.S)
            taf = re.search(r"^\s*(?:FT|FC)\s+(\d{6}Z.*?=)", joined, re.M | re.S)
            pkg.airport_wx[icao] = {"name": name,
                                    "metar": " ".join(metar.group(1).split()) if metar else "",
                                    "taf": " ".join(taf.group(1).split()) if taf else ""}
            continue
        cur: list[str] = []
        items: list[list[str]] = []
        for ln in body[1:]:
            s = ln.strip()
            if _SIG_START.match(s):
                cur = [s]
                items.append(cur)
            elif cur and s:
                cur.append(s)
        for it in items:
            text = " ".join(it)
            if any(s.fir == icao and s.text == text.rstrip("=") for s in pkg.sigmets):
                continue  # the MET file can list the same SIGMET twice: shown once
            m = _SIG_START.match(text)
            vm = re.search(r"VALID\s+(\d{6})/(\d{6})", text)
            kind = {"WS": "SIGMET", "WC": "SIGMET (TC)", "WV": "SIGMET (VA)", "WA": "AIRMET"}[m.group(1)]
            phen = next((p.strip() for p in _PHEN if p in text), "")
            lev = re.search(r"\b((?:SFC|\d{3,5}FT|FL\d{3})/(?:FL\d{3}|\d{3,5}FT|\d{3}))\b|\b(TOP (?:ABV )?FL\d{3})\b"
                            r"|\b((?:BLW|ABV) FL\d{3})\b", text)
            pkg.sigmets.append(Sigmet(icao, name, kind, m.group(2), _valid(vm.group(1), ref) if vm else None,
                                      _valid(vm.group(2), ref) if vm else None, text.rstrip("="), phen,
                                      next(g for g in lev.groups() if g) if lev else "", " CNL " in f" {text} "))
    pkg.taf_text = "\n\n".join(airport_parts)
    if not pkg.airport_wx:
        pkg.problems.append(f"{f.name}: no airport METAR / TAF read")


# ------------------------------------------------------------------------------------------------ NOTAM
_PB_ITEM = re.compile(r"^\s*(?:(?P<label>\S.*?)\s{2,})?\*?(?P<id>[A-Z0-9]{2,5}\s?[A-Z]?\d{4,5}/\d{2})\s*"
                      r"\((?P<date>\d{2} [A-Z]{3} \d{2})\)\s*$")
_PB_AREA = re.compile(r"^\s{0,2}([A-Z]{3,4}) / (\S.*?)\s*$")
_PB_VALID = re.compile(r"^\s*\*(\d{2} [A-Z]{3} \d{4} \d{2}:\d{2})\s*-\s*(\d{2} [A-Z]{3} \d{4} \d{2}:\d{2}|PERM)")
_PB_PAGE = re.compile(r"^\s*(Official Pilot Briefing\b.*|Trans ID:.*|\S+\s+\d{2}[A-Z]{3}\d{2}\s+\S+\s+\S+\s+[A-Z]{4}\s+"
                      r"\d{4}\s+[A-Z]{4}\s+\d{4}\+?\s+Creation Time:.*)$")
_CLOSE = re.compile(r"\b(CLSD|CLOSED|NOT AVBL|NOT AVAILABLE|UNAVBL|SUSPENDED)\b")
_RWY_AD = re.compile(r"^(RWY\s*\d{2}[LCR]?(?:/\d{2}[LCR]?)?|AD\b|AERODROME|APT\b|AIRPORT)")
_AID = re.compile(r"\b(ILS|LOC|GP|GS|GLS|RLLS|ALS|ALSF\S*|MALS\S*|PAPI|VASI|VOR|DME|NDB|TDZ LGT|RCLL|HIRL)\b.*"
                  r"\b(U/S|OUT OF SERVICE|NOT AVBL|UNSERVICEABLE|NOT MNT|UNMONITORED)\b")


def _pb_dt(s: str) -> Optional[datetime]:
    if s == "PERM":
        return None
    try:
        return datetime.strptime(s.title(), "%d %b %Y %H:%M").replace(tzinfo=UTC)
    except ValueError:
        return None


def briefing_items(text: str) -> list[tuple[str, str, str, str, Optional[datetime], Optional[datetime], str]]:
    """(section, area, label, id, start, end, text) of every item of a pilot briefing, page headers removed."""
    out = []
    section = area = ""
    cur: Optional[dict] = None

    def flush():
        if cur:
            body = "\n".join(cur["body"]).strip()
            out.append((cur["section"], cur["area"], cur["label"], cur["id"], cur["start"], cur["end"], body))

    for ln in (text or "").split("\n"):
        if _PB_PAGE.match(ln) or re.match(r"^\s*Page \d+(/\d+)?\s*$", ln):
            continue
        s = ln.strip()
        if s in ("LOAD-INFO", "SPECIAL INFO ITEMS", "GENERAL INFORMATION", "FLIGHT INFORMATION",
                 "FLIGHT LEG INFORMATION", "AERODROME INFORMATION", "ENROUTE INFORMATION", "AEROPLANE INFORMATION"):
            flush()
            cur, section, area = None, s, ""
            continue
        if (m := _PB_AREA.match(ln)):
            flush()
            cur, area = None, m.group(1)
            continue
        if (m := _PB_ITEM.match(ln)):
            flush()
            cur = {"section": section, "area": area, "label": (m["label"] or "").strip(), "id": m["id"],
                   "start": None, "end": None, "body": []}
            continue
        if cur is None:
            continue
        if not cur["body"] and not s:
            continue
        if not cur["body"] and cur["start"] is None and (v := _PB_VALID.match(ln)):
            cur["start"], cur["end"] = _pb_dt(v.group(1)), _pb_dt(v.group(2))
            continue
        cur["body"].append(s)
    flush()
    return out


def _is_notam_id(nid: str) -> bool:
    return bool(re.match(r"^[A-Z]{4}[A-Z]\d{4}/\d{2}$", nid))


def _overlaps(start, end, a: Optional[datetime], b: Optional[datetime]) -> bool:
    if a is None or b is None:
        return True
    return (start is None or start <= b) and (end is None or end >= a)


def route_elements(fpl: str) -> set[str]:
    """Airways and named points of the ATC plan route (item 15) - used to find en-route NOTAMs about the route."""
    m = re.search(r"-[NMK]\d{3,4}[FAMS]\d{3,4}\s+(.*?)\n-[A-Z]{4}\d{4}", fpl or "", re.S)
    if not m:
        return set()
    out = set()
    for tok in m.group(1).split():
        tok = tok.split("/")[0]
        if tok in ("DCT", "SID", "STAR") or re.match(r"^\d{2,4}[NS]\d{3,5}[EW]$", tok) or len(tok) < 2:
            continue
        if re.match(r"^[A-Z]{1,2}\d{1,4}[A-Z]?$|^[A-Z]{2,5}$|^[A-Z]{3,5}\d[A-Z]?$", tok):
            out.add(tok)
    return out


def _read_notams(pkg: FlightPackage, f: PackageFile, airports: list[str]) -> None:
    from .briefing import convert_pilot_briefing, is_pilot_briefing
    if is_pilot_briefing(f.text):
        pkg.notam_text, pkg.notam_count = convert_pilot_briefing(f.text)
    else:
        pkg.notam_text = f.text
    a, b = pkg.flight.get("std_dt"), pkg.flight.get("sta_dt")
    win = (a - timedelta(hours=1) if a else None, b + timedelta(hours=3) if b else None)
    route = route_elements(pkg.fpl)
    for section, area, label, nid, start, end, body in briefing_items(f.text):
        if section == "ENROUTE INFORMATION" and re.match(r"^[A-Z]{4}$", area):
            pkg.route_firs.add(area)
        if not _is_notam_id(nid) or not _overlaps(start, end, *win):
            continue  # company items are never shown; NOTAMs not in force around the flight are left out
        first = " ".join(body.split())
        if section == "AERODROME INFORMATION" and (not airports or area in airports):
            if _CLOSE.search(first) and _RWY_AD.match(first):
                pkg.closures.append(Notice(area, nid, start, end, first, "runway / aerodrome closure"))
            elif _AID.search(first):
                pkg.closures.append(Notice(area, nid, start, end, first, "approach / lighting aid out of service"))
        elif section == "ENROUTE INFORMATION" and route:
            words = set(re.findall(r"\b[A-Z][A-Z0-9]{1,5}\b", first))
            hit = sorted(words & route)
            if hit:  # every en-route NOTAM naming an airway / point of the route (closures marked)
                why = ("CLOSURE - " if _CLOSE.search(first) else "") + "route: " + ", ".join(hit)
                pkg.route_notams.append(Notice(area, nid, start, end, first, why))


# ------------------------------------------------------------------------------------------------ others
_WIND_ROW = re.compile(r"^\s*(?P<wp>[A-Z0-9]{2,7})\s+(?:(?P<fl>\d{3})\s+(?P<temp>[MP]\d{2})\s+(?P<filed>\d{3}/\d{2,3})\s+)?"
                       r"(?P<rest>(?:\d{3}/\d{2,3}[MP]\d{1,2}\s*)+)$")


def _read_wind(pkg: FlightPackage, f: PackageFile) -> None:
    for ln in f.text.split("\n"):
        if (m := re.match(r"^\s*FL(\d{3})\s+(\d{3}/\d{2,3})\s*$", ln)):
            pkg.descent_winds.append((m.group(1), m.group(2)))
        elif (m := _WIND_ROW.match(ln)):
            pkg.winds.append(WindRow(m["wp"], m["fl"] or "", m["temp"] or "", m["filed"] or ""))
    if not pkg.winds:
        pkg.problems.append(f"{f.name}: no en-route wind line read")


def _read_track(pkg: FlightPackage, f: PackageFile) -> None:
    pkg.nat_text = f.text
    for ln in f.text.split("\n"):
        m = re.match(r"^([A-Z])\s+([A-Z]{5}\s+(?:\d{2,4}/\d{2}\s+){3,}.*)$", ln.strip())
        if m:
            pkg.nat_tracks.append((m.group(1), " ".join(m.group(2).split())))


def _chart(pkg: FlightPackage, f: PackageFile) -> None:
    if f.kind == "SIG":
        m = re.search(r"SIG_(\S+)\s+(\d{2})(\d{2})\s+(\d{2}[A-Z]{3}\d{2})", f.name, re.I)
        valid = None
        if m:
            try:
                valid = datetime.strptime(f"{m.group(4).title()} {m.group(2)}{m.group(3)}", "%d%b%y %H%M"
                                          ).replace(tzinfo=UTC)
            except ValueError:
                valid = None
        title = f"SIGWX {m.group(1)} valid {valid:%d %b %H%MZ}" if m and valid else f"SIGWX ({f.name})"
        pkg.charts.append(Chart("SIGWX", title, f.path, valid))
    else:
        wx = re.compile(r"WX:\s*(\d{2}[A-Z]{3})\s+(\d{2}:\d{2})\s*UTC\s+(FL\d{3})")
        w = wx.search(f.text)
        if not w and f.path.lower().endswith(".pdf"):  # chart labels: the reading-order text splits the title
            try:
                from .pdf_text import pdf_text
                w = wx.search(pdf_text(f.path, sort=False))
            except Exception:  # noqa: BLE001 - title only
                w = None
        if w:
            pkg.charts.append(Chart("WIND", f"Wind chart {w.group(3)} at {w.group(1)} {w.group(2)}Z", f.path))
        else:
            pkg.charts.append(Chart("ROUTE", "Route chart", f.path))


def _times_from_fpl(pkg: FlightPackage) -> None:
    """STD / STA and FIR entry times from the ATC plan (item 13 off-blocks time, DOF, EET)."""
    fpl = " ".join((pkg.fpl or "").split())
    dep = re.search(r"-([A-Z]{4})(\d{4})\s+-", fpl)
    dof = re.search(r"\bDOF/(\d{6})\b", fpl)
    if not (dep and dof):
        return
    try:
        std = datetime.strptime(dof.group(1) + dep.group(2), "%y%m%d%H%M").replace(tzinfo=UTC)
    except ValueError:
        return
    pkg.flight["std_dt"] = std
    dest = re.search(r"-([A-Z]{4})(\d{2})(\d{2})((?:\s+[A-Z]{4})*)\s+-", fpl[dep.end():])
    if dest:
        pkg.flight["sta_dt"] = std + timedelta(hours=int(dest.group(2)), minutes=int(dest.group(3)))
        pkg.flight["fpl_dest"], pkg.flight["fpl_alts"] = dest.group(1), dest.group(4).split()
    eet = re.search(r"\bEET/((?:[A-Z0-9]{4,7}\d{4}\s*)+)", fpl)
    if eet:
        for tok in eet.group(1).split():
            if re.match(r"^[A-Z]{4}\d{4}$", tok):
                pkg.fir_entry[tok[:4]] = std + timedelta(hours=int(tok[4:6]), minutes=int(tok[6:8]))


# ------------------------------------------------------------------------------------------------ main
def read_package(paths: list[str], reader=None) -> FlightPackage:
    """Read the files of a package (or every file of the folders given). ``reader(path) -> text`` (default: PDF text
    layer / text file)."""
    from .pdf_text import PdfTextError, pdf_text

    def default_reader(p: str) -> str:
        return pdf_text(p) if p.lower().endswith(".pdf") else Path(p).read_text(encoding="utf-8", errors="replace")

    reader = reader or default_reader
    files: list[str] = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            files += sorted(str(x) for x in pp.iterdir() if x.suffix.lower() in (".pdf", ".txt"))
        elif pp.exists():
            files.append(str(pp))
    pkg = FlightPackage()
    seen_charts: set[tuple[str, int]] = set()
    for p in files:
        try:
            text = reader(p)
        except (OSError, PdfTextError, ValueError) as exc:
            text, problem = "", str(exc)
        else:
            problem = ""
        kind = classify(p, text)
        pf = PackageFile(p, kind, printed_time(Path(p).name), _clean(text), problem)
        if not kind:
            pkg.problems.append(f"{pf.name}: not recognised as a flight package document - not used")
        elif problem and kind not in CHART_KINDS:
            pkg.problems.append(f"{pf.name}: {problem}")
        if kind in CHART_KINDS:  # the same chart saved twice ('x.pdf' and 'x (1).pdf') is shown once
            key = (kind, Path(p).stat().st_size if Path(p).exists() else 0)
            if key in seen_charts:
                continue
            seen_charts.add(key)
        pkg.files.append(pf)
    if not pkg.files:
        pkg.problems.append("no flight package file found")
        return pkg
    ofp = pkg.file("OFP")
    afp = pkg.file("AFP")
    if afp:
        m = re.search(r"\(FPL-.*?\)", afp.text, re.S)
        pkg.fpl = m.group(0) if m else ""
    if ofp:
        _read_ofp(pkg, ofp)
    _times_from_fpl(pkg)
    ref = pkg.flight.get("std_dt")
    # EDTO table: the newest of the OFP / ETOP files (the OFP is usually printed last)
    cands = [f for f in (ofp, pkg.file("ETOP")) if f and "CRITICAL FUEL SCENARIO" in f.text.upper()]
    if cands:
        newest = max(cands, key=lambda f: f.printed or datetime.min.replace(tzinfo=UTC))
        pkg.edto, pkg.edto_source = parse_edto_page(newest.text), newest.name
    if (met := pkg.file("MET")):
        _read_met(pkg, met, ref)
    if (msg := pkg.file("MSG")):
        pkg.message = msg.text
    airports = [x for x in [pkg.flight.get("dep"), pkg.flight.get("dest")] if x]
    airports += [x for x in [pkg.flight.get("fpl_dest")] if x] + list(pkg.flight.get("fpl_alts") or [])
    airports += [a.icao for a in (pkg.edto.airports if pkg.edto else [])]
    airports += list(pkg.airport_wx)
    if (nt := pkg.file("NOTAM")):
        _read_notams(pkg, nt, sorted(set(airports)))
    if (wd := pkg.file("WIND")):
        _read_wind(pkg, wd)
    if (tr := pkg.file("TRACK")):
        _read_track(pkg, tr)
    for f in pkg.files:
        if f.kind in CHART_KINDS:
            _chart(pkg, f)
    pkg.charts.sort(key=lambda c: ({"SIGWX": 0, "WIND": 1, "ROUTE": 2}[c.kind],
                                   c.valid or datetime.min.replace(tzinfo=UTC)))
    for kind in ("OFP", "AFP", "MET", "NOTAM"):
        if not pkg.file(kind):
            pkg.problems.append(f"no {kind} file in the package")
    return pkg


# ------------------------------------------------------------------------------------------------ summaries
_WX = re.compile(r"^[+-]?(?:VC)?(?:MI|BC|PR|DR|BL|SH|TS|FZ)?(?:DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PO|SQ|FC|SS|DS)+$"
                 r"|^[+-]?(?:VC)?TS$")


def _sm(v: str) -> float:
    v = v.lstrip("PM")
    if " " in v:
        whole, frac = v.split(" ", 1)
        n, d = frac.split("/")
        return int(whole) + int(n) / int(d)
    if "/" in v:
        n, d = v.split("/")
        return int(n) / int(d)
    return float(v)


def weather_highlights(taf: str, metar: str = "") -> list[str]:
    """Short facts from a TAF / METAR as written (no decoding beyond the groups): strongest gust, wind shear,
    lowest visibility / ceiling in the TAF, significant weather."""
    out = []
    text = f"{metar} {taf}"
    gusts = [int(g) for g in re.findall(r"\b(?:\d{3}|VRB)\d{2,3}G(\d{2,3})KT\b", text)]
    if gusts:
        out.append(f"gusts up to {max(gusts)} kt")
    ws = sorted(set(re.findall(r"\bWS\d{3}/\d{5,6}KT\b", text)))
    if ws:
        out.append("wind shear " + ", ".join(ws))
    sm = re.findall(r"(?<![\d/])((?:\d )?[PM]?\d{1,2}(?:/\d{1,2})?)SM\b", taf)
    metric = [int(v) for v in re.findall(r"(?<![\d/])(\d{4})(?![\d/Z])", taf) if v != "9999"]
    low_sm = min(sm, key=lambda v: (_sm(v), v.startswith("P"))) if sm else ""
    if low_sm and not low_sm.startswith("P"):
        out.append(f"visibility down to {low_sm} SM")
    elif metric:
        out.append(f"visibility down to {min(metric)} m")
    ceil = [int(c) for c in re.findall(r"\b(?:BKN|OVC|VV)(\d{3})\b", taf)]
    if ceil:
        out.append(f"ceiling down to {min(ceil) * 100} ft")
    sig = sorted({tok for tok in taf.split() if _WX.match(tok)})
    if sig:
        out.append("weather " + " ".join(sig))
    return out

def sigmet_timing(s: Sigmet, entry: Optional[datetime], std: Optional[datetime] = None) -> str:
    if s.cancelled:
        return "cancelled"
    if std and s.valid_to and s.valid_to < std:
        return f"ends {s.valid_to:%H%MZ}, before departure"
    if entry is None:
        return "time over the FIR not in the flight plan - check"
    if s.valid_to and s.valid_to < entry:
        return f"ends {s.valid_to:%H%MZ}, before the flight enters ({entry:%H%MZ})"
    if s.valid_from and s.valid_from > entry + timedelta(hours=3):
        return f"starts {s.valid_from:%H%MZ}, after the flight enters ({entry:%H%MZ}) - check exit time"
    return f"VALID when the flight enters ({entry:%H%MZ}) - check position and levels"


def wind_extremes(rows: list[WindRow]) -> list[str]:
    out = []
    filed = [(int(r.filed.split("/")[1]), r) for r in rows if r.filed]
    if filed:
        sp, r = max(filed, key=lambda x: x[0])
        out.append(f"strongest filed wind {r.filed} kt at {r.point} (FL{r.fl})")
    temps = [(int(r.temp[1:]) * (-1 if r.temp.startswith("M") else 1), r) for r in rows if r.temp]
    if temps:
        t, r = min(temps, key=lambda x: x[0])
        out.append(f"lowest temperature {t} C at {r.point} (FL{r.fl})")
    return out


def ofp_route_of_files(paths: list[str], reader=None) -> tuple[dict, list[tuple[str, str, float, float]]]:
    """(flight: number / dep / dest ..., route log points) from the newest OFP among ``paths`` (files or folders) - only the
    OFP is read (quick; used for flights saved before the route was kept, and by the Map)."""
    from .pdf_text import PdfTextError, pdf_text
    files: list[Path] = []
    for p in paths:
        pp = Path(p)
        files += sorted(pp.iterdir()) if pp.is_dir() else [pp]
    ofps = [f for f in files if f.is_file() and f.suffix.lower() in (".pdf", ".txt") and classify(f.name) == "OFP"]
    ofps.sort(key=lambda f: (printed_time(f.name) or datetime.min.replace(tzinfo=timezone.utc), f.stat().st_mtime))
    for f in reversed(ofps):
        try:
            text = reader(str(f)) if reader else (pdf_text(str(f)) if f.suffix.lower() == ".pdf"
                                                   else f.read_text(encoding="utf-8", errors="replace"))
        except (OSError, PdfTextError, ValueError):
            continue
        pkg = FlightPackage()
        _read_ofp(pkg, PackageFile(str(f), "OFP", printed_time(f.name), _clean(text), ""))
        if pkg.route_points:
            return pkg.flight, pkg.route_points
    return {}, []
