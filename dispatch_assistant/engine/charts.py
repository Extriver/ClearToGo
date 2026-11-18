"""Published approach minima (Approach Minima Database) -> approaches used by the planning-minima logic.

The published (Jeppesen) minima are entered manually by the dispatcher. They are LANDING minima; the planning
minima (destination / alternate / EDTO tables) are derived from them by ``minima.py`` per the OM-A - published
minima are never used directly as planning minima.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from ..core.models import AirportInfo, Approach, ApproachChart, ChartMinima

PRECISION = ("CAT I", "CAT II", "CAT III")


def chart_height(chart: ApproachChart, m: ChartMinima, elevation_ft: Optional[int]) -> tuple[Optional[int], str]:
    """Height (ft above threshold / aerodrome) for comparison with a ceiling, and how it was obtained."""
    if chart.oma_category in PRECISION:
        if m.dh_ft is not None:
            return m.dh_ft, f"DH {m.dh_ft} ft"
        if m.da_ft is not None and chart.tdze_ft is not None:
            return m.da_ft - chart.tdze_ft, f"DA {m.da_ft} ft - TDZE {chart.tdze_ft} ft"
        return None, "DH not entered (and no DA + TDZE)"
    if m.mdh_ft is not None:
        return m.mdh_ft, f"MDH {m.mdh_ft} ft"
    if m.mda_ft is not None:
        ref = elevation_ft if chart.oma_category == "CIRCLING" else chart.tdze_ft
        name = "aerodrome elevation" if chart.oma_category == "CIRCLING" else "TDZE"
        if ref is not None:
            return m.mda_ft - ref, f"MDA {m.mda_ft} ft - {name} {ref} ft"
        return None, f"MDH not entered (and no MDA + {name})"
    return None, "MDH not entered"


def chart_approach(chart: ApproachChart, cat: str, elevation_ft: Optional[int]) -> tuple[Optional[Approach], str]:
    """Engine approach for aircraft category ``cat`` (None + reason if the entry cannot be used)."""
    m = chart.minima_for(cat)
    if m is None:
        return None, f"{chart.label}: no CAT {cat} minima entered."
    bad = [p for p in m.validate() if "not understood" in p or "fraction" in p or "whole number" in p]
    if bad:
        return None, f"{chart.label} CAT {cat}: entry invalid ({'; '.join(bad)}) - correct it in Approach Minima."
    h, how = chart_height(chart, m, elevation_ft)
    vis = m.visibility() or m.rvr()  # a published visibility is compared directly; otherwise the RVR
    if h is None or vis is None:
        missing = [how] if h is None else []
        if vis is None:
            missing.append("visibility / RVR not entered")
        return None, f"{chart.label} CAT {cat}: " + "; ".join(missing) + "."
    src = ", ".join(x for x in (f"Jeppesen {chart.chart_ref}" if chart.chart_ref else "Jeppesen (no chart ref)",
                                chart.chart_date, f"CAT {cat}", how) if x)
    return Approach(chart.runway, chart.approach_type, f"{chart.label} (CAT {cat})", h, vis.metres, [],
                    chart.oma_category in PRECISION, chart.oma_category, chart.alternate_minima_authorized,
                    vis_kind=vis.kind, vis_text=vis.original, lighting_class=chart.lighting_class, source=src,
                    approach_lighting=chart.approach_lighting, faf_mm=chart.faf_mm, chart_id=chart.id), ""


def chart_snapshot(chart: ApproachChart, cat: str, elevation_ft: Optional[int]) -> Optional[dict]:
    """Published minima of one saved approach for aircraft category ``cat``, as stored with the flight (so the
    assessment record keeps the values used even if the chart entry is edited later). None if incomplete."""
    m = chart.minima_for(cat)
    if m is None:
        return None
    h, how = chart_height(chart, m, elevation_ft)
    vis = m.visibility() or m.rvr()
    if h is None or vis is None:
        return None
    src = ", ".join(x for x in (f"Jeppesen {chart.chart_ref}" if chart.chart_ref else "Jeppesen", chart.chart_date,
                                f"CAT {cat}", how,
                                f"verified {chart.last_verified}" if chart.last_verified else "NOT VERIFIED") if x)
    return {"approach": chart.oma_category, "runway": chart.runway, "min_ft": h, "vis_m": vis.metres,
            "vis_kind": vis.kind, "vis_text": vis.original, "lighting_class": chart.lighting_class,
            "approach_type": chart.approach_type, "label": f"{chart.label} (CAT {cat})", "source": src,
            "chart_id": chart.id, "approach_lighting": chart.approach_lighting, "faf_mm": chart.faf_mm,
            "alternate_minima_authorized": chart.alternate_minima_authorized}


def chart_labels(charts: list[ApproachChart], cat: str) -> dict:
    """Label of each saved approach in the assessment, unique per airport: approaches with the same name (e.g. two
    'ILS RWY 04L' entries) get their chart reference, or their entry number, added - '... [11-1] (CAT C)'."""
    names = [c.label for c in charts]
    out = {}
    for c in charts:
        tag = ""
        if names.count(c.label) > 1:
            tag = f" [{c.chart_ref}]" if c.chart_ref and sum(1 for x in charts if x.label == c.label
                                                             and x.chart_ref == c.chart_ref) == 1 else f" [#{c.id}]"
        out[c.id] = f"{c.label}{tag} (CAT {cat})"
    return out


def apply_charts(airport: Optional[AirportInfo], cat: str) -> tuple[Optional[AirportInfo], list[str]]:
    """If the airport has published approaches in the Approach Minima Database, they replace the legacy
    approach list for this assessment. Returns (airport, notes)."""
    if airport is None or not airport.charts:
        return airport, []
    if not cat:
        return airport, ["Aircraft approach category unknown - published minima (A/B/C/D) cannot be selected."]
    aps, notes = [], []
    labels = chart_labels(airport.charts, cat)
    for c in airport.charts:
        ap, why = chart_approach(c, cat, airport.elevation_ft)
        if ap:
            ap.name = labels.get(c.id, ap.name)  # unique label (same-name approaches told apart)
            aps.append(ap)
            if c.verification_due:
                notes.append(f"{c.label}: published minima not verified (last verified: "
                             f"{c.last_verified or 'never'}).")
        else:
            notes.append(why)
    notes.insert(0, f"Approach minima from the Approach Minima Database (manual Jeppesen entries), aircraft "
                    f"category {cat}: {len(aps)} of {len(airport.charts)} approach(es) usable.")
    return replace(airport, approaches=aps), notes
