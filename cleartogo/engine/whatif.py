"""'What would make it valid' (operator 2026-12-14): for an airport that is not VALID, what the check found in
figures and which changes would give a better result.

Nothing here applies a rule of its own: every answer is the result of the SAME engine run again with one change
(a later departure, another approach already evaluated by the check, the flight's other data unchanged). The
answers are suggestions for the dispatcher; the flight is never changed here. Pure (no Qt / DB).
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

from ..core.enums import CheckCategory, Status
from ..core.models import AirportAssessment, FlightAssessment

RANK = {Status.VALID: 0, Status.CONDITIONAL: 1, Status.UNKNOWN: 2, Status.INVALID: 3,
        Status.NOT_APPLICABLE: 0}


@dataclass
class Figures:
    """What the weather check compared: required planning minimum and the worst forecast in the window."""
    required: str = ""
    forecast: str = ""
    short: list[str] = field(default_factory=list)  # 'ceiling 150 ft short', ...
    table: str = ""


@dataclass
class Option:
    title: str
    text: str
    status: Optional[Status] = None   # result with this change (None: information only)
    action: str = ""                   # 'suggest' -> the existing 'Find a new ...' suggestions


@dataclass
class WhatIf:
    icao: str
    role: str
    status: Status
    why: list[str] = field(default_factory=list)        # what decided the result (as on the screen)
    to_check: list[str] = field(default_factory=list)   # items still to check
    figures: Optional[Figures] = None
    options: list[Option] = field(default_factory=list)


def _fmt_vis(v: Optional[int], kind: str = "VIS") -> str:
    if v is None:
        return "not forecast"
    if v >= 9999:
        return "10 km or more"
    return f"{'RVR' if kind == 'RVR' else 'visibility'} {v} m"


def figures(a: AirportAssessment) -> Optional[Figures]:
    pm = a.flags.get("planning_min") or {}
    if not pm:
        return None
    fw = (a.flags.get("forecast_worst") or {}).get("all")
    kind = pm.get("vis_kind", "VIS")
    req = []
    if pm.get("ceiling_ft"):
        req.append(f"ceiling {pm['ceiling_ft']} ft")
    req.append(_fmt_vis(pm.get("vis_m"), kind))
    f = Figures(required=", ".join(req), table=pm.get("table", ""))
    if fw:
        vis, ceil = fw[0], fw[1]
        f.forecast = f"{'no ceiling' if ceil is None else f'ceiling {ceil} ft'}, {_fmt_vis(vis)}"
        if pm.get("ceiling_ft") and ceil is not None and ceil < pm["ceiling_ft"]:
            f.short.append(f"ceiling {pm['ceiling_ft'] - ceil} ft below")
        if pm.get("vis_m") and vis is not None and vis < pm["vis_m"]:
            f.short.append(f"visibility {pm['vis_m'] - vis} m below")
    return f


def _row_status(fa: FlightAssessment, icao: str, role: str, acks: Optional[dict]) -> Optional[Status]:
    from .flow import flow_summary
    row = next((r for r in flow_summary(fa, acks) if r.icao == icao and r.role == role), None)
    return row.status if row else None


def earliest_delay(flight, icao: str, role: str, status: Status, run: Callable[[object], FlightAssessment],
                   acks: Optional[dict] = None, step_min: int = 30, max_min: int = 12 * 60
                   ) -> Optional[tuple[int, Status, list[tuple[str, str, Status, Status]]]]:
    """Smallest departure delay (whole flight shifted, every time window with it) after which the airport's
    result is better. Returns (minutes, new status, [(icao, role, before, after) of other airports that change])."""
    from .flow import flow_summary
    if flight.etd is None or flight.eta is None:
        return None
    base = {(r.icao, r.role): r.status for r in flow_summary(run(flight), acks)}
    for m in range(step_min, max_min + 1, step_min):
        d = timedelta(minutes=m)
        moved = dataclasses.replace(flight, etd=flight.etd + d, eta=flight.eta + d,
                                    std=flight.std + d if flight.std else None,
                                    sta=flight.sta + d if flight.sta else None,
                                    flight_date=(flight.etd + d).date(),
                                    edto_eep=flight.edto_eep + d if flight.edto_eep else None,
                                    edto_exp=flight.edto_exp + d if flight.edto_exp else None)
        rows = flow_summary(run(moved), acks)
        new = next((r.status for r in rows if r.icao == icao and r.role == role), None)
        if new is not None and RANK[new] < RANK[status]:
            others = [(r.icao, r.role, base.get((r.icao, r.role)), r.status) for r in rows
                      if (r.icao, r.role) != (icao, role) and base.get((r.icao, r.role)) not in (None, r.status)]
            return m, new, others
    return None


def _hm(m: int) -> str:
    h, mm = divmod(m, 60)
    return f"{h} h {mm:02d} min" if h else f"{mm} min"


def what_if(fa: FlightAssessment, icao: str, role: str, run: Callable[[object], FlightAssessment],
            acks: Optional[dict] = None) -> Optional[WhatIf]:
    """``run(flight)`` = the engine with the flight's data (assess_flight with the same inputs, rules and now)."""
    from .flow import flow_summary
    row = next((r for r in flow_summary(fa, acks) if r.icao == icao and r.role == role), None)
    if row is None or row.assessment is None:
        return None
    a = row.assessment
    w = WhatIf(icao, role, row.status)
    w.why, w.to_check = list(row.why), list(row.conditions)
    wx = a.check(CheckCategory.WEATHER)
    if wx is not None and wx.status != Status.NOT_APPLICABLE:
        w.figures = figures(a)
    if row.status == Status.VALID:
        return w

    # 1. a later departure (every window moves with it)
    if role != "DEP":
        found = earliest_delay(fa.flight, icao, role, row.status, run, acks)
        if found:
            m, st, others = found
            etd = fa.flight.etd + timedelta(minutes=m)
            eta = fa.flight.eta + timedelta(minutes=m)
            txt = (f"With the departure {_hm(m)} later (ETD {etd:%H:%M}Z, ETA {eta:%H:%M}Z) {icao} is "
                   f"{st.value}. Every time window moves with the flight.")
            if others:
                txt += " Other airports change too: " + "; ".join(
                    f"{i} {r} {b.value} → {n.value}" for i, r, b, n in others) + "."
            w.options.append(Option(f"Later departure: {_hm(m)}", txt, st))
        else:
            w.options.append(Option("Later departure: no improvement within 12 h",
                                    "Departure delayed in 30-min steps up to 12 h: the result of this airport does "
                                    "not improve (TAF validity, NOTAMs or other checks).", None))

    # 2. another approach (the weather check evaluated every planning option)
    opts = a.flags.get("option_results") or []
    used = set((a.flags.get("planning_min") or {}).get("approaches") or [])
    others = [o for o in opts if not used & set(o["approaches"])]
    if others:
        better = [o for o in others if RANK[Status(o["status"])] < RANK.get(wx.status if wx else Status.UNKNOWN, 3)]
        lines = " · ".join(f"{', '.join(o['approaches'])}: {Status(o['status']).value}" for o in others[:5])
        if better:
            b = better[0]
            w.options.append(Option(f"Another approach: {', '.join(b['approaches'])}",
                                    f"Weather check with this approach: {Status(b['status']).value} "
                                    f"({b['description']}). All options: {lines}. Choose it in the Approaches tab "
                                    "(other checks unchanged).", Status(b["status"])))
        else:
            w.options.append(Option("Another approach: none gives a better weather result", lines,
                                    Status.INVALID if wx and wx.status == Status.INVALID else None))
    unusable = [r for r in a.approach_rows if r.get("status") not in (Status.VALID.value, Status.CONDITIONAL.value)
                and r.get("remarks")]
    if unusable and role != "DEP":
        w.options.append(Option("Approaches not usable",
                                " · ".join(f"{r['approach']}: {'; '.join(r['remarks'])}" for r in unusable[:4]),
                                None))

    # 3. another airport (the existing authorised-airport suggestions)
    if role in ("ALTN", "EDTO", "60 MIN"):
        w.options.append(Option({"ALTN": "Another alternate", "EDTO": "Another EDTO airport"}.get(
            role, "Another 60-min airport"), "Authorised airports near the route, checked with the same engine.",
            None, action="suggest"))
    return w
