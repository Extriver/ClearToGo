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
# NOTAMs tab filter (operator 2026-12-25 'a filter scroll-down where I tick which NOTAMs to show'): display only -
# the checks, the review items and the CAUTION NOTAMs are never affected (CAUTION NOTAMs are always shown)
GROUPS = [
    ("runway", "Runway restrictions / length", {NotamCategory.RUNWAY_OTHER, NotamCategory.DECLARED_DISTANCES}),
    ("ils", "ILS / LOC / GP", {NotamCategory.ILS_OUTAGE}),
    ("markers", "Markers / RVR", {NotamCategory.APPROACH_AID}),
    ("lights", "Lights / PAPI", {NotamCategory.LIGHTING}),
    ("navaid", "Navaids (VOR / DME / NDB)", {NotamCategory.NAVAID_OUTAGE}),
    ("gnss", "GNSS / RNP", {NotamCategory.GNSS}),
    ("procedure", "Approach procedures / minima", {NotamCategory.APPROACH_PROCEDURE, NotamCategory.MINIMA_CHANGE}),
    ("sid", "SID / STAR / ODP", {DEPARTURE_PROC}),
    ("taxiway", "Taxiways / aprons", {NotamCategory.TAXIWAY}),
    ("obstacle", "Obstacles / cranes", {NotamCategory.OBSTACLE}),
    ("airspace", "Airspace", {NotamCategory.AIRSPACE}),
    ("rff", "RFF / fuel / de-icing", {NotamCategory.RFF, NotamCategory.FUEL, NotamCategory.DEICING}),
    ("comms", "Communication / ATS", {NotamCategory.COMMUNICATION}),
    ("closure", "Airport / runway closures, hours", {NotamCategory.AERODROME_CLOSURE, NotamCategory.AERODROME_HOURS,
                                                     NotamCategory.RUNWAY_CLOSURE}),
    ("unknown", "Not interpreted", {NotamCategory.UNKNOWN}),
    ("other", "Other", set()),
]
GROUP_TITLE = {k: t for k, t, _c in GROUPS}
# kinds not listed until the dispatcher ticks them. Operator 2026-12-25: 'show all the NOTAMs, mark the relevant
# ones, keep the option to filter' - nothing hidden by default
DEFAULT_HIDDEN: frozenset = frozenset()   # operator 2026-12-25 (later): show all NOTAMs by default, relevant marked


def notam_group(cat) -> str:
    """Filter group of a NOTAM category (see GROUPS); 'other' for anything not listed."""
    return next((k for k, _t, cats in GROUPS if cat in cats), "other")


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


def _title_of(n) -> str:
    """The decoder's one line ('RWY 09/27 closed'); where it cannot say more than the text, the start of the
    NOTAM's own words (never guessed - parsers/notam_decode)."""
    try:
        from ..parsers.notam_decode import decode
        d = decode(n)
        title, plain = d.title.strip(), " ".join(d.plain_text.split())
        if plain and not plain.lower().startswith(title.lower().rstrip(".")):
            return _preview(f"{title} \u00b7 {plain}", 72)
        return title or _preview(plain, 110)
    except Exception:  # noqa: BLE001 - display only: fall back to the NOTAM's own words
        return _preview(" ".join((n.text or n.raw or "").split()), 80)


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
        used_ = set((a.flags.get("planning_min") or {}).get("approaches") or [])
        pens_ = (a.flags.get("notam_penalties") or {}).get(row.get("id", "?"), [])
        handled_ = row.get("handled_by") or ""
        # INFO (operator 2026-12-25): in force but no effect on this flight - the reason is shown, greyed
        info = row.get("not_relevant") or (handled_ if handled_.startswith("Approach procedure (not") else "")
        if not info and not inactive and not is_flagged(row) and not pens_ and (
                cat == NotamCategory.LIGHTING and not equipment_outages(n) or cat not in _RANK):
            info = "no effect on the dispatch checks"
        every.append({"review": is_flagged(row) and not inactive, "info": "" if inactive else info,
                      "penalties": [dict(p, used=p["approach"] in used_) for p in pens_],"id": row.get("id", "?"), "label": label, "rank": _RANK.get(cat, 99), "group": notam_group(cat),
                      "validity": row.get("validity", ""), "possible": row.get("activity") == "POSSIBLY ACTIVE",
                      "inactive": inactive, "caution": cat in CAUTION and not inactive and row.get("type") != "CANCEL",
                      "closure": cat in (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE),
                      "why": ("; ".join(row.get("review_reasons") or []) or "no automatic check for this type")
                      if is_flagged(row) else "",
                      "text": _preview(text_all, limit_text), "cut": len(text_all) > limit_text,
                      # compact list (operator 2026-12-26, option A): the decoder's one-line title, the whole text
                      "title": _title_of(n), "full": text_all, "raw": row.get("raw", "")})
        if inactive:
            continue  # not in force during the window, cancelled or replaced
        if row.get("not_relevant"):  # operator decision OPR-NOTAM-002
            hidden += 1
            continue
        text = " ".join((n.text or n.raw).split())
        used = set((a.flags.get("planning_min") or {}).get("approaches") or [])
        pens = (a.flags.get("notam_penalties") or {}).get(row.get("id", "?"), [])
        entry = {"id": row.get("id", "?"), "label": label, "rank": -1 if pens else _RANK.get(cat, 99),
                 "group": notam_group(cat),
                 "penalties": [dict(p, used=p["approach"] in used) for p in pens],
                 "validity": row.get("validity", ""), "possible": row.get("activity") == "POSSIBLY ACTIVE",
                 "review": bool(row.get("manual_review")),
                 # runway / aerodrome closure: shown in red (operator 2026-12-13)
                 "closure": cat in (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE),
                 "caution": cat in CAUTION and row.get("type") != "CANCEL",
                 "text": _preview(text, limit_text),
                 "cut": len(text) > limit_text, "title": _title_of(n), "full": text, "raw": row.get("raw", "")}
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
    # relevant first: CAUTION, penalty, to review, the other relevant ones; then INFO; not in force last
    every.sort(key=lambda x: (x["inactive"], not x["caution"], not x["penalties"], not x["review"], bool(x["info"]),
                              x["rank"], x["id"]))
    caution = sorted([e for e in review + items if e.get("caution")], key=lambda x: (x["rank"], x["id"]))
    penalty = [e for e in items if e.get("penalties") and not e.get("caution")]
    return {"review": review, "items": items, "hidden": hidden,
            "review_ids": [r["id"] for r in review], "caution": caution, "penalty": penalty, "all": every}
