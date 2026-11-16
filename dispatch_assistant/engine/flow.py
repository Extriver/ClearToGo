"""Dispatch Flow result: one line per airport, decided ONLY by what matters for the minima flow.

Per airport (operator decision 2026-11-17):
  * departure: take-off minima (RVR) + airport / runway closed by NOTAM
  * destination / destination alternate / take-off alternate / EDTO alternate:
      weather vs the final planning minima (published -> conversion -> OM-A floors -> NOTAM equipment penalties ->
      planning increments for the purpose) in the airport's time window, approach usable (NOTAM ILS / navaid / runway
      closures), airport closed, RFF category.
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
ROLE = {AirportRole.DEPARTURE: "DEP", AirportRole.DESTINATION: "DEST", AirportRole.DESTINATION_ALTERNATE: "ALTN",
        AirportRole.TAKEOFF_ALTERNATE: "T/O ALTN", AirportRole.EDTO_ALTERNATE: "EDTO"}


@dataclass
class FlowRow:
    icao: str
    role: str
    window: str
    approach: str = ""
    published: str = ""
    final_minima: str = ""
    forecast: str = ""
    status: Status = Status.UNKNOWN
    result: str = ""
    why: list[str] = field(default_factory=list)  # reasons for NOT SUITABLE / INSUFFICIENT DATA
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
    st: list[Status] = []

    def block(check, label):
        if check and check.status == Status.INVALID:
            st.append(Status.INVALID)
            row.why.append(f"{label}: {check.reasons[0] if check.reasons else 'not met'}")

    avail, rwy = a.check(CheckCategory.AVAILABILITY), a.check(CheckCategory.RUNWAY)
    block(avail, "Airport")
    block(rwy, "Runway")
    notam = a.check(CheckCategory.NOTAM)
    if notam and notam.status == Status.UNKNOWN and not a.notam_items:
        row.conditions.append("NOTAMs not provided (closures / equipment outages not checked).")
        st.append(Status.CONDITIONAL)

    if a.role == AirportRole.DEPARTURE:
        to = a.check(CheckCategory.TAKEOFF_MINIMA)
        row.approach = "Take-off"
        row.final_minima = (to.details[0].split(";")[0].replace("Applied: ", "") if to and to.details else "-")
        if to:
            st.append(to.status)
            (row.why if to.status in (Status.INVALID, Status.UNKNOWN) else row.conditions).extend(
                to.reasons[:2] if to.status != Status.VALID else [])
    else:
        wx, apc, rff = a.check(CheckCategory.WEATHER), a.check(CheckCategory.APPROACH), a.check(CheckCategory.RFF)
        pm = a.flags.get("planning_min") or {}
        used = pm.get("approaches") or []
        row.approach = ", ".join(used) or "-"
        calc = [c for c in a.flags.get("minima_calc") or [] if not used or c["approach"] in used]
        row.published = "; ".join(s["text"].split(": ", 1)[-1] for c in calc[:1] for s in c["steps"]
                                  if s["layer"] == "PUBLISHED")
        if pm:
            t = pm.get("table", "")
            table = ("USA table" if "USA" in t else "Canada table" if "Canada" in t else "EDTO" if "EDTO" in t
                     else "landing minima" if a.role == AirportRole.DESTINATION else "CAAI table")
            row.final_minima = (f"{pm['ceiling_ft']} ft / {'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} "
                                f"{pm['vis_m']} m" if pm["ceiling_ft"] else
                                f"{'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} {pm['vis_m']} m") + f" ({table})"
        fw = (a.flags.get("forecast_worst") or {}).get("all")
        if fw:
            row.forecast = f"vis {_vis(fw[0])}, ceiling {'none' if fw[1] is None else str(fw[1]) + ' ft'}"
        if wx:
            st.append(wx.status)
            if wx.status in (Status.INVALID, Status.UNKNOWN):
                row.why.extend(r for r in wx.reasons if "Significant weather" not in r)
                if not wx.reasons:
                    row.why.append("Weather: not determined.")
            elif wx.status == Status.CONDITIONAL:
                row.conditions.extend(wx.reasons)
        if apc:
            if apc.status == Status.INVALID:
                block(apc, "Approach")
            elif apc.status == Status.UNKNOWN and not a.flags.get("minima_calc"):
                st.append(Status.UNKNOWN)
                row.why.append("No approach minima - choose or enter the approach for this airport.")
        for c in calc:  # review flags of the landing-minima layer (penalties, OM-A cases not defined)
            if c["status"] == Status.UNKNOWN.value:
                st.append(Status.UNKNOWN)
                row.why.extend(c["reasons"])
            elif c["reasons"]:
                st.append(Status.CONDITIONAL)
                row.conditions.extend(c["reasons"])
        if rff:
            if rff.status == Status.INVALID:
                block(rff, "RFF")
            elif rff.status == Status.UNKNOWN:
                st.append(Status.CONDITIONAL)
                row.conditions.append("RFF category not recorded - check.")
    row.status = combine_status(st) if st else Status.UNKNOWN
    row.result = RESULT.get(row.status, row.status.value)
    return row


def flow_summary(fa: FlightAssessment) -> list[FlowRow]:
    order = [AirportRole.DEPARTURE, AirportRole.DESTINATION, AirportRole.TAKEOFF_ALTERNATE,
             AirportRole.DESTINATION_ALTERNATE, AirportRole.EDTO_ALTERNATE]
    return [flow_row(a) for a in sorted(fa.airports, key=lambda x: order.index(x.role) if x.role in order else 9)]
