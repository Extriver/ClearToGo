"""Plain-language explanation of how an airport's minimum was obtained (the 'Explanation' popup).

Built only from the calculation record of the assessment (minima_calc steps, the planning option used and the weather
check), so the words always match the numbers. Nothing is calculated here.
"""

from __future__ import annotations

from ..core.enums import CheckCategory, Status
from ..core.models import AirportAssessment

# what each OM-A table does, in plain words. No numbers here: the airline's values are in the calculation lines
# that follow (built by the engine from the rules), so the words never disagree with the rules file.
TABLES = [
    ("EDTO", "EDTO alternate (OM-A 10.5.1.7.2): an extra margin is added on top of the landing minimum (precision "
             "approach, or non-precision / circling) - the values are in the calculation below."),
    ("Canada", "Canadian airport - Canada alternate table (OM-A 10.1.5.4, Canada only): the margin depends on the "
               "precision approaches available (two or more to separate runways, one, or non-precision only), "
               "whichever is greater, compared as ground visibility - the values are in the calculation below."),
    ("USA", "US airport - USA alternate table (OM-A 10.1.5.4, USA only): the margin depends on one navaid facility "
            "or two facilities to different runways (added to the higher minima); usable CAT II / III rows; compared "
            "as visibility - the values are in the calculation below."),
    ("alternate weather minima", "Alternate - OM-A alternate weather minima table (10.1.5.4) for this approach "
                                 "type."),
    ("destination", "Destination - the landing minimum applies, nothing is added (USA / Canada: the ceiling must "
                    "also be at or above the DH)."),
]


def _table_notes(table: str, role: str) -> list[str]:
    t = table or ""
    notes = [txt for key, txt in TABLES[:3] if key in t]
    if not notes and "alternate weather minima" in t:
        notes.append(TABLES[3][1])
    if not notes and role == "DESTINATION":
        notes.append(TABLES[4][1])
    if "EDTO" in t:
        notes.append("Only the EDTO increment is added - never together with the USA / Canada alternate table "
                     "(company procedure 2026-11-24).")
    return notes


def explain_minimum(a: AirportAssessment) -> list[tuple[str, list[str]]]:
    """[(section title, [plain lines])] for the approach used at this airport."""
    calc = a.flags.get("minima_calc") or []
    pm = a.flags.get("planning_min") or {}
    used = pm.get("approaches") or []
    chosen = next((c for c in calc if c["approach"] in used), None)
    out: list[tuple[str, list[str]]] = []
    if chosen is None:
        return [("No minimum", ["No approach could be used for this airport - see the Checks and Approaches tabs."])]
    steps = chosen["steps"]
    name = chosen["approach"]

    pub = next((s for s in steps if s["layer"] == "PUBLISHED"), None)
    if pub:
        body = pub["text"].split(": ", 1)[-1].split(" (")[0]
        out.append(("1. Chart", [f"{name}: the chart gives {body}."]))

    raised = [s["text"] for s in steps if s["layer"] == "OM-A FLOOR" and " raised " in s["text"]]
    floors = [s for s in steps if s["layer"] == "OM-A FLOOR"]
    sheet = any(s.get("ref", "").startswith("OPR-USCAN") for s in floors)
    who = "USA / Canada sheet" if sheet else "OM-A"
    if raised:
        out.append((f"2. Company minimum ({who})", [f"The {who} company minimum is higher than the chart, so it "
                                                    "is raised:"] + raised))
    elif floors:
        out.append((f"2. Company minimum ({who})", [f"The chart is at or above the {who} company minimum - no "
                                                    "change."]))

    pens = [s["text"] for s in steps if s["layer"] == "EQUIPMENT"]
    notam = a.check(CheckCategory.NOTAM)
    if pens:
        out.append(("3. NOTAM penalties", ["A NOTAM reports equipment out of service on this runway; the OM-A "
                                           "penalty is added:"] + pens))
    elif notam is not None and notam.status == Status.UNKNOWN and not a.notam_items:
        out.append(("3. NOTAM penalties", ["NOTAMs were not provided - equipment outages could not be checked."]))
    else:
        out.append(("3. NOTAM penalties", ["No NOTAM reports an equipment outage for this runway - no penalty."]))
    land = chosen.get("landing") or [None, None]
    if land[0] is not None:
        out[-1][1].append(f"Landing minimum: {land[0]} ft / {land[1]} m.")

    if pm:
        desc = pm.get("description", "")
        body = desc.split(": ", 1)[1] if ": " in desc else desc
        body = body.split(" [")[0]  # drop the trailing '[... published ...]' note
        parts = [p.strip() for p in body.split("; then ") if p.strip()]
        role_title = {"DESTINATION": "destination", "DESTINATION_ALTERNATE": "destination alternate",
                      "TAKEOFF_ALTERNATE": "take-off alternate", "EDTO_ALTERNATE": "EDTO alternate",
                      "ENROUTE_ALTERNATE": "en-route alternate"}.get(a.role.name, a.role.value.lower())
        lines = _table_notes(pm.get("table", ""), a.role.name)
        if "inexperienced captain minima" in desc:
            lines.append("Inexperienced captain (OM-A 10.1.5.2.10): DH and visibility increased by the OM-A values "
                         "(with their minimums), compared as visibility (no VIS/RVR conversion).")
        elif "inexperienced captain minimum" in desc:
            lines.append("Inexperienced captain (OM-A 10.1.5.2.10, company procedure 2026-11-24): the captain's minimum "
                         "is set first - not below the OM-A floor - and the planning increment is added to it; "
                         "compared as visibility (no VIS/RVR conversion).")
        elif "inexperienced captain floor" in desc:
            lines.append("Inexperienced captain (OM-A 10.1.5.2.10): the alternate planning minimum may not be below "
                         "the OM-A floor" + (" - it is already above, no change." if "already met" in desc
                                             else " - raised to it."))
        lines += [("Then: " if i else "Calculation: ") + p for i, p in enumerate(parts)]
        out.append((f"4. Planning minimum for the {role_title}", lines))
        kind = "RVR" if pm.get("vis_kind") == "RVR" else "visibility"
        res = [f"The TAF must show at least: ceiling {pm['ceiling_ft']} ft and {kind} {pm['vis_m']} m"
               if pm.get("ceiling_ft") else f"The TAF must show at least: {kind} {pm['vis_m']} m"]
        fw = (a.flags.get("forecast_worst") or {}).get("all")
        wx = a.check(CheckCategory.WEATHER)
        if fw:
            vis = "10 km or more" if fw[0] and fw[0] >= 9999 else f"{fw[0]} m"
            ceil = "no ceiling" if fw[1] is None else f"ceiling {fw[1]} ft"
            verdict = ("meets it" if wx and wx.status in (Status.VALID, Status.CONDITIONAL) else
                       "is below it" if wx and wx.status == Status.INVALID else "cannot be compared")
            res.append(f"Worst forecast in the window: visibility {vis}, {ceil} - the TAF {verdict}.")
        out.append(("5. Result", res))
    return out
