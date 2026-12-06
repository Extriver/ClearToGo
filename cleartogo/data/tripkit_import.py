"""Jeppesen Trip Kit -> Approach Minima Database (operator 2026-12-03).

Turns what ``jeppesen_tripkit`` read from the charts into import rows for the dispatcher to review, and saves the
ticked ones as NOT VERIFIED chart entries. Rules:

* only categories read without any problem are saved; a category with a problem is left out (manual entry), a
  chart-level problem blocks the whole approach;
* existing entries are never overwritten: a runway that already has entries in the database is shown for comparison
  and not ticked;
* every saved entry carries its source (trip kit file, page, chart number and date, minima basis) and stays
  'not verified' until the dispatcher verifies it against the chart;
* LPV and LNAV/VNAV are NPA in ISRAIR (operator 2026-12-04, register Q20): imported on the NPA row as MDA(H).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Iterable, Optional

from ..core.models import AirportInfo, ApproachChart, ChartMinima
from .jeppesen_tripkit import CATS, ApproachProposal, CatMinima, ChartRead, oma_category_of, read_pdf

PARSER_VERSION = "2026-12-04.3"  # bump when the reader changes: cached results are read again
CACHE_NAME = "minima-cache.json"

READY, PARTIAL, MANUAL, EXISTS = "Ready", "Partly read", "Enter manually", "Already in database"


@dataclass
class ImportRow:
    proposal: ApproachProposal
    status: str
    cats: list[str] = field(default_factory=list)  # categories that will be saved
    reasons: list[str] = field(default_factory=list)  # why something is left out / needs attention
    existing: list[str] = field(default_factory=list)  # entries already in the database for this runway
    tick: bool = False

    @property
    def icao(self) -> str:
        return self.proposal.icao


# ------------------------------------------------------------------------------------------------- reading


def _from_dict(d: dict) -> ChartRead:
    aps = []
    for a in d.pop("approaches", []):
        mins = [CatMinima(**m) for m in a.pop("minima", [])]
        aps.append(ApproachProposal(**a, minima=mins))
    return ChartRead(**d, approaches=aps)


def read_folder(folder: str, airports: Optional[Iterable[str]] = None,
                progress: Optional[Callable[[str, int, int], None]] = None,
                cancelled: Optional[Callable[[], bool]] = None) -> tuple[list[ChartRead], list[str]]:
    """Read every trip kit PDF in ``folder`` (results cached per file next to the PDFs, in the same local folder).
    Returns (charts, problems)."""
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
    cache_path = os.path.join(folder, CACHE_NAME)
    try:
        with open(cache_path, encoding="utf-8") as fh:
            cache = json.load(fh)
        if cache.get("version") != PARSER_VERSION:
            cache = {}
    except (OSError, ValueError):
        cache = {}
    entries = cache.get("files", {})
    out, problems = [], []
    changed = False
    for i, name in enumerate(files):
        if cancelled and cancelled():
            break
        path = os.path.join(folder, name)
        st = os.stat(path)
        key = f"{st.st_size}:{int(st.st_mtime)}"
        hit = entries.get(name)
        if hit and hit.get("key") == key:
            reads = [_from_dict(dict(d)) for d in hit["charts"]]
        else:
            def prog(p, n, _name=name, _i=i):
                if progress:
                    progress(_name, _i * 1000 + int(1000 * p / max(n, 1)), len(files) * 1000)
            try:
                reads = read_pdf(path, None, prog)
            except Exception as e:  # a damaged file is reported, the others are still read
                problems.append(f"{name}: not readable ({e})")
                continue
            for r in reads:
                r.source_file = name
                for a in r.approaches:
                    a.source_file = name
            entries[name] = {"key": key, "charts": [asdict(r) for r in reads]}
            changed = True
        if progress:
            progress(name, (i + 1) * 1000, len(files) * 1000)
        out += reads
    if changed:
        try:
            with open(cache_path, "w", encoding="utf-8") as fh:
                json.dump({"version": PARSER_VERSION, "files": entries}, fh)
        except OSError as e:
            problems.append(f"cache not written ({e})")
    wanted = {a.upper() for a in airports} if airports else None
    if wanted is not None:
        out = [r for r in out if r.icao in wanted]
    return out, problems


# ------------------------------------------------------------------------------------------------ planning


def _cat_of(issue: str) -> Optional[str]:
    m = re.match(r"CAT ([ABCD]):", issue)
    return m.group(1) if m else None


def _circling_key(a: ApproachProposal) -> tuple:
    return tuple((m.cat, m.mda_ft, m.mdh_ft, m.vis_value, m.vis_unit, m.rvr_value, m.rvr_unit, m.na)
                 for m in a.minima)


def plan_import(reads: list[ChartRead], existing: dict[str, list[ApproachChart]]) -> tuple[list[ImportRow], list]:
    """Import rows for the approaches read, and the chart pages that need manual entry [(ChartRead, issue)].
    ``existing``: icao -> charts already in the database."""
    rows: list[ImportRow] = []
    manual_pages = []
    circ_seen: dict[tuple, ImportRow] = {}
    for r in reads:
        for issue in r.issues:
            manual_pages.append((r, issue))
        for a in r.approaches:
            if a.approach_type == "CIRCLING":
                k = (a.icao, _circling_key(a))
                if k in circ_seen:  # identical circling minima on several charts: one entry
                    prev = circ_seen[k].proposal
                    prev.remarks.append(f"Same circling minima on {a.chart_ref} ({a.title})")
                    continue
            row = _row(a, existing.get(a.icao, []))
            if a.approach_type == "CIRCLING":
                circ_seen[(a.icao, _circling_key(a))] = row
            rows.append(row)
    return rows, manual_pages


def _row(a: ApproachProposal, existing: list[ApproachChart]) -> ImportRow:
    chart_level = [i for i in a.issues if _cat_of(i) is None]
    bad = {_cat_of(i) for i in a.issues} - {None}
    cats = [m.cat for m in a.minima if not m.na and m.cat not in bad and m.has_height and m.has_vis]
    reasons = list(chart_level)
    for c in sorted(bad):
        reasons += [i for i in a.issues if _cat_of(i) == c][:1]
    same_rwy = [c.label for c in existing
                if (a.approach_type == "CIRCLING" and c.oma_category == "CIRCLING")
                or (a.runway and c.runway.upper() == a.runway and c.oma_category != "CIRCLING")]
    if chart_level or not cats:
        status = MANUAL
    elif same_rwy:
        status = EXISTS
    elif len(cats) < len([m for m in a.minima if not m.na]):
        status = PARTIAL
    else:
        status = READY
    tick = status in (READY, PARTIAL)
    return ImportRow(a, status, cats, reasons, same_rwy, tick)


# ------------------------------------------------------------------------------------------------- saving


def _remark_lines(a: ApproachProposal, source: str) -> str:
    lines = [f"Imported from Jeppesen Trip Kit ({source}, page {a.page}): {a.chart_ref} {a.chart_date}, "
             f"'{a.title}', minima basis {a.basis or 'not printed'}. NOT VERIFIED - check against the chart."]
    lines += a.remarks
    return "\n".join(lines)


def to_chart(row: ImportRow) -> ApproachChart:
    a = row.proposal
    oma = oma_category_of(a.approach_type, a.title)
    mins = []
    for m in a.minima:
        if m.cat not in row.cats:
            continue
        mins.append(ChartMinima(m.cat, m.da_ft, m.dh_ft, m.mda_ft, m.mdh_ft, m.vis_value, m.vis_unit, m.rvr_value,
                                m.rvr_unit, "; ".join(m.remarks)))
    left_out = [m.cat for m in a.minima if m.cat not in row.cats]
    remarks = _remark_lines(a, os.path.basename(a.source_file))
    if left_out:
        na = [m.cat for m in a.minima if m.na]
        unread = [c for c in left_out if c not in na]
        if na:
            remarks += f"\nCAT {', '.join(na)}: not applicable / not authorised on the chart."
        if unread:
            remarks += f"\nCAT {', '.join(unread)}: not read - enter manually if needed."
    name = a.name if a.approach_type != "CIRCLING" else (f"CIRCLING ({a.chart_ref})")
    return ApproachChart(icao=a.icao, runway=a.runway if a.approach_type != "CIRCLING" else "",
                         approach_type=a.approach_type, oma_category=oma, name=name[:60],
                         remarks=remarks, chart_ref=a.chart_ref, chart_date=a.chart_date[:40], last_verified=None,
                         needs_verification=True, minima=mins)


def ensure_airport(repo, icao: str) -> None:
    """Create the airport record if the database does not have it (name / country from the bundled reference
    list; nothing else is filled in - elevation, runways, RFF etc. stay unknown)."""
    if repo.has_airport_record(icao):  # not get_airport: it returns a stub for approval-list airports
        return
    from .geodata import US_TERRITORIES, airport_reference
    ref = airport_reference(icao)
    iso, name = (ref[0], ref[1]) if ref else ("", icao)
    region = {"US": "UNITED STATES", "CA": "CANADA"}.get(iso, "")
    from ..core.units import region_defaults
    vu, ru = region_defaults(region)
    repo.save_airport_header(AirportInfo(icao=icao, name=name or icao,
                                         country=iso if iso and iso not in US_TERRITORIES else "",
                                         ops_region=region, vis_unit_default=vu, rvr_unit_default=ru))


def apply_import(repo, rows: list[ImportRow]) -> tuple[int, list[str]]:
    """Save the ticked rows. Returns (number saved, problems)."""
    saved, problems = 0, []
    for row in rows:
        if not row.tick:
            continue
        try:
            ensure_airport(repo, row.icao)
            repo.save_chart(to_chart(row))
            saved += 1
        except ValueError as e:
            problems.append(f"{row.icao} {row.proposal.name}: {e}")
    return saved, problems


__all__ = ["ImportRow", "read_folder", "plan_import", "to_chart", "apply_import", "ensure_airport", "READY",
           "PARTIAL", "MANUAL", "EXISTS", "PARSER_VERSION", "CATS"]
