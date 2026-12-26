"""Bundled static geodata (offline): airport coordinates and coastlines.

* resources/airports_coords.csv - from OurAirports (public domain), airports with a 4-letter ICAO code.
* resources/coastline_50m.json - Natural Earth 1:50m coastline (public domain), simplified to 0.01 deg.
* resources/countries_50m.json - Natural Earth admin-0 boundary lines 1:50m + country label points (public domain).
* resources/navaids.csv - OurAirports navaids (public domain).

Coordinates entered in the airport database take precedence over the bundled file.
"""

from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

RES = Path(__file__).resolve().parent.parent / "resources"


@lru_cache(maxsize=1)
def _airports() -> dict[str, tuple[float, float, str]]:
    out: dict[str, tuple[float, float, str]] = {}
    path = RES / "airports_coords.csv"
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["icao"]] = (float(r["lat"]), float(r["lon"]), r["name"])
    return out


def airport_position(icao: str, repo=None) -> Optional[tuple[float, float, str, str]]:
    """(lat, lon, name, source) or None if unknown."""
    code = icao.upper()
    if repo is not None:
        a = repo.get_airport(code)
        if a is not None and a.latitude is not None and a.longitude is not None:
            return a.latitude, a.longitude, a.name, "airport database"
    rec = _airports().get(code)
    if rec:
        return rec[0], rec[1], rec[2], "OurAirports (bundled)"
    return None


# US territories have their own ISO codes in the reference list. Which OM-A table applies there ("USA only"?) is not
# decided by the app - the dispatcher confirms the country (register Q29).
US_TERRITORIES = {"PR": "Puerto Rico", "GU": "Guam", "VI": "US Virgin Islands", "AS": "American Samoa",
                  "MP": "Northern Mariana Islands", "UM": "US Minor Outlying Islands"}


@lru_cache(maxsize=1)
def _countries() -> dict[str, tuple[str, str, str]]:
    """icao -> (ISO country code, name, IATA) from the bundled OurAirports list."""
    out: dict[str, tuple[str, str, str]] = {}
    path = RES / "airports_coords.csv"
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["icao"]] = (r.get("country", "").strip().upper(), r["name"], r.get("iata", ""))
    return out


def airport_reference(icao: str) -> Optional[tuple[str, str, str]]:
    """(ISO country, name, IATA) of an airport from the bundled reference list, or None."""
    return _countries().get((icao or "").strip().upper())


_RWY_CACHE: dict = {}


def runway_list_path() -> Path:
    """This computer's imported OurAirports list (Settings > 'Import runway records') if any, else the bundled one."""
    from ..config import data_dir
    own = data_dir() / "runways.csv"
    return own if own.is_file() else RES / "runways.csv"


def _runways() -> dict[str, list[tuple]]:
    path = runway_list_path()
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if _RWY_CACHE.get("key") == key:
        return _RWY_CACHE["data"]
    out: dict[str, list[tuple]] = {}
    num = lambda v, t: t(float(v)) if v not in ("", None) else None  # noqa: E731
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["icao"], []).append((r["runway"], num(r["true_heading"], float),
                                                  num(r["length_m"], int), num(r["width_m"], int),
                                                  r["surface"], r["lighted"] == "1"))
    _RWY_CACHE.update(key=key, data=out)
    return out


def runway_list_summary() -> str:
    """What the reference runways come from (Settings)."""
    from ..config import data_dir
    from .runway_ref import installed_info
    path = runway_list_path()
    rw = _runways()
    if path.parent == RES:
        return (f"Built-in OurAirports list: {len(rw)} airports, {sum(len(v) for v in rw.values())} runway "
                "directions (2026-12-05).")
    info = installed_info(data_dir())
    return "Imported OurAirports list: " + (info.text if info else f"{len(rw)} airports") + "."


def airport_icaos() -> list[str]:
    return list(_airports())


def reference_runways(icao: str) -> list:
    """Runways of an airport from the bundled OurAirports list (resources/runways.csv, public domain, built by
    tools/make_runways.py). Operator decision 2026-12-05: used only where the airport database has no runways,
    marked NOT VERIFIED, never saved. True headings; lengths/widths in metres (converted from feet)."""
    from ..core.models import REFERENCE_RUNWAYS, Runway
    return [Runway(d, h, ln, w, surface=s, lighting="lighted (reference list)" if lit else "",
                   data_source=REFERENCE_RUNWAYS)
            for d, h, ln, w, s, lit in _runways().get((icao or "").strip().upper(), [])]


@lru_cache(maxsize=1)
def coastlines() -> list[list[list[float]]]:
    path = RES / "coastline_50m.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def all_airports() -> list[tuple[str, str, str, float, float]]:
    """Every bundled airport: (icao, iata, name, lat, lon) - the Map 'Airports' layer (operator 2026-12-26)."""
    path = RES / "airports_coords.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [(r["icao"], r["iata"], r["name"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)]


@lru_cache(maxsize=1)
def all_navaids() -> list[tuple[str, str, str, float, float]]:
    """Every bundled navaid: (ident, type, name, lat, lon); type VOR / VOR-DME / VORTAC / TACAN / DME / NDB / NDB-DME
    (OurAirports, public domain) - the Map 'VOR' / 'NDB' layers (operator 2026-12-26)."""
    path = RES / "navaids.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [(r["ident"], r["type"], r["name"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)]


@lru_cache(maxsize=1)
def countries() -> dict:
    """Country borders and names: {'borders': [[[lon, lat], ...]], 'labels': [[name, lat, lon, rank]]} -
    resources/countries_50m.json, Natural Earth (public domain), bundled - never downloaded (operator 2026-12-26)."""
    path = RES / "countries_50m.json"
    if not path.exists():
        return {"borders": [], "labels": []}
    return json.loads(path.read_text(encoding="utf-8"))
