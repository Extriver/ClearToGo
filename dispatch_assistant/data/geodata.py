"""Bundled static geodata (offline): airport coordinates and coastlines.

* resources/airports_coords.csv - from OurAirports (public domain), airports with a 4-letter ICAO code.
* resources/coastline_50m.json - Natural Earth 1:50m coastline (public domain), simplified to 0.01 deg.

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


@lru_cache(maxsize=1)
def coastlines() -> list[list[list[float]]]:
    path = RES / "coastline_50m.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))
