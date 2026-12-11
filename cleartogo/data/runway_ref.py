"""Runway reference list from OurAirports (public domain, https://ourairports.com/data/), operator 2026-12-05.

Used only where the airport database has no runways: marked NOT VERIFIED, never stored (``geodata.reference_runways``).
The bundled copy is ``resources/runways.csv``; Settings > 'Import runway records' replaces it for this computer
with a newer OurAirports list (downloaded, rule OPR-RWY-001, or a file) saved as ``<data>/runways.csv``.

Conversion: open runways of the airports in the bundled airport list (4-letter ICAO), one line per runway
direction. True heading as listed, else the bearing between the two listed thresholds, else empty (the engine then
uses the runway number, flagged). Lengths / widths converted from feet and rounded to the metre.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

HEADER = ["icao", "runway", "true_heading", "length_m", "width_m", "surface", "lighted"]
SOURCE_COLUMNS = {"airport_ident", "length_ft", "width_ft", "surface", "lighted", "closed", "le_ident",
                  "le_heading_degT", "he_ident", "he_heading_degT", "le_latitude_deg", "le_longitude_deg",
                  "he_latitude_deg", "he_longitude_deg"}
MIN_AIRPORTS = 1000  # a smaller result is not a complete OurAirports runway list - refused
DESIG = re.compile(r"^(0[1-9]|[12]\d|3[0-6])[LCR]?$")
FILE = "runways.csv"
INFO = "runways-info.json"


class RunwayListError(ValueError):
    """The data is not a usable OurAirports runway list (nothing was changed)."""


@dataclass
class RunwayListInfo:
    airports: int
    directions: int
    source: str
    imported_at: str = ""

    @property
    def text(self) -> str:
        when = f", imported {self.imported_at[:16].replace('T', ' ')}Z" if self.imported_at else ""
        return f"{self.airports} airports, {self.directions} runway directions ({self.source}{when})"


def _f(v) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None  # 'inf' / 'nan' in a hostile list (security test 2026-12-11)


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def convert(text: str, icaos: Iterable[str]) -> list[list]:
    """OurAirports runways.csv text -> rows of HEADER. Raises RunwayListError for anything else."""
    reader = csv.DictReader(io.StringIO(text))
    missing = SOURCE_COLUMNS - set(reader.fieldnames or [])
    if missing:
        raise RunwayListError("This is not the OurAirports runway list (columns missing: "
                              + ", ".join(sorted(missing)[:4]) + ").")
    keep = set(icaos)
    out: list[list] = []
    try:
        for r in reader:
            if r["airport_ident"] not in keep or r["closed"] == "1":
                continue
            length, width = _f(r["length_ft"]), _f(r["width_ft"])
            for a, b in (("le", "he"), ("he", "le")):
                ident = (r[f"{a}_ident"] or "").strip().upper()
                if not DESIG.match(ident):
                    continue
                hdg = _f(r[f"{a}_heading_degT"])
                if hdg is None:
                    c = [_f(r[f"{a}_latitude_deg"]), _f(r[f"{a}_longitude_deg"]),
                         _f(r[f"{b}_latitude_deg"]), _f(r[f"{b}_longitude_deg"])]
                    if None not in c:
                        hdg = _bearing(*c)
                out.append([r["airport_ident"], ident, "" if hdg is None else f"{hdg % 360:.1f}",
                            "" if length is None else round(length * 0.3048),
                            "" if width is None else round(width * 0.3048),
                            (r["surface"] or "").strip()[:20], "1" if r["lighted"] == "1" else "0"])
    except csv.Error as exc:
        raise RunwayListError(f"The runway list cannot be read: {exc}") from None
    out.sort()
    airports = len({o[0] for o in out})
    if airports < MIN_AIRPORTS:
        raise RunwayListError(f"Only {airports} airports with runways found - not a complete OurAirports runway "
                              "list. Nothing was changed.")
    return out


def write(rows: list[list], path: Path) -> None:
    tmp = Path(path).with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    tmp.replace(path)


def install(data: bytes, data_dir: Path, icaos: Iterable[str], source: str,
            now: Optional[datetime] = None) -> RunwayListInfo:
    """Convert and save as this computer's runway list (replaces the bundled one). Nothing changes on error."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RunwayListError("The file is not a text (CSV) file.") from None
    rows = convert(text, icaos)
    info = RunwayListInfo(len({r[0] for r in rows}), len(rows), source,
                          (now or datetime.now(timezone.utc)).replace(tzinfo=None).isoformat(timespec="seconds"))
    write(rows, Path(data_dir) / FILE)
    (Path(data_dir) / INFO).write_text(json.dumps(info.__dict__), encoding="utf-8")
    return info


def installed_info(data_dir: Path) -> Optional[RunwayListInfo]:
    try:
        d = json.loads((Path(data_dir) / INFO).read_text(encoding="utf-8"))
        return RunwayListInfo(int(d["airports"]), int(d["directions"]), str(d["source"]), str(d.get("imported_at", "")))
    except (OSError, ValueError, KeyError, TypeError):
        return None
