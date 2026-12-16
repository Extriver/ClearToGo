"""USA / Canada airports: the operator's 'main differences' sheet (operator decision 2026-12-16, register Q51).

Every airport whose country gives an OM-A region (``AirportInfo.region`` = USA / CANADA) is calculated with the
values of rule ``OPR-USCAN-001`` for that region, in every role. The rule comes with the operator's OM-A rules pack;
no value is built into the program. Without the rule (older pack) the OM-A calculation is used unchanged.

Parameters per region (every key optional - a missing key leaves that part of the OM-A calculation as it is):
    cat_c_max_vref_kt       approach category C up to this Vref, D above
    takeoff_min_rvr_ft      take-off minimum RVR
    lvto_inexperienced_captain  False = no LVO take-off for an inexperienced captain
    cat1                    {"vis_sm", "rvr_ft"} CAT I lowest values (replace OM-A 10.1.5.2.4)
    cat2_rvr_ft / cat3_rvr_ft  CAT II / CAT III lowest RVR
    cat23_max_crosswind_kt  CAT II/III crosswind limit
    alternate               USA: two_navaids / one_navaid / cat2 / cat3 {"add_ft", "add_sm"}
                            Canada: two_precision / one_precision / npa_only {"add_ft", "add_sm", "min_ft", "min_sm"}
    gusts_always            wind including gusts in every role
    rff_no_reductions       no RFFS category below the aircraft category
    inexperienced_vis       {"add_sm", "min_sm", "add_rvr_ft", "min_rvr_ft"}
    notes                   reminders shown on the airport (information)
"""

from __future__ import annotations

from typing import Any, Optional

from ..core.units import to_metres

R_USCAN = "OPR-USCAN-001"
NAMES = {"USA": "USA", "CANADA": "Canada"}


def sheet(rules, region: str) -> Optional[dict]:
    """The sheet values for ``region`` ('USA' / 'CANADA'), or None (other region, or rule not in the rule base)."""
    if region not in NAMES or rules is None:
        return None
    v = rules.param(R_USCAN, region)
    return v if isinstance(v, dict) else None


def value(rules, region: str, key: str, default: Any = None) -> Any:
    s = sheet(rules, region)
    return s.get(key, default) if s else default


def ft_m(ft: float) -> int:
    """Feet -> metres, the same conversion as the charts and forecasts (core.units)."""
    return to_metres(ft, "FT") or 0


def sm_m(sm: float) -> int:
    """Statute miles -> metres (1/2 SM = 805 m, 1 SM = 1609 m), as forecasts in SM are converted."""
    return to_metres(sm, "SM") or 0


def label(region: str) -> str:
    return f"{NAMES.get(region, region)} provisions (OPR-USCAN-001, operator sheet)"


def approach_category(base: str, region: str, vref_kt: Optional[int], rules) -> tuple[str, str]:
    """(category, note) for an airport of ``region``: C up to the sheet Vref, D above. ``note`` is '' when the sheet
    does not apply; it says why when Vref is not entered (the aircraft category is then kept)."""
    lim = value(rules, region, "cat_c_max_vref_kt")
    if lim is None:
        return base, ""
    if vref_kt is None:
        return base, (f"Vref not entered - approach category {base or '?'} of the aircraft type used. "
                      f"{NAMES[region]}: Vref up to {lim} kt = CAT C, above {lim} kt = CAT D - enter Vref "
                      "(Flight step) to confirm.")
    cat = "C" if vref_kt <= lim else "D"
    return cat, f"Vref {vref_kt} kt -> approach category {cat} ({NAMES[region]}: CAT C up to {lim} kt, CAT D above)."
