"""Dispatch Flow result: one line per airport, decided ONLY by what matters for the minima flow.

Per airport (operator decision 2026-11-17):
  * departure: take-off minima (RVR) + airport / runway closed by NOTAM
  * destination / destination alternate / take-off alternate / EDTO alternate:
      weather vs the final planning minima (published -> conversion -> OM-A floors -> NOTAM equipment penalties ->
      planning increments for the purpose) in the airport's time window, approach usable (NOTAM ILS / navaid / runway
      closures), airport closed. RFF is not part of the flow for now (operator 2026-11-17); the detailed Flight
      Assessment page still checks it.
Other airport checks (airport data, hours not recorded, commander, regulatory, authorisation list, runway list) do
not change the flow result. OM-A reminders (operator 2026-12-11) are items to check on every matching airport.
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
    acknowledged: list[str] = field(default_factory=list)  # 'to check' items ticked 'Checked' by the dispatcher
    assessment: Optional[AirportAssessment] = None
    other_items: list[tuple[Status, str]] = field(default_factory=list)  # (status, text) of every 'other' item


def _vis(v: Optional[int]) -> str:
    return "-" if v is None else ("10 km+" if v >= 9999 else f"{v} m")


def flow_row(a: AirportAssessment, ack: Optional[set] = None) -> FlowRow:
    """``ack``: 'to check' items the dispatcher ticked as checked - they no longer count for the result
    (only CONDITIONAL items; reasons for NOT SUITABLE / INSUFFICIENT DATA can never be acknowledged)."""
    ack = ack or set()
    if a.role == AirportRole.DEPARTURE:
        win = f"ETD {a.window_start:%d %H%MZ}" if a.window_start else "-"
    else:
        win = (f"{a.window_start:%d %H%MZ}-{a.window_end:%H%MZ}" if a.window_start and a.window_end
               else "-")
    row = FlowRow(a.icao, ROLE.get(a.role, a.role.value), win, assessment=a)
    wx_st: list[Status] = []
    ot_st: list[Status] = []

    def other(status, text, why=True):
        if status == Status.CONDITIONAL and not why and text in ack:
            row.acknowledged.append(text)
            return
        ot_st.append(status)
        (row.other_why if why else row.other_conditions).append(text)
        row.other_items.append((status, text))

    def conditional_wx(reasons):
        """Weather CONDITIONAL items: acknowledged ones drop out; none left -> weather counts as OK."""
        open_ = [x for x in reasons if x not in ack]
        row.acknowledged.extend(x for x in reasons if x in ack)
        row.wx_conditions.extend(open_)
        wx_st.append(Status.CONDITIONAL if open_ else Status.VALID)

    def block(check, label):
        if check and check.status == Status.INVALID:
            other(Status.INVALID, f"{label}: {check.reasons[0] if check.reasons else 'not met'}")

    block(a.check(CheckCategory.AVAILABILITY), "Airport")
    block(a.check(CheckCategory.RUNWAY), "Runway")
    # wind not assessable (no wind in the forecast, limit or runway headings unknown): the runways are then NOT
    # filtered for crosswind / tailwind, so the result cannot be SUITABLE (audit 2026-11-20, SYS-001)
    wc, rc = a.check(CheckCategory.WIND), a.check(CheckCategory.RUNWAY)
    if wc and wc.status == Status.UNKNOWN:
        if rc and rc.status == Status.INVALID:
            pass  # no runway usable: already NOT SUITABLE (runway check)
        elif rc and rc.status == Status.UNKNOWN and any("No runway data" in x for x in rc.reasons):
            # no runway records (approach database only): like the approaches, a review item (operator design)
            other(Status.CONDITIONAL, "Wind not checked - no runway data for this airport: check crosswind / "
                                      "tailwind for the runway of the approach.", why=False)
        else:
            other(Status.UNKNOWN, "Wind not assessed: " + (wc.reasons[0] if wc.reasons else "wind data missing"))
    notam = a.check(CheckCategory.NOTAM)
    if notam and notam.status == Status.UNKNOWN and not a.notam_items:
        other(Status.CONDITIONAL, "NOTAMs not provided (closures / equipment outages not checked).", why=False)
    # NOTAMs in force that need a manual review: never ignored (SYS-002) - full list shown under the TAF
    from .notam_view import is_flagged
    from ..parsers.notam import parse_notam
    for i in (x for x in a.notam_items if is_flagged(x)):  # one item per NOTAM - each can be ticked 'Checked'
        txt = " ".join((parse_notam(i.get("raw", "")).text or "").split())
        other(Status.CONDITIONAL, f"NOTAM {i.get('id', '?')} to review: {_short(txt, 110)}", why=False)

    # OM-A reminders (operator 2026-12-11): requirements the application cannot compute - each one is an item to
    # check, ticked 'Checked' by the dispatcher; never ignored
    rem = a.check(CheckCategory.REMINDER)
    for text in (rem.reasons if rem and rem.status == Status.CONDITIONAL else []):
        other(Status.CONDITIONAL, text, why=False)

    if a.role == AirportRole.DEPARTURE:
        to = a.check(CheckCategory.TAKEOFF_MINIMA)
        row.approach = "Take-off"
        row.final_minima = (to.details[0].split(";")[0].replace("Applied: ", "") if to and to.details else "-")
        if to:
            if to.status == Status.CONDITIONAL:
                conditional_wx(list(dict.fromkeys(to.reasons)))  # every item must be seen and ticked (audit)
            else:
                wx_st.append(to.status)
                if to.status in (Status.INVALID, Status.UNKNOWN):
                    row.wx_why.extend(to.reasons)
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
                     else "landing minima" if a.role == AirportRole.DESTINATION else "alternate table")
            row.final_minima = (f"{pm['ceiling_ft']} ft / {'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} "
                                f"{pm['vis_m']} m" if pm["ceiling_ft"] else
                                f"{'RVR' if pm['vis_kind'] == 'RVR' else 'VIS'} {pm['vis_m']} m") + f" ({table})"
        fw = (a.flags.get("forecast_worst") or {}).get("all")
        if fw:
            row.forecast = f"vis {_vis(fw[0])}, ceiling {'none' if fw[1] is None else str(fw[1]) + ' ft'}"
        # ---- weather
        if wx:
            if wx.status != Status.CONDITIONAL:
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
                conditional_wx(list(dict.fromkeys(wx.reasons)))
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
        # temporary (TEMPO / PROB) wind above the limits on the runway used: the wind check allows it only with the
        # OM-A 10.1.7.4 dual approval - shown as an item to check, like a temporary weather group
        wc = a.check(CheckCategory.WIND)
        used_rwys = {x["runway"] for x in a.approach_rows if x["approach"] in used}
        for d in (wc.details if wc else []):
            if "temporary conditions exceed limits" in d and d.split(":")[0].replace("RWY ", "") in used_rwys:
                other(Status.CONDITIONAL, "Wind " + d, why=False)
        for c in calc:  # review flags of the landing-minima layer (penalties, OM-A cases not defined)
            if c["status"] == Status.UNKNOWN.value:
                for x in c["reasons"]:
                    other(Status.UNKNOWN, x)
            for x in (c["reasons"] if c["status"] != Status.UNKNOWN.value else []):
                other(Status.CONDITIONAL, x, why=False)
        # RFF (operator 2026-11-29, OPR-RFF-001): A330 - below category 8 (published or NOTAM) is red.
        # Unknown RFF adds nothing here (removed from the flow 2026-11-17); Flight Assessment applies OM-A 10.1.4.2.
        rff = a.flags.get("rff") or {}
        if rff.get("available") is not None and rff.get("red_below") is not None                 and rff["available"] < rff["red_below"]:
            other(Status.INVALID, f"RFF CAT {rff['available']} ({rff['source']}) below CAT {rff['red_below']} required "
                                  f"for the {rff['family']} (operator, OPR-RFF-001).")
    row.wx_status = combine_status(wx_st) if wx_st else Status.UNKNOWN
    row.other_status = combine_status(ot_st) if ot_st else Status.VALID
    row.wx_result = WX_RESULT.get(row.wx_status, row.wx_status.value)
    row.other_result = OTHER_RESULT.get(row.other_status, row.other_status.value)
    row.status = combine_status([row.wx_status, row.other_status])
    row.result = RESULT.get(row.status, row.status.value)
    for name in ("wx_why", "wx_conditions", "other_why", "other_conditions"):  # same text once (several approaches)
        setattr(row, name, list(dict.fromkeys(getattr(row, name))))
    row.why = list(dict.fromkeys(row.wx_why + row.other_why))
    row.conditions = list(dict.fromkeys(row.wx_conditions + row.other_conditions))
    row.acknowledged = list(dict.fromkeys(row.acknowledged))
    return row


def ack_key(icao: str, role: str) -> str:
    return f"{icao}|{role}"


def flow_summary(fa: FlightAssessment, acks: Optional[dict] = None) -> list[FlowRow]:
    """``acks``: {'ICAO|ROLE': iterable of acknowledged 'to check' texts} (ticked 'Checked' by the dispatcher)."""
    acks = acks or {}
    order = [AirportRole.DEPARTURE, AirportRole.DESTINATION, AirportRole.TAKEOFF_ALTERNATE,
             AirportRole.DESTINATION_ALTERNATE, AirportRole.EDTO_ALTERNATE, AirportRole.ENROUTE_ALTERNATE]
    out = []
    for a in sorted(fa.airports, key=lambda x: order.index(x.role) if x.role in order else 9):
        role = ROLE.get(a.role, a.role.value)
        out.append(flow_row(a, set(acks.get(ack_key(a.icao, role), ()))))
    return out


def _short(text: str, n: int = 140) -> str:
    t = " ".join(text.split())
    return t if len(t) <= n else t[: n - 3].rstrip() + "..."


def flow_headline(row: FlowRow) -> str:
    """One line saying what decided the airport's result (the full reasons stay in why / conditions)."""
    if row.other_status == Status.INVALID and row.other_why:
        return _short(row.other_why[0].split(" - ")[0] if " - " in row.other_why[0] else row.other_why[0])
    if row.wx_status == Status.INVALID and row.wx_why:
        return "Weather below minima: " + _short(row.wx_why[0], 120)
    if row.status == Status.UNKNOWN and row.why:
        first = next((w for w in row.why if not w.startswith("Not compared")), row.why[0])
        return _short(first)
    if row.conditions:
        return f"{len(row.conditions)} item(s) to check"
    return ""



def _compare_to_used(land: list, used_land: tuple) -> str:
    """'higher than ILS RWY 28 (CAT C) used (200 ft / 805 m)' - what the usable approach is compared with."""
    name, (uh, uv, *_rest) = used_land[0], used_land[1]
    h, v = land[0], land[1]
    if h is None or v is None or uh is None or uv is None:
        return "usable"
    parts = [x for x in ((f"+{h - uh} ft" if h > uh else ""), (f"+{v - uv} m" if v > uv else "")) if x]
    if not parts:
        return f"same or lower minimum than {name} (used: best result for the forecast)"
    return f"higher than {name} used ({uh} ft / {uv} m): {', '.join(parts)}"


def _raise_note(step: dict) -> str:
    """'MDH raised 250 -> 320 ft: category C, full facilities ...' -> 'MDH 250 -> 320 ft by OM-A company minimum'."""
    t = step["text"]
    what, _, rest = t.partition(" raised ")
    value = rest.split(":")[0].strip()
    ref = step.get("ref", "")
    sec = ref.replace("OMA-", "OM-A ").rsplit("-", 1)[0] if ref else "OM-A"
    return f"{what} {value} by the company minimum ({sec})"


def _plain(status: str, label: str, a: AirportAssessment, row: dict, c: dict, rwy: str, wind) -> tuple[str, str]:
    """Plain-language status and reason for the Approaches tab (no formulas)."""
    if status == "USED":
        return ("Your choice", "") if a.flags.get("forced_approach") == label else ("Recommended", "lowest minimum")
    if status == "usable":
        return "Usable", ""
    remarks = " ".join(row.get("remarks") or []).lower()
    if "closed" in remarks:
        return "Not usable", "runway closed (NOTAM)"
    if "ils u/s" in remarks:
        return "Not usable", "ILS out of service (NOTAM)"
    if "navaid" in remarks:
        return "Not usable", "navaid out of service (NOTAM)"
    if "runway not usable" in remarks:
        return "Not usable", "runway not usable"
    if c["status"] == Status.UNKNOWN.value:
        return "Not usable", "minima missing for this aircraft category"
    det = next((d for d in (wind.details if wind else []) if d.startswith(f"RWY {rwy}:")), "")
    if det:
        import re as _re
        xw = _re.search(r"XW (\d+) kt", det)
        tw = _re.search(r"TW (\d+) kt", det)
        parts = ([f"tailwind {tw.group(1)} kt"] if tw and int(tw.group(1)) > 0 else []) +                 ([f"crosswind {xw.group(1)} kt"] if xw else [])
        return "Not usable", f"too much wind for runway {rwy} (" + ", ".join(parts) + ")"
    return "Not usable", (row.get("remarks") or ["not available"])[0]


def recommended_text(a: AirportAssessment, overview: list[dict]) -> str:
    """One sentence: which approach is recommended and why."""
    best = next((o for o in overview if o["status"] == "USED"), None)
    if best is None:
        return ""
    mins = f"{best['landing_ft']} ft / {best['landing_m']} m" if best["landing_ft"] is not None else ""
    if a.flags.get("forced_approach") == best["approach"]:  # chosen by the dispatcher: name the recommended one
        ok = [o for o in overview if o["status"] in ("USED", "usable") and o["landing_ft"] is not None]
        low = min(ok, key=lambda o: (o["landing_ft"], o["landing_m"])) if ok else None
        if low is None or low is best or (low["landing_ft"], low["landing_m"]) == (best["landing_ft"],
                                                                                    best["landing_m"]):
            return f"{best['approach']} ({mins}) - also the lowest minimum."
        return (f"{best['approach']} ({mins}). Recommended: {low['approach']} ({low['landing_ft']} ft / "
                f"{low['landing_m']} m), lower minimum.")
    others_ok = [o for o in overview if o["status"] == "usable"]
    wind = "the forecast wind allows runway " + best["runway"] if best["runway"] else "usable"
    why = f"lowest minimum ({mins}) and {wind}" if others_ok or mins else wind
    wx = a.check(CheckCategory.WEATHER)
    if wx and wx.status in (Status.VALID, Status.CONDITIONAL):
        why += "; the TAF meets it"
    elif wx and wx.status == Status.INVALID:
        why += "; the TAF is below it"
    return f"{best['approach']} - {why}."


def approach_overview(a: AirportAssessment) -> list[dict]:
    """Every approach of the airport with its status for this flight:
    USED (the one the planning minima come from), usable (higher minimum), or not usable + reason
    (runway closed / ILS U/S by NOTAM, wind not suitable, minima incomplete). Order: used, usable, not usable."""
    if a is None:
        return []
    pm = a.flags.get("planning_min") or {}
    used = set(pm.get("approaches") or [])
    rows_by_label = {r.get("approach"): r for r in a.approach_rows}
    wind_ok = a.flags.get("wind_ok_runways")
    has_rwys = any(r.get("runway") for r in a.runway_rows)
    wind = a.check(CheckCategory.WIND)
    used_c = next((c for c in a.flags.get("minima_calc") or [] if c["approach"] in used), None)
    used_land = (used_c["approach"], used_c.get("landing")) if used_c and used_c.get("landing") else None
    out = []
    for c in a.flags.get("minima_calc") or []:
        label = c["approach"]
        row = rows_by_label.get(label, {})
        rwy = row.get("runway", "")
        pub = next((s["text"].split(": ", 1)[-1].split(" (")[0] for s in c["steps"] if s["layer"] == "PUBLISHED"), "")
        land = c.get("landing") or [None, None, ""]
        pens = [s["text"] for s in c["steps"] if s["layer"] == "EQUIPMENT"]
        if label in used:
            status, reason = "USED", ("chosen by you" if a.flags.get("forced_approach") == label
                                      else "planning minima come from this approach (best)")
        elif row.get("status") == Status.INVALID.value:
            status, reason = "NOT USABLE", "; ".join(row.get("remarks") or ["not available"])
        elif c["status"] == Status.UNKNOWN.value:
            status, reason = "NOT USABLE", "; ".join(c.get("reasons") or ["minima incomplete"])
        elif wind_ok is not None and has_rwys and rwy and rwy not in wind_ok and row.get("category") != "CIRCLING":
            det = next((d for d in (wind.details if wind else []) if d.startswith(f"RWY {rwy}:")), "")
            status, reason = "NOT USABLE", "wind - runway not suitable" + (f" ({det.split(': ', 1)[-1]})" if det else "")
        else:
            status, reason = "usable", _compare_to_used(land, used_land) if used_land else "usable"
        raised = [_raise_note(s) for s in c["steps"] if s["layer"] == "OM-A FLOOR" and " raised " in s["text"]]
        if raised:
            reason += " | " + "; ".join(raised)
        if pens:
            reason += " | NOTAM penalty: " + "; ".join(pens)
        plain = _plain(status, label, a, row, c, rwy, wind)
        tags = (["company minimum applied"] if raised else []) + (["NOTAM penalty"] if pens else [])
        out.append({"approach": label, "runway": rwy, "published": pub, "landing_ft": land[0], "landing_m": land[1],
                    "kind": land[2] if len(land) > 2 else "", "status": status, "reason": reason,
                    "plain_status": plain[0], "plain_reason": plain[1], "tags": tags})
    order = {"USED": 0, "usable": 1, "NOT USABLE": 2}
    out.sort(key=lambda x: (order.get(x["status"], 3), x["approach"]))
    return out


# ---------------------------------------------------------------- result panel checklist (operator 2026-12-04)

_LEVEL = {Status.INVALID: "fail", Status.UNKNOWN: "unknown", Status.CONDITIONAL: "check", Status.VALID: "ok"}
_ORDER = {"fail": 0, "unknown": 1, "check": 2, "ok": 3}


def _item_name(text: str) -> str:
    t = text.lower()
    for key, name in (("airport", "Airport"), ("runway", "Runway"), ("wind", "Wind"), ("notam", "NOTAMs"),
                      ("approach", "Approach"), ("no usable approach", "Approach"), ("rff", "RFF")):
        if t.startswith(key):
            return name
    return "Minimum"


def flow_checklist(row: FlowRow) -> list[dict]:
    """The airport's checks as one list for the result panel: {level: fail / unknown / check / ok, name, text}.
    Failed items first, then not determined, then to check, then passed. Only what the flow result itself used -
    nothing is added or assumed."""
    a = row.assessment
    out: list[dict] = []
    dep = row.role == "DEP"
    wx_name = "Take-off minimum" if dep else "Weather"
    lvl = _LEVEL.get(row.wx_status, "unknown")
    if lvl in ("fail", "unknown"):
        first = next((w for w in row.wx_why if not w.startswith("Not compared")), row.wx_why[0] if row.wx_why else
                     "not determined")
        out.append({"level": lvl, "name": wx_name, "text": _short(first, 150)})
    elif lvl == "check":
        n = len(row.wx_conditions)
        out.append({"level": "check", "name": wx_name, "text": f"{n} item(s) to check" + (
            f" - {_short(row.wx_conditions[0], 110)}" if row.wx_conditions else "")})
    else:
        out.append({"level": "ok", "name": wx_name, "text": "TAF meets the take-off minimum" if dep else
                    f"TAF meets {row.final_minima.split(' (')[0] or 'the minimum'} in the window"})
    notams = [t for st, t in row.other_items if t.startswith("NOTAM ") and "to review" in t]
    for st, text in dict.fromkeys(row.other_items):
        if text in notams:
            continue
        out.append({"level": _LEVEL.get(st, "unknown"), "name": _item_name(text), "text": _short(text, 150)})
    if notams:
        out.append({"level": "check", "name": "NOTAMs", "text": f"{len(notams)} NOTAM(s) to review - "
                    + ", ".join(t.split()[1].rstrip(":") for t in notams[:6]) + (" ..." if len(notams) > 6 else "")})
    named = {i["name"] for i in out if i["level"] != "ok"}
    if a is not None:
        pm = a.flags.get("planning_min") or {}
        if not dep and pm and "Approach" not in named and row.approach not in ("", "-"):
            out.append({"level": "ok", "name": "Approach", "text": f"{row.approach} usable"})
        if a.notam_items and "NOTAMs" not in named:
            out.append({"level": "ok", "name": "NOTAMs", "text": f"{len(a.notam_items)} read - none to review"})
        wc = a.check(CheckCategory.WIND)
        if wc and wc.status == Status.VALID and "Wind" not in named:
            out.append({"level": "ok", "name": "Wind", "text": "wind check passed"})
    out.sort(key=lambda i: _ORDER.get(i["level"], 9))
    return out
