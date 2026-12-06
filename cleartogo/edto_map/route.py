"""Flight route for the EDTO map from a pasted ICAO ATC flight plan (FPL) - operator 2026-11-18.

An FPL names its points but gives no positions for named fixes. Positions come only from data the app has; nothing is
guessed:
  * latitude/longitude points in the route (60N020W, 5930N03000W, 4620N07805W, ...)  -> exact;
  * airports (4-letter ICAO)                                                       -> bundled OurAirports list;
  * waypoints learned from EFB package flight plans (ARINC 633 XML: name + coordinates) -> local cache;
  * the dispatcher's Navigraph database (navdata.py), when installed                -> waypoints, VOR/NDB, airways;
  * radio navaids (VOR / NDB, 2-3 letters)                                         -> bundled OurAirports list.
When a name exists more than once worldwide, the candidate lying along the route is used.
Points without a known position are reported; the drawn line bridges them (dashed) between known neighbours.
Airways are drawn as straight lines between their entry and exit points (planning picture only).
"""

from __future__ import annotations

import csv
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .geo import distance_nm

RES = Path(__file__).resolve().parent.parent / "resources"

SPEED_LEVEL = re.compile(r"^[NKM]\d{3,4}(?:[FSAM]\d{3,4}|VFR)$")
AIRWAY = re.compile(r"^[A-Z]{1,2}\d{1,4}[A-Z]?$")
PROCEDURE = re.compile(r"^[A-Z]{2,5}\d{1,2}[A-Z]?$")  # SID / STAR designators, e.g. AGDAM2A
NAME = re.compile(r"^[A-Z]{2,5}$")
LATLON = [
    (re.compile(r"^(\d{2})([NS])(\d{3})([EW])$"), lambda m: (int(m[1]), 0, 0, m[2], int(m[3]), 0, 0, m[4])),
    (re.compile(r"^(\d{2})(\d{2})([NS])(\d{3})(\d{2})([EW])$"),
     lambda m: (int(m[1]), int(m[2]), 0, m[3], int(m[4]), int(m[5]), 0, m[6])),
    (re.compile(r"^(\d{2})(\d{2})(\d{2})([NS])(\d{3})(\d{2})(\d{2})([EW])$"),
     lambda m: (int(m[1]), int(m[2]), int(m[3]), m[4], int(m[5]), int(m[6]), int(m[7]), m[8])),
]
SKIP = {"DCT", "IFR", "VFR", "T", "OAT", "GAT"}


def parse_latlon(token: str) -> Optional[tuple[float, float]]:
    """ICAO item 15 significant point given as coordinates: 60N020W, 5930N03000W, 593000N0300000W."""
    for rx, f in LATLON:
        m = rx.match(token)
        if m:
            la, lam, las, ns, lo, lom, los, ew = f(m)
            if la > 90 or lo > 180 or lam > 59 or lom > 59 or las > 59 or los > 59:
                return None
            lat = (la + lam / 60 + las / 3600) * (-1 if ns == "S" else 1)
            lon = (lo + lom / 60 + los / 3600) * (-1 if ew == "W" else 1)
            return round(lat, 5), round(lon, 5)
    return None


# latitude printed with 2 or 3 degree digits ('N04028.2' = 40 deg 28.2 min), longitude with 3
_OFP_COORD = re.compile(r"^([NS])(\d{2,3}?)(\d{2}(?:\.\d+)?)\s+([EW])(\d{3})(\d{2}(?:\.\d+)?)$")


def parse_ofp_coordinates(text: str) -> Optional[tuple[float, float]]:
    """ARINC 633 OFP coordinates as printed: 'N04028.2 E05003.1'."""
    m = _OFP_COORD.match((text or "").strip())
    if not m:
        return None
    lat = (int(m[2]) + float(m[3]) / 60) * (-1 if m[1] == "S" else 1)
    lon = (int(m[5]) + float(m[6]) / 60) * (-1 if m[4] == "W" else 1)
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    return round(lat, 5), round(lon, 5)


# ------------------------------------------------------------------------------------------------ FPL parsing


@dataclass
class RouteItem:
    name: str  # point as written (DAFNA, 60N020W, LLBG)
    via: str = ""  # how it is reached from the previous point: 'DCT', an airway, '' (first) or 'SID/STAR'


@dataclass
class FplRoute:
    callsign: str = ""
    aircraft: str = ""  # ICAO type, e.g. A332
    departure: str = ""
    eobt: str = ""  # item 13 off-blocks time 'HHMM' (UTC)
    destination: str = ""
    total_eet: str = ""  # item 16 total estimated elapsed time 'HHMM' (airborne)
    alternates: list[str] = field(default_factory=list)
    enroute_alternates: list[str] = field(default_factory=list)  # item 18 RALT/
    items: list[RouteItem] = field(default_factory=list)  # departure + route points + destination
    route_text: str = ""
    dof: str = ""
    registration: str = ""
    eet: dict[str, str] = field(default_factory=dict)  # item 18 EET/: point or FIR -> 'HHMM' elapsed from take-off
    errors: list[str] = field(default_factory=list)


def parse_fpl(text: str) -> FplRoute:
    """ICAO FPL message '(FPL-ACID-RULES-TYPE/WAKE-EQUIP-ADEPhhmm-ROUTE-ADEShhmm ALTN-ITEM18)'."""
    r = FplRoute()
    t = " ".join((text or "").upper().split())
    m = re.search(r"\(?\s*FPL-(.*?)\)?\s*$", t)
    if not m:
        r.errors.append("No ICAO flight plan found - paste the whole message starting with '(FPL-'.")
        return r
    parts = m.group(1).split("-")
    if len(parts) < 7:
        r.errors.append("Flight plan incomplete - expected callsign, rules, type, equipment, departure, route, "
                        "destination.")
        return r
    r.callsign = parts[0].strip()
    r.aircraft = parts[2].split("/")[0].strip()
    dep = parts[4].strip()
    r.departure = dep[:4]
    r.eobt = dep[4:8] if re.match(r"^[A-Z]{4}\d{4}$", dep[:8]) else ""
    route = parts[5].strip()
    r.route_text = route
    dest_f = parts[6].split()
    if dest_f:
        r.destination = dest_f[0][:4]
        r.total_eet = dest_f[0][4:8] if re.match(r"^[A-Z]{4}\d{4}$", dest_f[0][:8]) else ""
        r.alternates = [x[:4] for x in dest_f[1:] if re.match(r"^[A-Z]{4}$", x[:4])]
    item18 = "-".join(parts[7:])
    for key, val in re.findall(r"\b([A-Z]{3,4})/(.*?)(?=\s+[A-Z]{3,4}/|$)", item18):
        if key == "RALT":
            r.enroute_alternates = [x for x in val.split() if re.match(r"^[A-Z]{4}$", x)]
        elif key == "DOF":
            r.dof = val.strip()
        elif key == "REG":
            r.registration = val.strip()
        elif key == "EET":
            for tok in val.split():
                m2 = re.match(r"^(.*\D)(\d{4})$", tok)
                if m2:
                    r.eet[m2.group(1)] = m2.group(2)
    if not re.match(r"^[A-Z]{4}$", r.departure) or not re.match(r"^[A-Z]{4}$", r.destination):
        r.errors.append("Departure / destination not recognised in the flight plan.")
    r.items = [RouteItem(r.departure)] + _route_items(route) + [RouteItem(r.destination, "DCT")]
    return r


def is_fpl(text: str) -> bool:
    return "FPL-" in (text or "").upper()


def parse_route_only(text: str, departure: str = "", destination: str = "") -> FplRoute:
    """Route text only (ICAO item 15, without the '(FPL-' message), operator 2026-11-20. A 4-letter airport written
    first / last in the text ('LLBG SUVAS ... PARCH KJFK') is taken as departure / destination; otherwise the given
    departure / destination (e.g. from the Dispatch Flow flight) is used, and with neither only the route is drawn."""
    r = FplRoute()
    toks = " ".join((text or "").upper().split()).split()
    if not toks:
        r.errors.append("No route found.")
        return r
    # 4 letters = an airport (fixes have 5 letters, navaids 2-3): 'LLBG' or 'LLBG2230'
    ad = re.compile(r"^([A-Z]{4})(\d{4})?$")
    dep = ad.match(toks[0]) if len(toks) > 1 else None
    if dep:
        r.departure, r.eobt, toks = dep.group(1), dep.group(2) or "", toks[1:]
    des = ad.match(toks[-1]) if len(toks) > 1 else None
    if des:
        r.destination, r.total_eet, toks = des.group(1), des.group(2) or "", toks[:-1]
    r.route_text = " ".join(toks)
    r.departure = r.departure or (departure or "").strip().upper()
    r.destination = r.destination or (destination or "").strip().upper()
    items = _route_items(r.route_text)
    if not items:
        r.errors.append("No route points found in the pasted text.")
        return r
    r.items = (([RouteItem(r.departure)] if r.departure else []) + items
               + ([RouteItem(r.destination, "DCT")] if r.destination else []))
    return r


def _route_items(route: str) -> list[RouteItem]:
    items: list[RouteItem] = []
    via = "DCT"
    for i, tok in enumerate(route.split()):
        tok = tok.split("/")[0]
        if not tok or tok in SKIP or (i == 0 and SPEED_LEVEL.match(tok)) or SPEED_LEVEL.match(tok):
            if tok == "DCT":
                via = "DCT"
            continue
        if parse_latlon(tok):
            items.append(RouteItem(tok, via))
            via = "DCT"
        elif AIRWAY.match(tok) and not NAME.match(tok):
            via = tok
        elif PROCEDURE.match(tok) and not NAME.match(tok):
            via = "SID/STAR"
        elif NAME.match(tok):
            items.append(RouteItem(tok, via))
            via = "DCT"
    return items


# ------------------------------------------------------------------------------------------------ reference data


_NAVAIDS: Optional[dict[str, list[tuple[float, float, str]]]] = None


def navaids() -> dict[str, list[tuple[float, float, str]]]:
    """ident -> [(lat, lon, 'VOR-DME Boston US'), ...] from the bundled OurAirports list."""
    global _NAVAIDS
    if _NAVAIDS is None:
        _NAVAIDS = {}
        path = RES / "navaids.csv"
        if path.exists():
            with path.open(encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    _NAVAIDS.setdefault(row["ident"], []).append(
                        (float(row["lat"]), float(row["lon"]), f"{row['type']} {row['name']} {row['country']}"))
    return _NAVAIDS


class WaypointStore:
    """Waypoints learned from EFB package flight plans (ARINC 633 XML), cached as JSON (local data folder)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.points: dict[str, list[float]] = {}
        self.scanned: dict[str, list[float]] = {}  # file -> [mtime, size]
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                def ok(v) -> bool:  # [lat, lon] as real numbers in range - anything else in the file is ignored
                    return (isinstance(v, list) and len(v) == 2
                            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
                            and abs(v[0]) <= 90 and abs(v[1]) <= 180)
                self.points = {str(k): v for k, v in d.get("points", {}).items() if ok(v)}
                self.scanned = d["scanned"] if isinstance(d.get("scanned"), dict) else {}
            except (ValueError, OSError, AttributeError):
                pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"points": self.points, "scanned": self.scanned}), encoding="utf-8")

    def learn_text(self, xml: str) -> int:
        """Add every <Waypoint waypointId=...><Coordinates>N04028.2 E05003.1</Coordinates> of an OFP."""
        if "<Waypoint" not in xml or "<Coordinates" not in xml:
            return 0
        n = 0
        for m in re.finditer(r'<Waypoint\b[^>]*\bwaypointId="([A-Z0-9]{2,7})"[^>]*>\s*<Coordinates[^>]*>([^<]+)'
                             r'</Coordinates>', xml):
            pos = parse_ofp_coordinates(m.group(2))
            if pos:
                self.points[m.group(1)] = [pos[0], pos[1]]
                n += 1
        return n

    def scan_folder(self, folder: Path, max_member_mb: int = 20) -> tuple[int, int]:
        """Read new EFB packages (.zip) and flight plan .xml files in ``folder``. Returns (files read, points)."""
        files = points = 0
        folder = Path(folder)
        if not folder.is_dir():
            return 0, 0
        for f in sorted(folder.iterdir()):
            if f.suffix.lower() not in (".zip", ".xml") or not f.is_file():
                continue
            st = f.stat()
            key, sig = str(f), [st.st_mtime, st.st_size]
            if self.scanned.get(key) == sig:
                continue
            try:
                if f.suffix.lower() == ".xml":
                    if st.st_size <= max_member_mb * 1_000_000:
                        points += self.learn_text(f.read_text(encoding="utf-8", errors="replace"))
                else:
                    with zipfile.ZipFile(f) as z:
                        for info in z.infolist():
                            if info.filename.lower().endswith(".xml") and info.file_size <= max_member_mb * 1_000_000:
                                points += self.learn_text(z.read(info).decode("utf-8", "replace"))
                files += 1
            except (zipfile.BadZipFile, OSError, KeyError, RuntimeError):
                pass
            self.scanned[key] = sig
        if files:
            self.save()
        return files, points


# ------------------------------------------------------------------------------------------------ resolution


@dataclass
class RoutePoint:
    name: str
    via: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    source: str = ""  # 'coordinates' / 'airport' / 'EFB flight plan' / 'navaid ...' / '' unknown
    eet: str = ""  # elapsed time from take-off at this point (item 18 EET/), 'HHMM'

    @property
    def placed(self) -> bool:
        return self.lat is not None


def resolve(route: FplRoute, airport_pos: Callable[[str], Optional[tuple]], store: Optional[WaypointStore],
            navdata=None) -> list[RoutePoint]:
    """Position every route point from the data available (see module docstring), then expand airways into their
    intermediate points when a navigation database is installed."""
    pts = [RoutePoint(it.name, it.via, eet=route.eet.get(it.name, "")) for it in route.items]
    pending: list[tuple[int, list[tuple[float, float, str]]]] = []  # names with several candidates (or navaids)
    for i, p in enumerate(pts):
        ll = parse_latlon(p.name)
        if ll:
            p.lat, p.lon, p.source = ll[0], ll[1], "coordinates"
            continue
        if len(p.name) == 4:
            pos = airport_pos(p.name)
            if pos:
                p.lat, p.lon, p.source = pos[0], pos[1], "airport"
                continue
        cands = navdata.candidates(p.name) if navdata is not None else []
        if len(cands) == 1:
            p.lat, p.lon, p.source = cands[0]
            continue
        if cands:
            pending.append((i, cands))
            continue
        if store is not None and p.name in store.points:
            p.lat, p.lon = store.points[p.name]
            p.source = "EFB flight plan"
            continue
        if p.name in navaids():
            pending.append((i, [(la, lo, f"navaid {d}") for la, lo, d in navaids()[p.name]]))
    # names that exist more than once worldwide: the candidate along the route between the placed points before and
    # after it (smallest detour), accepted only if the detour is plausible
    for i, cands in pending:
        prev, nxt = _placed(pts, i, -1), _placed(pts, i, 1)

        def detour(cand):
            if prev and nxt:
                return (distance_nm(prev[0], prev[1], cand[0], cand[1]) + distance_nm(cand[0], cand[1], nxt[0], nxt[1])
                        - distance_nm(prev[0], prev[1], nxt[0], nxt[1]))
            ref = prev or nxt
            return distance_nm(ref[0], ref[1], cand[0], cand[1]) if ref else 0.0
        if not (prev or nxt):
            continue
        best = min(cands, key=detour)
        leg = distance_nm(prev[0], prev[1], nxt[0], nxt[1]) if prev and nxt else 0.0
        if detour(best) <= max(300.0, 0.25 * leg) or (not (prev and nxt) and detour(best) < 1500):
            pts[i].lat, pts[i].lon, pts[i].source = best
    return _expand_airways(pts, navdata) if navdata is not None else pts


def _expand_airways(pts: list[RoutePoint], navdata) -> list[RoutePoint]:
    """Insert the intermediate points of every airway segment whose entry and exit are placed."""
    out: list[RoutePoint] = []
    for k, p in enumerate(pts):
        if k and p.placed and AIRWAY.match(p.via or "") and out and out[-1].placed:
            a = out[-1]
            mid = navdata.airway_path(p.via, a.name, (a.lat, a.lon), p.name, (p.lat, p.lon))
            if mid is not None:
                out.extend(RoutePoint(n, p.via, la, lo, f"airway {p.via}") for n, la, lo in mid)
                p.source = p.source + f" (airway {p.via} followed)"
        out.append(p)
    return out


def _placed(pts: list[RoutePoint], i: int, step: int) -> Optional[tuple[float, float]]:
    """Nearest placed point before (step -1) or after (step +1) index i."""
    j = i + step
    while 0 <= j < len(pts):
        if pts[j].placed:
            return pts[j].lat, pts[j].lon  # type: ignore[return-value]
        j += step
    return None


def aircraft_family(icao_type: str) -> str:
    t = (icao_type or "").upper()
    if t.startswith("A33"):
        return "A330"
    if t.startswith(("A32", "A31", "A20", "A21", "A19")):
        return "A320"
    return ""


def fmt_eet(hhmm: str) -> str:
    """'0629' -> '+6:29' (elapsed from take-off)."""
    return f"+{int(hhmm[:2])}:{hhmm[2:]}" if len(hhmm) == 4 and hhmm.isdigit() else ""


def fir_eets(route: FplRoute, placed_names: set[str]) -> list[str]:
    """EET/ entries that are not route points (FIR boundaries), as 'LCCC +0:12'."""
    return [f"{k} {fmt_eet(v)}" for k, v in route.eet.items() if k not in placed_names and fmt_eet(v)]


def fpl_times(route: FplRoute, today=None):
    """(off-blocks UTC, arrival UTC = off-blocks + total EET, note) from items 13 / 16 and DOF/.

    The EET is airborne time: the arrival has no taxi time in it. Without DOF/ the date of today (UTC) is used and
    said so. None values when the times are not in the flight plan."""
    from datetime import datetime, timedelta, timezone
    if not re.match(r"^\d{4}$", route.eobt or "") or int(route.eobt[:2]) > 23 or int(route.eobt[2:]) > 59:
        return None, None, "Off-blocks time not found in the flight plan (item 13)."
    notes = []
    day = None
    if re.match(r"^\d{6}$", route.dof or ""):
        try:
            day = datetime.strptime(route.dof, "%y%m%d").date()
        except ValueError:
            day = None
    if day is None:
        day = today or datetime.now(timezone.utc).date()
        notes.append("no DOF/ in the flight plan - today's date used")
    off = datetime(day.year, day.month, day.day, int(route.eobt[:2]), int(route.eobt[2:]), tzinfo=timezone.utc)
    arr = None
    if re.match(r"^\d{4}$", route.total_eet or ""):
        arr = off + timedelta(hours=int(route.total_eet[:2]), minutes=int(route.total_eet[2:]))
        notes.append("STA = off-blocks + EET, no taxi time")
    else:
        notes.append("total EET not found (item 16) - enter STA")
    return off, arr, "; ".join(notes)
