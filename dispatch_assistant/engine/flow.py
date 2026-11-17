"""Dispatch Flow result: one line per airport, decided ONLY by what matters for the minima flow.

Per airport (operator decision 2026-11-17):
  * departure: take-off minima (RVR) + airport / runway closed by NOTAM
  * destination / destination alternate / take-off alternate / EDTO alternate:
      weather vs the final planning minima (published -> conversion -> OM-A floors -> NOTAM equipment penalties ->
      planning increments for the purpose) in the airport's time window, approach usable (NOTAM ILS / navaid / runway
      closures), airport closed. RFF is not part of the flow for now (operator 2026-11-17); the detailed Flight
      Assessment page still checks it.
Other airport checks (airport data, hours not recorded, commander, regulatory, authorisation list, runway list) do
not change the flow result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..core.enums import AirportRole, CheckCategory, Status, combine_status
from ..core.models import AirportAssessment, FlightAssessment

RESULT = {Status.VALID: "SUITABLE", Status.CONDITIONAL: "SUITABLE (conditions)", Status.INVALID: "NOT SUITABLE",
          Status.UNKNOWN: "INSUFFICIENT DATA"}
WX_RESULT = {Status.VALID: "WX OK", Status.CONDITIONAL: "WX OK (conditions)", Status.INVALID: "WX BELOW MINIMA",
             Status.UNKNOWN: "WX NOT ASSESSED"}
OTHER_RESULT = {Status.VALID: "OK", Status.CONDITIONAL: "OK (check)", Status.INVALID: "NOT OK",
                Status.UNKNOWN: "MISSING DATA"}
ROLE = {AirportRole.DEPARTURE: "DEP", AirportRole.DESTINATION: "DEST", AirportRole.DESTINATION_ALTERNATE: "ALTN",
        AirportRole.TAKEOFF_ALTERNATE: "T/O ALTN", AirportRole.EDTO_ALTERNATE: "EDTO",
        AirportRole.ENROUTE_ALTERNATE: "60 MIN"}


@dataclass
class FlowRow:
    icao: str
    role: str
    window: str
    approach: str = ""
    published: str = ""
    final_minima: str = ""
    forecast: str = ""
    # weather: TAF vs the final minima in the window (departure: TAF vs take-off minimum)
    wx_status: Status = Status.UNKNOWN
    wx_result: str = ""
    wx_why: list[str] = field(default_factory=list)
    wx_conditions: list[str] = field(default_factory=list)
    # other: approach usable / minima available, NOTAM closures and equipment penalties, review flags (RFF removed for now)
    other_status: Status = Status.VALID
    other_result: str = ""
    other_why: list[str] = field(default_factory=list)
    other_conditions: list[str] = field(default_factory=list)
    # overall = weather + other
    status: Status = Status.UNKNOWN
    result: str = ""
    why: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    assessment: Optional[AirportAssessment] = None


def _vis(v: Optional[int]) -> str:
    return "-" if v is None else ("10 km+" if v >= 9999 else f"{v} m")


def flow_row(a: AirportAssessment) -> FlowRow:
    if a.role == AirportRole.DEPARTURE:
        win = f"ETD {a.window_start:%d %H%MZ}" if a.window_start else "-"
    else:
        win = (f"{a.window_start:%d %H%MZ}-{a.window_end:%H%MZ}" if a.window_start and a.window_end
               else "-")
    row = FlowRow(a.icao, ROLE.get(a.role, a.role.value), win, assessment=a)
    wx_st: list[Status] = []
    ot_st: list[Status] = []

    def other(status, text, why=True):
        ot_st.append(status)
        (row.other_why if why else row.other_conditions).append(text)

    def block(check, label):
        if check and check.status == Status.INVALID:
            other(Status.INVALID, f"{label}: {check.reasons[0] if check.reasons else 'not met'}")

    block(a.check(CheckCategory.AVAILABILITY), "Airport")
    block(a.check(CheckCategory.RUNWAY), "Runway")
    notam = a.check(CheckCategory.NOTAM)
    if notam and notam.status == Status.UNKNOWN and not a.notam_items:
        other(Status.CONDITIONAL, "NOTAMs not provided (closures / equipment outages not checked).", why=False)
    # NOTAMs in force that need a manual review: never ignored (SYS-002) - full list shown under the TAF
    from .notam_view import is_flagged
    review = [i for i in a.notam_items if is_flagged(i)]
    if review:
        other(Status.CONDITIONAL, f"{len(review)} NOTAM(s) in force need manual review - see the list under the "
                                  "TAF.", why=False)

    if a.role == AirportRole.DEPARTURE:
        to = a.check(CheckCategory.TAKEOFF_MINIMA)
        row.approach = "Take-off"
        row.final_minima = (to.details[0].split(";")[0].replace("Applied: ", "") if to and to.details else "-")
        if to:
            wx_st.append(to.status)
            if to.status in (Status.INVALID, Status.UNKNOWN):
                row.wx_why.extend(to.reasons[:2])
            elif to.status == Status.CONDITIONAL:
                row.wx_conditions.extend(to.reasons[:2])
    else:
        wx, apc = a.check(CheckCategory.WEATHER), a.check(CheckCategory.APPROACH)
        pm = a.flags.get("planning_min") or {}
        used = pm.get("approaches") or []
        row.approach = ", ".join(used) or "-"
        calc = [c for c in a.flags.get("minima_calc") or [] if not used or c["approach"] in used]
        row.published = "; ".join(s["text"].split(": ", 1)[-1] for c in calc[:1] for s in c["steps"]
                                  if s["layer"] == "PUBLISHED")
        if pm:
            t = pm.get("table", "")
            table = ("EDTO + Canada table" if "EDTO" in t and "Canada" in t
                     else "EDTO + USA table" if "EDTO" in t and "USA" in t else "USA table" if "USA" in t
                     else "Canada table" if "Canada" in t else "EDTO" if "EDTO" in t
                     else "published minima" if "Published" in t
                     else "landing minima" if a.role == AirportRole.DESTINATION else "CAAI table")
            row.final_minima = (f"{pm['ceiling_ft']} ft / {'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} "
                                f"{pm['vis_m']} m" if pm["ceiling_ft"] else
                                f"{'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} {pm['vis_m']} m") + f" ({table})"
        fw = (a.flags.get("forecast_worst") or {}).get("all")
        if fw:
            row.forecast = f"vis {_vis(fw[0])}, ceiling {'none' if fw[1] is None else str(fw[1]) + ' ft'}"
        # ---- weather
        if wx:
            wx_st.append(wx.status)
            if wx.status in (Status.INVALID, Status.UNKNOWN):
                if not pm:  # no minima to compare with: say why (approach dropped, runway not suitable for wind...)
                    causes = [r for r in wx.reasons if not r.startswith(("No planning minima", "Canadian EDTO",
                                                                         "US EDTO", "60-min en-route"))
                              and " table selected" not in r]
                    row.wx_why.append("Not compared - no planning minima" + (":" if causes else
                                                                             " (approach missing, see Other)."))
                    row.wx_why.extend(causes)
                    wc = a.check(CheckCategory.WIND)
                    if wc and any("not suitable (wind)" in r for r in causes):
                        row.wx_why.extend(d for d in wc.details if "EXCEEDED" in d)
                else:
                    row.wx_why.extend(r for r in wx.reasons if "Significant weather" not in r)
                if not row.wx_why:
                    row.wx_why.append("Weather: not determined.")
            elif wx.status == Status.CONDITIONAL:
                row.wx_conditions.extend(wx.reasons)
        # ---- other
        if apc:
            if apc.status == Status.INVALID:
                block(apc, "Approach")
            elif not a.flags.get("minima_calc") or not pm:
                dropped = [f"{x['approach']}: " + "; ".join(x["remarks"]) for x in a.approach_rows
                           if x["status"] not in (Status.VALID.value, Status.CONDITIONAL.value) and x["remarks"]]
                wind = [r for r in (wx.reasons if wx else []) if "not suitable (wind)" in r]
                other(Status.UNKNOWN, "No usable approach for the planning minima" + (" - " + " | ".join(dropped)
                      if dropped else " - " + wind[0] + " Enter an approach to a runway suitable for the wind." if wind
                      else " - choose or enter the approach for this airport.")
                      + (" Choose another approach in step 5 or correct the entry." if dropped else ""))
        for c in calc:  # review flags of the landing-minima layer (penalties, OM-A cases not defined)
            if c["status"] == Status.UNKNOWN.value:
                for x in c["reasons"]:
                    other(Status.UNKNOWN, x)
            for x in (c["reasons"] if c["status"] != Status.UNKNOWN.value else []):
                other(Status.CONDITIONAL, x, why=False)
        # RFF: removed from the flow for now (operator 2026-11-17) - still checked on the Flight Assessment page
    row.wx_status = combine_status(wx_st) if wx_st else Status.UNKNOWN
    row.other_status = combine_status(ot_st) if ot_st else Status.VALID
    row.wx_result = WX_RESULT.get(row.wx_status, row.wx_status.value)
    row.other_result = OTHER_RESULT.get(row.other_status, row.other_status.value)
    row.status = combine_status([row.wx_status, row.other_status])
    row.result = RESULT.get(row.status, row.status.value)
    row.why = row.wx_why + row.other_why
    row.conditions = row.wx_conditions + row.other_conditions
    return row


def flow_summary(fa: FlightAssessment) -> list[FlowRow]:
    order = [AirportRole.DEPARTURE, AirportRole.DESTINATION, AirportRole.TAKEOFF_ALTERNATE,
             AirportRole.DESTINATION_ALTERNATE, AirportRole.EDTO_ALTERNATE, AirportRole.ENROUTE_ALTERNATE]
    return [flow_row(a) for a in sorted(fa.airports, key=lambda x: order.index(x.role) if x.role in order else 9)]
