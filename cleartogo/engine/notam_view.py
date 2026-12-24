"""NOTAMs relevant for dispatch at one airport (operator request 2026-11-17), for display under the TAF.

Shown: NOTAMs in force (or possibly in force) during the airport's window about the aerodrome (closure, hours),
runways (closure, restriction, declared distances / length), approaches and navaids (ILS / LOC / GP, VOR / DME /
NDB, GNSS, procedures, minima), landing-minima equipment (ALS, HIRL, REIL, RCL, TDZL, OM / MM, RVR), RFF and fuel.
Not shown: taxiways / aprons, airspace, communication, obstacles and other general items. NOTAMs that could not be
interpreted are never hidden (SYS-002): they are summarised by ID for manual review.
"""

from __future__ import annotations

from typing import Optional

from ..core.models import AirportAssessment
from ..parsers.notam import NotamCategory, parse_notam
from .notam_analysis import equipment_outages

# order = importance on the list
RELEVANT = [
    (NotamCategory.AERODROME_CLOSURE, "AIRPORT CLOSED"),
    (NotamCategory.AERODROME_HOURS, "AIRPORT HOURS"),
    (NotamCategory.RUNWAY_CLOSURE, "RUNWAY CLOSED"),
    (NotamCategory.DECLARED_DISTANCES, "RUNWAY LENGTH / DECLARED DIST"),
    (NotamCategory.RUNWAY_OTHER, "RUNWAY RESTRICTION"),
    (NotamCategory.ILS_OUTAGE, "ILS / LOC / GP"),
    (NotamCategory.APPROACH_AID, "MARKER / RVR"),
    (NotamCategory.LIGHTING, "LIGHTS (minima)"),
    (NotamCategory.NAVAID_OUTAGE, "NAVAID"),
    (NotamCategory.GNSS, "GNSS / RNP"),
    (NotamCategory.APPROACH_PROCEDURE, "APPROACH PROCEDURE"),
    (NotamCategory.MINIMA_CHANGE, "MINIMA"),
    (NotamCategory.RFF, "RFF"),
    (NotamCategory.FUEL, "FUEL"),
]
# marked CAUTION in the NOTAMs tab (operator 2026-12-24): runway closure, TORA / TODA / ASDA / LDA change, airport
# closure, curfew / operating hours, ILS inoperative. Display only - the checks and their results are unchanged.
CAUTION = {NotamCategory.RUNWAY_CLOSURE, NotamCategory.DECLARED_DISTANCES, NotamCategory.AERODROME_CLOSURE,
           NotamCategory.AERODROME_HOURS, NotamCategory.ILS_OUTAGE}
DEPARTURE_PROC = "SID / STAR / ODP"  # FAA procedure NOTAMs (not a NotamCategory)
RELEVANT.append((DEPARTURE_PROC, "SID / STAR / ODP"))
_RANK = {c: i for i, (c, _) in enumerate(RELEVANT)}
_LABEL = dict(RELEVANT)


def is_flagged(row: dict) -> bool:
    """NOTAM in force that needs a manual review (no automatic check decided its effect) - SYS-002."""
    return (row.get("status") == "CONDITIONAL" and row.get("activity") != "NOT ACTIVE"
            and not row.get("handled_by") and not row.get("not_relevant"))


def _label(n) -> tuple[object, str]:
    cat = n.category
    head = (n.text or "").lstrip().upper()
    if head.startswith("IAP "):  # FAA procedure NOTAMs: the first word says what they are about
        cat = NotamCategory.APPROACH_PROCEDURE
    elif head.startswith(("SID ", "STAR ", "ODP ")):
        cat = DEPARTURE_PROC
    if cat in _LABEL:
        return cat, _LABEL[cat]
    return cat, "NOT INTERPRETED" if cat == NotamCategory.UNKNOWN else str(getattr(cat, "value", cat)).upper()


def _preview(text: str, limit: int) -> str:
    """Short preview cut at a word boundary (operator 2026-11-18: full NOTAM behind 'Read more')."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut if len(cut) > limit // 2 else text[:limit]).rstrip(" ,;:-") + " ..."


def relevant_notams(a: AirportAssessment, limit_text: int = 120) -> Optional[dict]:
    """{"review": [...], "items": [...], "hidden": n} or None (no NOTAMs).

    review = NOTAMs in force that need a manual review (full text + why); items = other NOTAMs relevant for dispatch
    (closures, runways, approaches, equipment, RFF, fuel). Each NOTAM appears once."""
    if not a.notam_items:
        return None
    items, review, hidden, every = [], [], 0, []
    for row in a.notam_items:
        n = parse_notam(row.get("raw", ""))
        cat, label = _label(n)
        text_all = " ".join((n.text or n.raw).split())
        inactive = row.get("activity") == "NOT ACTIVE"
        every.append({"id": row.get("id", "?"), "label": label, "rank": _RANK.get(cat, 99),
                      "validity": row.get("validity", ""), "possible": row.get("activity") == "POSSIBLY ACTIVE",
                      "inactive": inactive, "caution": cat in CAUTION and not inactive and row.get("type") != "CANCEL",
                      "closure": cat in (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE),
                      "why": ("; ".join(row.get("review_reasons") or []) or "no automatic check for this type")
                      if is_flagged(row) else "",
                      "penalties": [], "text": _preview(text_all, limit_text), "cut": len(text_all) > limit_text})
        if inactive:
            continue  # not in force during the window, cancelled or replaced
        if row.get("not_relevant"):  # operator decision OPR-NOTAM-002
            hidden += 1
            continue
        text = " ".join((n.text or n.raw).split())
        used = set((a.flags.get("planning_min") or {}).get("approaches") or [])
        pens = (a.flags.get("notam_penalties") or {}).get(row.get("id", "?"), [])
        entry = {"id": row.get("id", "?"), "label": label, "rank": -1 if pens else _RANK.get(cat, 99),
                 "penalties": [dict(p, used=p["approach"] in used) for p in pens],
                 "validity": row.get("validity", ""), "possible": row.get("activity") == "POSSIBLY ACTIVE",
                 "review": bool(row.get("manual_review")),
                 # runway / aerodrome closure: shown in red (operator 2026-12-13)
                 "closure": cat in (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE),
                 "caution": cat in CAUTION and row.get("type") != "CANCEL",
                 "text": _preview(text, limit_text),
                 "cut": len(text) > limit_text}
        if is_flagged(row):
            reasons = list(row.get("review_reasons") or [])
            entry["why"] = "; ".join(reasons) if reasons else "no automatic check for this type - review its impact"
            review.append(entry)
            continue
        if cat == NotamCategory.LIGHTING and not equipment_outages(n):
            hidden += 1  # lead-on / guard / apron lights etc. - not a minima item
            continue
        if cat not in _RANK:
            hidden += 1
            continue
        items.append(entry)
    items.sort(key=lambda x: (x["rank"], x["id"]))
    review.sort(key=lambda x: (x["rank"], x["id"]))
    every.sort(key=lambda x: (x["inactive"], not x["caution"], x["rank"], x["id"]))
    caution = sorted([e for e in review + items if e.get("caution")], key=lambda x: (x["rank"], x["id"]))
    penalty = [e for e in items if e.get("penalties") and not e.get("caution")]
    return {"review": review, "items": items, "hidden": hidden,
            "review_ids": [r["id"] for r in review], "caution": caution, "penalty": penalty, "all": every}
