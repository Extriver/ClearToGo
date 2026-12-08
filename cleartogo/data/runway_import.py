"""Jeppesen Trip Kit airport charts -> runways of the Airports database (operator 2026-12-08).

Turns what ``jeppesen_runways`` read into import rows for the dispatcher to review and saves the ticked ones as the
airport's entered runways (they then replace the bundled OurAirports reference list for that airport). Rules, as for
the minima import:

* an airport that already has entered runways is shown for comparison and never overwritten;
* a value that was not read stays empty (never filled from another value) and is listed for manual entry;
* every saved runway carries its source (chart, date, trip kit file and page) marked NOT VERIFIED, and the airport
  notes record what was imported and what was not read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Iterable, Optional

from ..core.models import Runway
from .jeppesen_runways import AirportRunways, RunwayProposal, read_pdf

READY, PARTIAL, MANUAL, EXISTS = "Ready", "Partly read", "Enter manually", "Already in database"


@dataclass
class RunwayImportRow:
    airport: AirportRunways
    status: str
    existing: list[str] = field(default_factory=list)  # runways already entered for the airport
    tick: bool = False

    @property
    def icao(self) -> str:
        return self.airport.icao

    @property
    def problems(self) -> list[str]:
        out = list(self.airport.issues)
        for r in self.airport.runways:
            out += [f"RWY {r.designator}: {i}" for i in r.issues]
        return out


def read_folder(folder: str, airports: Optional[Iterable[str]] = None,
                progress: Optional[Callable[[str, int, int], None]] = None,
                cancelled: Optional[Callable[[], bool]] = None) -> tuple[list[AirportRunways], list[str]]:
    """Read the runway data of every trip kit PDF in ``folder``. Returns (airports, problems). The PDFs' tables of
    contents point to the airport charts, so this takes seconds; nothing is written anywhere."""
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
    out, problems = [], []
    seen: set[str] = set()
    for i, name in enumerate(files):
        if cancelled and cancelled():
            break
        if progress:
            progress(name, i, len(files))
        try:
            for a in read_pdf(os.path.join(folder, name), airports):
                if a.icao not in seen:  # an airport in two kits: the first one
                    seen.add(a.icao)
                    out.append(a)
        except Exception as e:  # a damaged file is reported, the others are still read
            problems.append(f"{name}: not readable ({e})")
    if progress:
        progress("", len(files), len(files))
    return out, problems


def _complete(r: RunwayProposal) -> bool:
    return not r.issues and r.true_heading is not None and r.width_m is not None


def plan_import(reads: list[AirportRunways], existing: dict[str, list[Runway]]) -> list[RunwayImportRow]:
    """``existing``: icao -> runways already entered in the database (not the reference list)."""
    rows = []
    for a in sorted(reads, key=lambda a: a.icao):
        have = existing.get(a.icao) or []
        if not a.runways:
            status = MANUAL
        elif have:
            status = EXISTS
        elif a.issues or not all(_complete(r) for r in a.runways):
            status = PARTIAL
        else:
            status = READY
        rows.append(RunwayImportRow(a, status, [r.designator for r in have], status in (READY, PARTIAL)))
    return rows


def source_text(a: AirportRunways) -> str:
    pages = ", ".join(str(p) for p in a.pages)
    return (f"Jeppesen trip kit {a.chart_ref or '10-9'} {a.chart_date} ({a.source_file} p.{pages}) - NOT VERIFIED"
            )[:200]


def to_runways(a: AirportRunways) -> list[Runway]:
    src = source_text(a)
    return [Runway(r.designator, r.true_heading, r.length_m, r.width_m, r.tora_m, None, None, r.lda_m, "",
                   r.lighting[:200], src) for r in a.runways]


def notes_text(a: AirportRunways, today: Optional[date] = None) -> str:
    lines = [f"Runways imported {today or date.today():%d %b %Y} from the Jeppesen trip kit airport chart "
             f"({source_text(a)}). Check them against the chart. TODA / ASDA / surface are not on the chart."]
    for r in a.runways:
        if r.notes:
            lines.append(f"RWY {r.designator}: " + "; ".join(r.notes))
    probs = list(a.issues) + [f"RWY {r.designator}: {i}" for r in a.runways for i in r.issues]
    if probs:
        lines.append("Not read (enter manually): " + "; ".join(probs))
    return "\n".join(lines)


def apply_import(repo, rows: list[RunwayImportRow], today: Optional[date] = None) -> tuple[int, list[str]]:
    """Save the ticked rows. Returns (number of airports saved, problems). Entered runways are never replaced."""
    from .tripkit_import import ensure_airport
    saved, problems = 0, []
    for row in rows:
        if not row.tick or not row.airport.runways:
            continue
        try:
            ensure_airport(repo, row.icao)
            ap = repo.get_airport(row.icao, reference_runways=False)
            if ap is None:
                problems.append(f"{row.icao}: airport record not found")
                continue
            if ap.runways:
                problems.append(f"{row.icao}: runways already entered - not changed (delete them first to import)")
                continue
            ap.runways = to_runways(row.airport)
            ap.notes = ((ap.notes or "").rstrip() + "\n\n" + notes_text(row.airport, today)).strip()
            repo.save_airport(ap)
            saved += 1
        except ValueError as e:
            problems.append(f"{row.icao}: {e}")
    return saved, problems


__all__ = ["RunwayImportRow", "read_folder", "plan_import", "to_runways", "apply_import", "notes_text",
           "source_text", "READY", "PARTIAL", "MANUAL", "EXISTS"]
