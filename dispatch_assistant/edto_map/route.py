"""Flight route for the EDTO map from a pasted ICAO ATC flight plan (FPL) - operator 2026-11-18.

An FPL names its points but gives no positions for named fixes. Positions come only from data the app has; nothing is
guessed:
  * latitude/longitude points in the route (60N020W, 5930N03000W, 4620N07805W, ...)  -> exact;
  * airports (4-letter ICAO)                                                       -> bundled OurAirports list;
  * waypoints learned from EFB package flight plans (ARINC 633 XML: name + coordinates) -> local cache;
  * radio navaids (VOR / NDB, 2-3 letters)                                         -> bundled OurAirports list,
    the candidate nearest to the route when an ident exists more than once.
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
    destination: str = ""
    alternates: list[str] = field(default_factory=list)
    enroute_alternates: list[str] = field(default_factory=list)  # item 18 RALT/
    items: list[RouteItem] = field(default_factory=list)  # departure + route points + destination
    route_text: str = ""
    dof: str = ""
    registration: str = ""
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
    route = parts[5].strip()
    r.route_text = route
    dest_f = parts[6].split()
    if dest_f:
        r.destination = dest_f[0][:4]
        r.alternates = [x[:4] for x in dest_f[1:] if re.match(r"^[A-Z]{4}$", x[:4])]
    item18 = "-".join(parts[7:])
    for key, val in re.findall(r"\b([A-Z]{3,4})/(.*?)(?=\s+[A-Z]{3,4}/|$)", item18):
        if key == "RALT":
            r.enroute_alternates = [x for x in val.split() if re.match(r"^[A-Z]{4}$", x)]
        elif key == "DOF":
            r.dof = val.strip()
        elif key == "REG":
            r.registration = val.strip()
    if not re.match(r"^[A-Z]{4}$", r.departure) or not re.match(r"^[A-Z]{4}$", r.destination):
        r.errors.append("Departure / destination not recognised in the flight plan.")
    r.items = [RouteItem(r.departure)] + _route_items(route) + [RouteItem(r.destination, "DCT")]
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
                self.points = {k: v for k, v in d.get("points", {}).items() if isinstance(v, list) and len(v) == 2}
                self.scanned = d.get("scanned", {})
            except (ValueError, OSError):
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

    @property
    def placed(self) -> bool:
        return self.lat is not None


def resolve(route: FplRoute, airport_pos: Callable[[str], Optional[tuple]], store: Optional[WaypointStore]
            ) -> list[RoutePoint]:
    """Position every route point from the data available (see module docstring)."""
    pts = [RoutePoint(it.name, it.via) for it in route.items]
    nav_pending: list[int] = []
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
        if store is not None and p.name in store.points:
            p.lat, p.lon = store.points[p.name]
            p.source = "EFB flight plan"
            continue
        if p.name in navaids():
            nav_pending.append(i)
    # navaids last (idents repeat worldwide): the candidate that lies along the route between the placed points
    # before and after it (smallest detour) - accepted only if the detour is plausible
    for i in nav_pending:
        prev, nxt = _placed(pts, i, -1), _placed(pts, i, 1)
        cands = navaids()[pts[i].name]

        def detour(cand):
            if prev and nxt:
                return (distance_nm(prev[0], prev[1], cand[0], cand[1]) + distance_nm(cand[0], cand[1], nxt[0], nxt[1])
                        - distance_nm(prev[0], prev[1], nxt[0], nxt[1]))
            ref = prev or nxt
            return distance_nm(ref[0], ref[1], cand[0], cand[1]) if ref else 0.0
        best = min(cands, key=detour) if (prev or nxt or len(cands) == 1) else None
        if best is None:
            continue
        leg = distance_nm(prev[0], prev[1], nxt[0], nxt[1]) if prev and nxt else 0.0
        if detour(best) <= max(300.0, 0.25 * leg) or (not (prev and nxt) and detour(best) < 1500):
            pts[i].lat, pts[i].lon, pts[i].source = best[0], best[1], f"navaid {best[2]}"
    return pts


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
