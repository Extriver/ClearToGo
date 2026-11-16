"""Derive operational effects of NOTAMs for one airport and time window."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from ..core.enums import Status
from ..parsers.notam import Activity, Notam, NotamCategory

# categories whose effect is evaluated by a dedicated check
HANDLED_BY = {
    NotamCategory.AERODROME_CLOSURE: "Airport availability / hours",
    NotamCategory.AERODROME_HOURS: "Airport availability / hours",
    NotamCategory.RUNWAY_CLOSURE: "Runway availability",
    NotamCategory.ILS_OUTAGE: "Approach availability",
    NotamCategory.NAVAID_OUTAGE: "Approach availability",
    NotamCategory.RFF: "Rescue & firefighting",
}


@dataclass
class NotamItem:
    notam: Notam
    activity: Activity
    activity_reason: str
    status: Status
    note: str
    handled_by: str = ""
    superseded: bool = False

    def as_row(self) -> dict:
        n = self.notam
        return {
            "id": n.notam_id or "(no id)",
            "type": {"N": "NEW", "R": "REPLACE", "C": "CANCEL"}.get(n.notam_type, n.notam_type),
            "q_code": n.q_code,
            "category": n.category.value,
            "confidence": n.confidence,
            "validity": n.validity_text(),
            "activity": self.activity.value,
            "activity_reason": self.activity_reason,
            "interpretation": n.interpretation,
            "status": self.status.value,
            "note": self.note,
            "handled_by": self.handled_by,
            "manual_review": n.requires_manual_review,
            "review_reasons": list(n.review_reasons),
            "raw": n.raw,
        }


@dataclass
class NotamEffects:
    items: list[NotamItem] = field(default_factory=list)
    aerodrome_closed: list[Notam] = field(default_factory=list)
    aerodrome_possibly_closed: list[Notam] = field(default_factory=list)
    hours_notams: list[Notam] = field(default_factory=list)
    closed_runways: dict[str, list[Notam]] = field(default_factory=dict)
    possibly_closed_runways: dict[str, list[Notam]] = field(default_factory=dict)
    ils_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    ils_possibly_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    navaids_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    navaids_possibly_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    approach_procedure_notams: list[Notam] = field(default_factory=list)
    rff_category: Optional[int] = None
    rff_notams: list[Notam] = field(default_factory=list)


def _add(d: dict[str, list[Notam]], key: str, n: Notam) -> None:
    d.setdefault(key, []).append(n)


def analyze_notams(notams: list[Notam], icao: str, start: datetime, end: datetime,
                   informational_categories: Optional[list[str]] = None) -> NotamEffects:
    info_cats = set(informational_categories or [])
    eff = NotamEffects()
    superseding = {n.referenced_id: n for n in notams if (n.is_cancellation or n.is_replacement) and n.referenced_id}

    for n in notams:
        if n.notam_id and n.notam_id in superseding:
            by = superseding[n.notam_id]
            verb = "cancelled" if by.is_cancellation else "replaced"
            eff.items.append(NotamItem(n, Activity.INACTIVE, f"{verb} by {by.notam_id}", Status.VALID,
                                       f"Superseded: {verb} by {by.notam_id}.", superseded=True))
            continue
        if n.is_cancellation:
            eff.items.append(NotamItem(n, Activity.INACTIVE, "cancellation message", Status.VALID,
                                       n.interpretation))
            continue
        if n.locations and not n.applies_to(icao):
            eff.items.append(NotamItem(n, Activity.POSSIBLE, "location mismatch", Status.CONDITIONAL,
                                       f"NOTAM location {' '.join(n.locations)} does not match {icao} - "
                                       "check that it was entered for the correct airport."))
            continue

        act, reason = n.activity(start, end)
        if act == Activity.INACTIVE:
            eff.items.append(NotamItem(n, act, reason, Status.VALID, "Not in force during the assessed period."))
            continue

        possible = act == Activity.POSSIBLE
        cat = n.category
        if cat == NotamCategory.AERODROME_CLOSURE:
            (eff.aerodrome_possibly_closed if possible else eff.aerodrome_closed).append(n)
        elif cat == NotamCategory.AERODROME_HOURS:
            eff.hours_notams.append(n)
        elif cat == NotamCategory.RUNWAY_CLOSURE:
            for r in n.runways:
                _add(eff.possibly_closed_runways if possible else eff.closed_runways, r, n)
        elif cat == NotamCategory.ILS_OUTAGE:
            for r in n.runways:
                _add(eff.ils_possibly_unserviceable if possible else eff.ils_unserviceable, r, n)
        elif cat == NotamCategory.NAVAID_OUTAGE:
            for ident in n.navaids:
                _add(eff.navaids_possibly_unserviceable if possible else eff.navaids_unserviceable, ident, n)
        elif cat == NotamCategory.RFF:
            eff.rff_notams.append(n)
            if n.rff_category is not None and not possible:
                eff.rff_category = n.rff_category if eff.rff_category is None else min(eff.rff_category,
                                                                                         n.rff_category)
        elif cat in (NotamCategory.APPROACH_PROCEDURE, NotamCategory.MINIMA_CHANGE):
            eff.approach_procedure_notams.append(n)

        handled = HANDLED_BY.get(cat, "")
        if n.requires_manual_review:
            status = Status.CONDITIONAL
            note = "MANUAL REVIEW REQUIRED: " + "; ".join(n.review_reasons)
        elif handled:
            status = Status.VALID
            note = f"Operational effect evaluated under '{handled}'."
        elif cat.name in info_cats:
            status = Status.VALID
            note = "Informational (category configured as informational in DEMO-NOTAM-001)."
        else:
            status = Status.CONDITIONAL
            note = "Active restriction without a dedicated automatic check - review operational impact."
        if possible and status == Status.VALID and not handled:
            status = Status.CONDITIONAL
            note += f" Activity uncertain: {reason}."
        eff.items.append(NotamItem(n, act, reason, status, note, handled_by=handled))
    return eff
