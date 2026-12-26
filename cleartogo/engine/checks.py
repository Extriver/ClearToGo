"""Airport-level operational checks (OM-A Rev 41 based where available).

Each check is a deterministic function ``(ctx) -> CheckResult``. Checks run in
the order of ``AIRPORT_CHECKS``; later checks use data derived by earlier ones
(usable runways -> wind-suitable runways -> available approaches -> minima).

SYS-001: missing or unreliable information produces UNKNOWN, never VALID.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Callable, Optional

from ..core.enums import AirportRole, CheckCategory, Status, combine_status
from ..core.models import CheckResult
from ..parsers.common import VISIBILITY_10KM_OR_MORE, Wind
from ..parsers.notam import Activity
from ..parsers.taf import ForecastConditions, ForecastPeriod
from ..rules.rule import need
from . import region_rules
from .context import AirportContext
from .minima import MinimaOption, best_lowest_minimum, planning_options

PRECIP_CODES = {"RA", "SN", "DZ", "PL", "GR", "GS", "SG", "UP", "IC"}
FROZEN_CODES = {"SN", "PL", "SG", "IC", "GR", "GS"}
PERSISTENT_CODES = {"BR", "FG", "HZ", "DU", "SA", "FU", "VA", "PY"}

R_TAF = "OMA-10.1.7.4-01"
R_BELOW = "OMA-10.1.7-01"
R_XWIND = "OMA-10.3.18.3.4.4-01"
R_RFF_TYPE = "OMA-10.1.4.2-01"
R_RFF_MIN = "OMA-10.1.4.2.1-01"
R_RFF_FLOW = "OPR-RFF-001"
R_INEXP = "OMA-10.1.5.2.10-01"
R_TOMIN = "OMA-10.1.5.1.3-01"
R_CAT = "OMA-10.1.4.3-01"
R_AUTH = "OMA-2.3.7-01"
R_TW = "OMA-10.3.18.3.4.4-02"
R_NARROW = "OMA-10.3.18.3.4.5-01"
R_WPOL = "OMA-10.3.18.1.8-01"
R_EDTO_ADEQ = "OMA-10.5.1-01"
R_OPSPEC = "OMA-2.3.1-01"

DUAL_APPROVAL = "may be disregarded only with dual approval of the shift operation manager and the PIC"
NOTE1 = ("AND OM-A 10.1.7.4 note 1: (a) 30 min additional fuel at 1500 ft (standard conditions); (b) two "
         "separate runways, available by NOTAM, each with an operational precision approach at the filed alternate")


# =========================================================================== helpers


def _fmt_vis(v: Optional[int]) -> str:
    if v is None:
        return "unknown"
    return "10 km or more" if v >= VISIBILITY_10KM_OR_MORE else f"{v} m"


def wind_components(direction: float, speed: float, runway_heading: float) -> tuple[float, float]:
    """Return (headwind, crosswind) - headwind negative means tailwind."""
    angle = math.radians(direction - runway_heading)
    return speed * math.cos(angle), abs(speed * math.sin(angle))


def worst_components(wind: Wind, runway_heading: float, include_gusts: bool) -> tuple[float, float, str]:
    """Worst (crosswind, tailwind) for a wind group, considering VRB and direction variation."""
    speed = wind.speed_kt or 0
    if include_gusts and wind.gust_kt:
        speed = max(speed, wind.gust_kt)
    if wind.variable or wind.direction_deg is None:
        return float(speed), float(speed), "variable direction - worst case assumed"
    dirs = [wind.direction_deg]
    if wind.variation_from is not None and wind.variation_to is not None:
        a, b = wind.variation_from, wind.variation_to
        span = (b - a) % 360
        dirs = [(a + k) % 360 for k in range(0, span + 1, 5)] + [b]
    xw = tw = 0.0
    for d in dirs:
        head, cross = wind_components(d, speed, runway_heading)
        xw = max(xw, cross)
        tw = max(tw, -head)
    return xw, max(tw, 0.0), ""


def worst_headwind(wind: Wind, runway_heading: float, include_gusts: bool) -> float:
    """Largest headwind component of a wind group (CAT II/III autoland headwind limit), same assumptions as
    worst_components: variable direction = the full speed."""
    speed = wind.speed_kt or 0
    if include_gusts and wind.gust_kt:
        speed = max(speed, wind.gust_kt)
    if wind.variable or wind.direction_deg is None:
        return float(speed)
    dirs = [wind.direction_deg]
    if wind.variation_from is not None and wind.variation_to is not None:
        a, b = wind.variation_from, wind.variation_to
        dirs = [(a + k) % 360 for k in range(0, (b - a) % 360 + 1, 5)] + [b]
    return max(0.0, max(wind_components(d, speed, runway_heading)[0] for d in dirs))


def _metar_applicable(ctx: AirportContext) -> bool:
    if ctx.metar is None or ctx.metar.nil or not ctx.has_window:
        return False
    return _metar_applicable_time(ctx)


R_WXVAL = "OPR-WX-001"


def metar_validity_min(ctx: AirportContext) -> Optional[int]:
    """METAR validity per operator policy: trend validity (2 h) if a TREND is included, else next routine report."""
    m = ctx.metar
    if m is None:
        return None
    key = "metar_trend_validity_min" if m.trend else "metar_no_trend_validity_min"
    return ctx.rules.param(R_WXVAL, key)


def metar_trend_note(ctx: AirportContext) -> str:
    """A METAR TREND with change groups (BECMG / TEMPO / FM / TL / AT) is not decoded by this application: it must be
    read by the dispatcher (audit 2026-11-20 - it was ignored while still giving the METAR its 2 h trend validity)."""
    t = (ctx.metar.trend if ctx.metar else "") or ""
    if not t or t.strip().upper() == "NOSIG" or not re.search(r"\b(BECMG|TEMPO|FM\d{4}|TL\d{4}|AT\d{4})\b", t):
        return ""
    return f"METAR TREND not evaluated automatically: '{t.strip()}' - check it against the minima."


def _metar_applicable_time(ctx: AirportContext) -> bool:
    """Is the assessed time near enough that a current observation is required/used?"""
    if ctx.flight.forecast_only:  # Dispatch Flow: TAF only (operator decision 2026-11-17)
        return False
    horizon = ctx.rules.param(R_WXVAL, "metar_required_within_min")
    if not (ctx.has_window and horizon is not None and ctx.window_start):
        return False
    if ctx.window_start - ctx.now > timedelta(minutes=horizon):
        return False
    m = ctx.metar
    val = metar_validity_min(ctx)
    if m is None or m.observed_at is None or val is None:
        return True  # near-term: a valid observation is required (missing -> flagged by the caller)
    expires = m.observed_at + timedelta(minutes=val)
    if ctx.now > expires:
        return True  # expired report: keep it in scope so the caller flags it (SYS-001)
    # valid report: it represents the assessed time only up to its expiry; later times use the TAF
    return ctx.window_start <= expires


def _metar_fresh(ctx: AirportContext) -> tuple[bool, str]:
    m = ctx.metar
    if m is None:
        return False, "No METAR provided"
    if m.nil:
        return False, "METAR is NIL"
    if m.observed_at is None:
        return False, "METAR observation time could not be determined"
    val = metar_validity_min(ctx)
    if val is None:
        return False, f"METAR validity rule {R_WXVAL} not configured"
    age = m.age_minutes(ctx.now)
    assert age is not None
    if age < -10:
        return False, f"METAR observation time is {abs(age):.0f} min in the future - check date/time"
    basis = "with TREND" if m.trend else "without TREND"
    if age > val:
        return False, (f"METAR EXPIRED (observed {m.observed_at:%H:%MZ}, {age:.0f} min ago; validity {val} min "
                       f"{basis})")
    return True, f"METAR observed {m.observed_at:%H:%MZ}, valid until {m.observed_at + timedelta(minutes=val):%H:%MZ} " \
                 f"({basis})"


def _taf_usable(ctx: AirportContext) -> tuple[bool, str]:
    t = ctx.taf
    if t is None:
        return False, "No TAF provided"
    if t.nil:
        return False, "TAF is NIL"
    if t.cancelled:
        return False, "TAF is cancelled (CNL)"
    if t.has_errors:
        return False, "TAF contains parse errors: " + "; ".join(str(m) for m in t.messages if m.level == "ERROR")
    if not t.valid_from or not t.valid_to:
        return False, "TAF validity period unknown"
    # operator policy (OPR-WX-001): a TAF is used within its own validity period - no separate age limit
    if t.issued_at and (t.age_hours(ctx.now) or 0) < -0.5:
        return False, "TAF issue time is in the future - check date/time"
    if t.valid_to < ctx.now:
        return False, f"TAF EXPIRED - validity ended {t.valid_to:%d %b %H:%MZ}"
    return True, f"TAF valid {t.valid_from:%d/%H%MZ}-{t.valid_to:%d/%H%MZ}"


def _forecast_periods(ctx: AirportContext) -> tuple[list[ForecastPeriod], list[str]]:
    problems: list[str] = []
    if not ctx.has_window or ctx.taf is None:
        return [], problems
    assert ctx.window_start and ctx.window_end
    t = ctx.taf
    if t.valid_from and t.valid_to and (t.valid_from > ctx.window_start or t.valid_to < ctx.window_end):
        problems.append(f"TAF validity {t.valid_from:%d/%H%MZ}-{t.valid_to:%d/%H%MZ} does not fully cover the "
                        f"assessed period {ctx.window_text}")
    return t.periods_overlapping(ctx.window_start, ctx.window_end), problems


# ---------------------------------------------------------------- OM-A 10.1.7.4 TAF application


def _taf_row_key(ctx: AirportContext) -> str:
    if ctx.role == AirportRole.DESTINATION:
        return "DESTINATION"
    if ctx.role == AirportRole.EDTO_ALTERNATE:
        return "EDTO_ALTERNATE"
    return "ALTERNATE"  # take-off / destination / en-route alternates; departure applied conservatively


def _taf_row(ctx: AirportContext) -> dict:
    row = ctx.rules.param(R_TAF, _taf_row_key(ctx))
    return row if isinstance(row, dict) else {}


def classify_temporary(cond: Optional[ForecastConditions], transient_codes: set[str]) -> tuple[str, str]:
    """Classify a TEMPO/PROB group as 'transient' (showery/short-lived) or 'persistent'."""
    if cond is None or not cond.weather:
        return "persistent", "no weather phenomenon given - treated as persistent (conservative)"
    persistent = transient = False
    for w in cond.weather:
        if w.descriptor in transient_codes or any(p in transient_codes for p in w.phenomena):
            transient = True
            continue
        if any(p in PERSISTENT_CODES for p in w.phenomena) or any(p in PRECIP_CODES for p in w.phenomena):
            persistent = True
    if persistent:
        return "persistent", "persistent phenomena (haze/mist/fog/dust/continuous precipitation)"
    if transient:
        return "transient", "transient / showery phenomena"
    return "persistent", "phenomena not classified - treated as persistent (conservative)"


def temporary_policy(ctx: AirportContext, p: ForecastPeriod) -> tuple[str, str]:
    """Return (policy, explanation) for a temporary period per OM-A 10.1.7.4."""
    row = _taf_row(ctx)
    codes = set(ctx.rules.param(R_TAF, "transient_codes", ["SH", "TS"]) or [])
    if not row:
        return "APPLICABLE", "OM-A TAF application rule not configured - applied conservatively"
    if p.kind == "PROB TEMPO":
        return row.get("prob_tempo", "APPLICABLE"), "PROB + TEMPO"
    cls, why = classify_temporary(p.change_conditions, codes)
    return row.get(f"tempo_{cls}", "APPLICABLE"), f"{p.source_label} {cls} ({why})"


def _policy_status(policy: str) -> tuple[Optional[Status], str]:
    if policy == "APPLICABLE":
        return Status.INVALID, "applicable"
    if policy == "MAY_DISREGARD_NOTE1":
        return Status.CONDITIONAL, DUAL_APPROVAL + " " + NOTE1
    if policy == "MAY_DISREGARD":
        return Status.CONDITIONAL, DUAL_APPROVAL
    if policy == "NOT_APPLICABLE":
        return None, "not required to be taken into account (OM-A 10.1.7.4)"
    return Status.INVALID, f"unknown policy '{policy}' - applied conservatively"


# =========================================================================== checks


def check_airport_data(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.DATA, Status.VALID, rule_refs=["SYS-001"])
    a = ctx.airport
    if a is None or a.reference_stub:
        r.status = Status.UNKNOWN
        r.reasons.append(f"{ctx.icao} is not in the airport database - airport-specific checks cannot be made"
                         + (" (it appears on an authorised airports list)." if a else "."))
        r.missing_info.append(f"{ctx.icao}: runways, approach minima, hours and RFF - enter with 'Runways & minima…'.")
        return r
    r.details.append(f"{a.icao} {a.name} ({a.country or 'country n/a'})"
                     + (f" - OM-A {a.region.title()} provisions apply" if a.region else ""))
    if a.is_demo:
        r.reasons.append("Airport record is FICTIONAL DEMONSTRATION DATA.")
    if a.data_source:
        r.details.append(f"Data source: {a.data_source}")
    if not a.runways:
        r.status = Status.UNKNOWN
        r.reasons.append("No runway data in the airport database.")
        r.missing_info.append(f"{a.icao}: runway data - enter with 'Runways & minima…'.")
    if ctx.role.is_arrival and not a.approaches:
        r.status = Status.UNKNOWN
        r.reasons.append("No instrument approach data in the airport database.")
        r.missing_info.append(f"{a.icao}: approach minima from the Jeppesen charts - enter with 'Runways & minima…'.")
    if ctx.aircraft is None:
        r.status = Status.UNKNOWN
        r.reasons.append(f"Aircraft type '{ctx.flight.aircraft_type or '-'}' not in the aircraft database - "
                         "aircraft limitations cannot be evaluated.")
        r.missing_info.append(f"Aircraft type data for '{ctx.flight.aircraft_type or '(not entered)'}'.")
    if r.status == Status.VALID:
        r.reasons.append("Airport and aircraft reference data present.")
    return r


def _parse_hours(text: str) -> Optional[tuple[int, int]]:
    t = text.strip().upper().replace(" ", "")
    if t == "H24":
        return 0, 1440
    if len(t) == 9 and t[4] == "-" and t[:4].isdigit() and t[5:].isdigit():
        return int(t[:2]) * 60 + int(t[2:4]), int(t[5:7]) * 60 + int(t[7:9])
    return None


def _window_within_hours(start: datetime, end: datetime, hours: tuple[int, int]) -> bool:
    a, b = hours
    if (a, b) == (0, 1440):
        return True
    t = start
    while t <= end:
        minute = t.hour * 60 + t.minute
        inside = a <= minute < b if a < b else (minute >= a or minute < b)
        if not inside:
            return False
        t += timedelta(minutes=5)
    return True


def check_availability(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.AVAILABILITY, Status.VALID, rule_refs=["DEMO-HRS-001", "SYS-001"])
    ctx.rules.get("DEMO-HRS-001")
    eff = ctx.notam_effects
    statuses = []
    if eff:
        for n in eff.aerodrome_closed:
            statuses.append(Status.INVALID)
            r.reasons.append(f"Aerodrome CLOSED during the assessed period per NOTAM {n.notam_id}.")
        for n in eff.aerodrome_possibly_closed:
            statuses.append(Status.CONDITIONAL)
            r.reasons.append(f"Aerodrome closure NOTAM {n.notam_id} may be in force - verify.")
        for n in eff.hours_notams:
            statuses.append(Status.CONDITIONAL)
            r.reasons.append(f"Operating hours changed by NOTAM {n.notam_id}: {n.text[:120]} - verify.")
    if ctx.airport is None:
        statuses.append(Status.UNKNOWN)
        r.reasons.append("Operating hours unknown (airport not in database).")
    elif not ctx.has_window:
        statuses.append(Status.UNKNOWN)
        r.reasons.append("Assessment period unknown - operating hours cannot be checked.")
    else:
        hours_txt = ctx.airport.operating_hours
        hours = _parse_hours(hours_txt) if hours_txt else None
        if not hours_txt:
            statuses.append(Status.UNKNOWN)
            r.reasons.append("Operating hours not recorded in the airport database.")
            r.missing_info.append(f"Operating hours for {ctx.icao}.")
        elif hours is None:
            statuses.append(Status.UNKNOWN)
            r.reasons.append(f"Operating hours '{hours_txt}' not machine-interpretable (use H24 or HHMM-HHMM UTC).")
        else:
            assert ctx.window_start and ctx.window_end
            if _window_within_hours(ctx.window_start, ctx.window_end, hours):
                statuses.append(Status.VALID)
                r.details.append(f"Operating hours {hours_txt} cover the period {ctx.window_text}.")
            else:
                statuses.append(Status.INVALID)
                r.reasons.append(f"Assessed period {ctx.window_text} is outside operating hours {hours_txt}.")
    r.status = combine_status(statuses)
    if r.status == Status.VALID:
        r.reasons.append("Airport open during the assessed period (database hours; no closure NOTAM).")
    return r


REFERENCE_NOTE = ("Runway data from the OurAirports reference list (NOT VERIFIED; operator 2026-12-05) - check "
                  "heading, length and width against the chart.")


def check_runways(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.RUNWAY, Status.VALID, rule_refs=["DEMO-RWY-001", "SYS-001"])
    ctx.rules.get("DEMO-RWY-001")
    a, ac, eff = ctx.airport, ctx.aircraft, ctx.notam_effects
    if a is None or not a.runways:
        r.status = Status.UNKNOWN
        r.reasons.append("No runway data available.")
        return r
    arrival = ctx.role.is_arrival
    usable, uncertain = [], []
    for rw in a.runways:
        row = {"runway": rw.designator, "length_m": rw.length_m, "width_m": rw.width_m,
               "tora_m": rw.tora_m, "lda_m": rw.lda_m, "heading_true": rw.true_heading_deg,
               "status": "", "remarks": []}
        status = Status.VALID
        if eff and rw.designator in eff.closed_runways:
            row["remarks"].append("CLOSED (NOTAM " + ", ".join(n.notam_id for n in eff.closed_runways[rw.designator]) + ")")
            status = Status.INVALID
        elif eff and rw.designator in eff.possibly_closed_runways:
            row["remarks"].append("possibly closed (NOTAM " +
                                  ", ".join(n.notam_id for n in eff.possibly_closed_runways[rw.designator]) + ")")
            status = Status.CONDITIONAL
        dist = (rw.lda_m or rw.length_m) if arrival else (rw.tora_m or rw.length_m)
        dist_name = "LDA" if arrival else "TORA"
        if status != Status.INVALID:
            if ac is not None and ac.min_runway_length_m is not None and dist is not None \
                    and dist < ac.min_runway_length_m:
                row["remarks"].append(f"{dist_name} {dist} m < aircraft-type minimum {ac.min_runway_length_m} m")
                status = Status.INVALID
            if ac is not None and ac.min_runway_width_m and rw.width_m and rw.width_m < ac.min_runway_width_m:
                row["remarks"].append(f"width {rw.width_m} m < required {ac.min_runway_width_m} m")
                status = Status.INVALID
            if dist is None:
                row["remarks"].append(f"{dist_name} unknown")
                status = combine_status([status, Status.UNKNOWN])
        row["status"] = status.value
        ctx.runway_rows.append(row)
        if status == Status.VALID:
            usable.append(rw)
        elif status in (Status.CONDITIONAL, Status.UNKNOWN):
            uncertain.append((rw, status))

    ctx.usable_runways = usable + [rw for rw, _ in uncertain]
    for row in ctx.runway_rows:
        if row["remarks"]:
            r.details.append(f"RWY {row['runway']}: {row['status']} - " + "; ".join(row["remarks"]))
    if usable:
        r.status = Status.CONDITIONAL
        r.reasons.append("Runway(s) available: " + ", ".join(x.designator for x in usable) + ".")
        r.reasons.append("Take-off / landing performance (FLYSMART, OM-A 10.1.4.4) is not calculated by this "
                         "application - verify.")
    elif uncertain:
        r.status = combine_status([s for _, s in uncertain] + [Status.CONDITIONAL])
        r.reasons.append("No runway confirmed available; uncertain: " +
                         ", ".join(f"{x.designator} ({s.value})" for x, s in uncertain))
    else:
        r.status = Status.INVALID
        r.reasons.append("No usable runway (closed or below aircraft-type dimensions).")
    if any(rw.is_reference for rw in a.runways):
        r.reasons.append(REFERENCE_NOTE)
    return r


# ---------------------------------------------------------------- wind


def _crosswind_limit(ctx: AirportContext, rwycc: str) -> tuple[Optional[float], str]:
    """Crosswind limit (kt) for the phase, RWYCC and aircraft, plus its source."""
    ac = ctx.aircraft
    phase = "takeoff" if ctx.role == AirportRole.DEPARTURE else "landing"
    limit: Optional[float] = None
    src = ""
    table = ctx.rules.param(R_XWIND, ac.oma_family) if ac and ac.oma_family else None
    if isinstance(table, dict) and phase in table:
        limit = table[phase].get(rwycc)
        src = f"OM-A 10.3.18.3.4.4 {ac.oma_family} {phase} RWYCC {rwycc}"  # type: ignore[union-attr]
    elif ac and ac.max_crosswind_kt is not None:
        limit, src = ac.max_crosswind_kt, f"aircraft database ({'DEMO' if ac.is_demo else ac.data_source})"
    if limit is not None and ctx.flight.commander_inexperienced:
        cap = ctx.rules.param(R_INEXP, "max_crosswind_kt", 25)
        if isinstance(cap, bool) or not isinstance(cap, (int, float)) or cap != cap:
            # the cap is in the rule but is not a number (empty / text): the limit for this captain is unknown.
            # It was skipped before, so the higher aircraft limit applied (security test 2026-11-23).
            return None, (f"Inexperienced captain: crosswind limit (rule {R_INEXP}, max_crosswind_kt) is not a "
                          "number - crosswind limit unknown.")
        refs = "OM-A 10.1.5.2.10"
        # 10.3.18.3.4.4 remark 4 (older packs lack it: then 10.1.5.2.10 alone)
        cap2 = ctx.rules.param(R_XWIND, "inexperienced_captain_max_kt")
        if cap2 is not None:
            if isinstance(cap2, bool) or not isinstance(cap2, (int, float)) or cap2 != cap2:
                return None, (f"Inexperienced captain: crosswind limit (rule {R_XWIND}, inexperienced_captain_max_kt) "
                              "is not a number - crosswind limit unknown.")
            cap = min(cap, cap2)
            refs += " / 10.3.18.3.4.4 remark 4"
        if cap < limit:
            limit, src = float(cap), src + f"; inexperienced captain max {cap:g} kt ({refs})"
    return limit, src


def _fo_limit(ctx: AirportContext, rwycc: str) -> tuple[bool, Optional[float]]:
    """F/O crosswind limit from the 10.3.18.3.4.4 F/O column: (known, limit kt; None = not authorised)."""
    ac = ctx.aircraft
    tab = ctx.rules.param(R_XWIND, "fo")
    if not (isinstance(tab, dict) and ac and ac.oma_family):
        return False, None
    phase = "takeoff" if ctx.role == AirportRole.DEPARTURE else "landing"
    col = (tab.get(ac.oma_family) or {}).get(phase)
    if not isinstance(col, dict) or rwycc not in col:
        return False, None
    v = col[rwycc]
    if v is None:
        return True, None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False, None
    return True, float(v)


def _snowtam_vs_table(ctx: AirportContext, r: CheckResult, runways) -> None:
    """SNOWTAM condition / depth per third vs the OM-A surface condition table (operator 2026-12-22, advice only:
    the reported RWYCC stays in use and the status is not changed)."""
    from .runway_condition import cross_check, table_rows
    raw = ctx.rules.param(R_XWIND, "surface_conditions")
    if not raw:
        return  # older pack without the table rows: no cross-check
    rows, problems = table_rows(raw)
    for p in problems:
        r.details.append(f"Rule {R_XWIND}: {p}.")
    oat = ctx.metar.temperature_c if ctx.metar is not None else None
    seen: set[str] = set()
    for rw in runways:
        rep = ctx.reported_rwycc.get(rw.designator)
        if not rep or "thirds" not in rep or rep["runway"] in seen:
            continue
        seen.add(rep["runway"])
        for f in cross_check(rep["thirds"], rep.get("condition") or [], rep.get("depth") or [], rows, oat):
            what = f"{f.condition.lower()}" + (f" {f.depth:g} mm" if f.depth is not None else "")
            head = f"SNOWTAM RWY {rep['runway']} {f.third}: {what}"
            if f.table is None:
                r.reasons.append(f"{head} (reported RWYCC {f.reported}) - {f.note}; verify the RWYCC with the "
                                 "airport (OM-A 10.3.18.3.4.4).")
                continue
            lim, _ = _crosswind_limit(ctx, str(f.table))
            lim_txt = f"crosswind limit {lim:.0f} kt" if lim is not None else "operation not authorised"
            r.reasons.append(f"{head} = RWYCC {f.table} in the OM-A table ({f.rows[0].text()}), the SNOWTAM reports "
                             f"{f.reported} - at RWYCC {f.table}: {lim_txt}"
                             + (f" ({f.note})" if f.note else "")
                             + ". Verify the runway condition with the airport (advice; the reported RWYCC is used).")


def _gust_windshear(ctx: AirportContext, winds, max_gust: float) -> list[str]:
    """Remark 6: gusts above max_gust kt or windshear expected in the assessed period (METAR + TAF)."""
    out: list[str] = []
    gusts = sorted({(w.gust_kt, label) for w, label, pol in winds if w.gust_kt is not None and w.gust_kt > max_gust})
    if gusts:
        out.append("gust " + ", ".join(f"{g} kt ({lab})" for g, lab in gusts))
    ws: list[str] = []
    if _metar_applicable(ctx) and ctx.metar:
        ws += [g for g in ctx.metar.other_groups if g.startswith("WS")]
    if ctx.taf and ctx.has_window:
        periods, _ = _forecast_periods(ctx)
        for p in periods:
            for c in (p.conditions, p.change_conditions):
                if c is not None:
                    ws += list(getattr(c, "wind_shear", []) or [])
    if ws:
        out.append("windshear " + ", ".join(sorted(set(ws))))
    return out


def _envelope_xw(env: dict, tw: float, rid: str = "FCOM") -> float:
    """Allowed take-off crosswind for a tailwind component (linear between the envelope corner points)."""
    x0, x1, tmax = (need(rid, env, k, where="takeoff_engine_envelope") for k in
                    ("crosswind_no_tailwind_kt", "crosswind_at_max_tailwind_kt", "max_tailwind_kt"))
    if tw <= 0:
        return float(x0)
    if tw > tmax:
        return -1.0  # outside the envelope (tailwind limit exceeded)
    return x0 - (x0 - x1) * tw / tmax


def fcom_rule_id(ac) -> str:
    return f"FCOM-{ac.oma_family}-LIM-01" if ac is not None and ac.oma_family else ""


def _tailwind_limit(ctx: AirportContext, r: CheckResult) -> tuple[Optional[float], str]:
    """Base tailwind limit for the phase: FCOM per registration, else OM-A rule value, else aircraft DB."""
    ac = ctx.aircraft
    assert ac is not None
    phase = "takeoff" if ctx.role == AirportRole.DEPARTURE else "landing"
    rid = fcom_rule_id(ac)
    if rid and rid in ctx.rules:
        table = ctx.rules.param(rid, f"{phase}_tailwind_kt") or {}
        if table:
            r.rule_refs.append(rid)
            reg = ctx.flight.registration.strip().upper()
            if reg in table:
                msn = (ctx.rules.param(rid, "msn") or {}).get(reg, "?")
                return float(need(rid, table, reg, where=f"{phase}_tailwind_kt")), \
                    f"FCOM LIM-AG-OPS {phase}, {reg} MSN {msn}"
            for k in table:  # fleet minimum: every registration's value is needed
                need(rid, table, k, where=f"{phase}_tailwind_kt")
            low = min(table.values())
            r.details.append(f"Registration {'not entered' if not reg else reg + ' not in FCOM allocation table'}: "
                             f"most restrictive {ac.oma_family} fleet {phase} tailwind {low} kt applied.")
            return float(low), f"FCOM LIM-AG-OPS {phase}, fleet minimum"
    v = ctx.rules.param(R_TW, ac.oma_family) if ac.oma_family else None
    if v is not None:
        return float(v), f"rule {R_TW}"
    if ac.max_tailwind_kt is not None:
        return ac.max_tailwind_kt, "aircraft database"
    return None, ""


def _wind_sources(ctx: AirportContext) -> tuple[list[tuple[Wind, str, str]], list[str]]:
    """List of (wind, label, policy) for the assessed period + problems.

    policy: APPLICABLE / MAY_DISREGARD / MAY_DISREGARD_NOTE1 (temporary per OM-A 10.1.7.4)."""
    out: list[tuple[Wind, str, str]] = []
    problems: list[str] = []
    if _metar_applicable(ctx):
        fresh, msg = _metar_fresh(ctx)
        if fresh and ctx.metar and ctx.metar.wind and ctx.metar.wind.speed_kt is not None:
            out.append((ctx.metar.wind, "METAR", "APPLICABLE"))
        elif not fresh:
            problems.append(msg)
    usable, msg = _taf_usable(ctx)
    if usable:
        periods, cov = _forecast_periods(ctx)
        problems.extend(cov)
        for p in periods:
            w = p.conditions.wind
            if w is None or w.speed_kt is None:
                if not p.is_temporary:
                    problems.append(f"TAF {p.source_label} period has no wind")
                continue
            if p.is_temporary:
                if p.change_conditions is None or p.change_conditions.wind is None:
                    continue  # temporary group does not change the wind
                policy, _ = temporary_policy(ctx, p)
                if policy == "NOT_APPLICABLE":
                    continue
                out.append((w, f"TAF {p.source_label}", policy))
            else:
                out.append((w, f"TAF {p.source_label}", "APPLICABLE"))
    else:
        problems.append(msg)
    return out, problems


def check_wind(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.WIND, Status.VALID, rule_refs=[R_XWIND, R_TAF, "SYS-001"])
    ac = ctx.aircraft
    row = _taf_row(ctx)
    include_gusts = bool(row.get("gusts", True)) if row else True
    if ctx.role == AirportRole.DEPARTURE:
        include_gusts = True  # crosswind table values are 'gust included'
    if ctx.airport and ctx.airport.region and ctx.role.is_alternate:
        include_gusts = True  # USA/Canada alternates: wind including gusts (10.1.7.4 box)
    if region_rules.value(ctx.rules, ctx.airport.region if ctx.airport else "", "gusts_always"):
        include_gusts = True  # USA / Canada operator sheet (OPR-USCAN-001): gusts always apply, every role
        r.rule_refs.append(region_rules.R_USCAN)
    precip = _precipitation_in_window(ctx)
    frozen = {w for w in precip if any(c in w for c in FROZEN_CODES) or w.startswith("FZ")}
    rwycc = "5" if precip else "6"
    limit, src = _crosswind_limit(ctx, rwycc)
    if ac is None or limit is None:
        r.status = Status.UNKNOWN
        r.reasons.append(src if ac is not None and limit is None and src.startswith("Inexperienced")
                         else "Crosswind limit for the aircraft type unknown.")
        r.missing_info.append("Crosswind limits for the aircraft type.")
        return r
    if not ctx.usable_runways:
        r.status = Status.UNKNOWN
        r.reasons.append("No usable runway to evaluate.")
        ctx.wind_ok_runways = []
        return r
    headings: dict[str, float] = {}
    approx: list[str] = []
    for rw in ctx.usable_runways:
        if rw.true_heading_deg is not None:
            headings[rw.designator] = rw.true_heading_deg
        elif re.match(r"^\d{2}", rw.designator):
            headings[rw.designator] = float(int(rw.designator[:2]) * 10)
            approx.append(rw.designator)
    runways = [rw for rw in ctx.usable_runways if rw.designator in headings]
    if not runways:
        r.status = Status.UNKNOWN
        r.reasons.append("Runway headings unknown - wind components cannot be computed.")
        return r
    if approx:
        r.details.append(f"True heading not entered for RWY {', '.join(approx)}: runway number x 10 used "
                         "(magnetic, approximate).")
    winds, problems = _wind_sources(ctx)
    for p in problems:
        r.details.append(p)
    if not any(pol == "APPLICABLE" for _, _, pol in winds):
        r.status = Status.UNKNOWN
        r.reasons.append("No usable wind information for the assessed period.")
        r.missing_info.append(f"Valid METAR/TAF covering {ctx.window_text} at {ctx.icao}.")
        return r

    # tailwind: OM-A rule value (base value to be entered by the operator) else aircraft database
    ctx.rules.get(R_TW)
    tw_base, tw_src = _tailwind_limit(ctx, r)
    short_m = ctx.rules.param(R_TW, "short_runway_m", 2000) or 2000
    short_red = ctx.rules.param(R_TW, "short_runway_reduction_kt", 5) or 5
    # narrow runways (10.3.18.3.4.5)
    nr = ctx.rules.get(R_NARROW)
    pn = lambda k, d: (need(R_NARROW, nr.parameters, k, d) if nr else d)  # noqa: E731
    min_w = (pn("min_width_m", {}) or {}).get(ac.oma_family) if ac.oma_family else None
    max_ws = ctx.rules.param(R_WPOL, "max_windspeed_kt", 65)
    env = None
    if ctx.role == AirportRole.DEPARTURE and fcom_rule_id(ac) in ctx.rules:
        env = ctx.rules.param(fcom_rule_id(ac), "takeoff_engine_envelope")
        if env:
            r.rule_refs.append(fcom_rule_id(ac))
            r.details.append(f"FCOM engine take-off crosswind envelope: {env['crosswind_no_tailwind_kt']} kt (no "
                             f"tailwind) to {env['crosswind_at_max_tailwind_kt']} kt at {env['max_tailwind_kt']} kt "
                             "tailwind (worst crosswind and worst tailwind combined - conservative).")
    statuses: list[Status] = []
    ok_runways: list[str] = []
    fo_exceeded: list[str] = []
    r.details.append(f"Crosswind limit {limit:.0f} kt ({src}); gusts "
                     f"{'included' if include_gusts else 'disregarded (OM-A 10.1.7.4 destination)'}; tailwind "
                     + (f"limit {tw_base:.0f} kt ({tw_src})" if tw_base is not None
                        else "limit NOT CONFIGURED (aircraft limitation not available - enter it in rule "
                             f"{R_TW})"))
    # company maximum windspeed incl. gusts (10.3.18.1.8)
    peak = max(max(w.speed_kt or 0, w.gust_kt or 0) for w, _, pol in winds if pol == "APPLICABLE")
    if max_ws is not None and peak > max_ws:
        r.status = Status.INVALID
        r.rule_refs.append(R_WPOL)
        r.reasons.append(f"Wind {peak} kt (incl. gusts) exceeds the company maximum windspeed {max_ws} kt "
                         "(OM-A 10.3.18.1.8).")
        ctx.wind_ok_runways = []
        return r
    for rw in runways:
        hdg = headings[rw.designator]
        rw_limit = limit
        rw_notes: list[str] = []
        rep = ctx.reported_rwycc.get(rw.designator)
        reported_used = False
        if rep is not None:
            # reported runway condition (SNOWTAM / dispatcher, operator 2026-12-14): used only when it is lower
            # than the code assumed from the weather - never to raise a limit
            if rep["rwycc"] < int(rwycc):
                rl, rsrc = _crosswind_limit(ctx, str(rep["rwycc"]))
                tab = ctx.rules.param(R_XWIND, ac.oma_family) if ac.oma_family else None
                phase = "takeoff" if ctx.role == AirportRole.DEPARTURE else "landing"
                listed = isinstance(tab, dict) and str(rep["rwycc"]) in (tab.get(phase) or {})
                if rl is None and listed:
                    statuses.append(Status.INVALID)
                    r.details.append(f"RWY {rw.designator}: reported RWYCC {rep['codes']} ({rep['source']}) - "
                                     f"operation not authorised at RWYCC {rep['rwycc']} ({rsrc}) - not usable.")
                    continue
                if rl is None:
                    statuses.append(Status.UNKNOWN)
                    r.details.append(f"RWY {rw.designator}: reported RWYCC {rep['codes']} ({rep['source']}) - "
                                     "crosswind limit for this code unknown.")
                    continue
                rw_limit = rl
                reported_used = True
                rw_notes.append(f"reported RWYCC {rep['codes']} ({rep['source']}): XW limit {rl:.0f} kt ({rsrc})")
            else:
                rw_notes.append(f"reported RWYCC {rep['codes']} ({rep['source']}) - not lower than RWYCC {rwycc} "
                                "assumed from the weather; not used")
        if rw.width_m is not None and ac.oma_family:
            if min_w and rw.width_m < min_w:
                statuses.append(Status.INVALID)
                r.details.append(f"RWY {rw.designator}: width {rw.width_m} m below {ac.oma_family} minimum {min_w} m "
                                 "(OM-A 10.3.18.3.4.5) - not usable.")
                continue
            if rw.width_m < pn("narrow_min_m", 30):
                statuses.append(Status.INVALID)
                r.details.append(f"RWY {rw.designator}: width {rw.width_m} m below {pn('narrow_min_m', 30)} m - "
                                 "not usable.")
                continue
            if rw.width_m < pn("narrow_below_m", 45):
                if ctx.flight.captain_narrow_runway_trained:
                    nl = pn("trained_wet_kt", 20) if precip else pn("trained_dry_kt", 25)
                    why = "narrow-runway trained captain, " + ("wet" if precip else "dry")
                else:
                    nl = pn("untrained_kt", 15)
                    why = "captain without narrow-runway simulator training"
                if nl < rw_limit:
                    rw_limit = float(nl)
                rw_notes.append(f"narrow runway {rw.width_m} m: XW limit {rw_limit:.0f} kt ({why}, OM-A 10.3.18.3.4.5)")
        rw_tw = tw_base
        if rw_tw is not None and rw.length_m is not None and rw.length_m < short_m:
            rw_tw = rw_tw - short_red
            rw_notes.append(f"short runway {rw.length_m} m: tailwind limit -{short_red} kt = {rw_tw:.0f} kt")
        worst = {"APPLICABLE": [0.0, 0.0], "TEMP": [0.0, 0.0]}
        temp_policy = None
        notes = set()
        for wind, label, pol in winds:
            xw, tw, note = worst_components(wind, hdg, include_gusts)
            if note:
                notes.add(f"{label}: {note}")
            key = "APPLICABLE" if pol == "APPLICABLE" else "TEMP"
            if key == "TEMP":
                temp_policy = pol
            worst[key][0] = max(worst[key][0], xw)
            worst[key][1] = max(worst[key][1], tw)
        ctx.runway_wind[rw.designator] = (worst["APPLICABLE"][0], worst["APPLICABLE"][1])
        ctx.flags.setdefault("runway_headwind", {})[rw.designator] = max(
            (worst_headwind(w, hdg, include_gusts) for w, _, pol in winds if pol == "APPLICABLE"), default=0.0)
        xw_ok = worst["APPLICABLE"][0] <= rw_limit
        tw_ok = None if rw_tw is None else worst["APPLICABLE"][1] <= rw_tw
        t_xw_ok = worst["TEMP"][0] <= rw_limit
        t_tw_ok = True if rw_tw is None else worst["TEMP"][1] <= rw_tw
        if env and ctx.role == AirportRole.DEPARTURE:
            for key in ("APPLICABLE", "TEMP"):
                xw_e, tw_e = worst[key]
                allowed = _envelope_xw(env, tw_e, fcom_rule_id(ac))
                if xw_e > allowed:
                    rw_notes.append(f"{'temporary ' if key == 'TEMP' else ''}XW {xw_e:.0f} kt with TW {tw_e:.0f} kt "
                                    f"exceeds the FCOM engine take-off envelope ({allowed:.0f} kt)")
                    if key == "APPLICABLE":
                        xw_ok = False
                    else:
                        t_xw_ok = False
        # Q35 (operator 2026-12-26): destination gusts 'may be disregarded' (10.1.7.4) - always shown to the
        # dispatcher; gusts above the limits are a CHECK item ('may be disregarded'), never a NO-GO
        g_xw = g_tw = 0.0
        if not include_gusts:
            for wind, _label, pol in winds:
                if pol == "APPLICABLE" and wind.gust_kt:
                    gx, gt, _n = worst_components(wind, hdg, True)
                    g_xw, g_tw = max(g_xw, gx), max(g_tw, gt)
        gust_over = (g_xw > rw_limit or (rw_tw is not None and g_tw > rw_tw)) if (g_xw or g_tw) else False
        notes.update(rw_notes)
        txt = (f"RWY {rw.designator}: XW {worst['APPLICABLE'][0]:.0f} kt / TW {worst['APPLICABLE'][1]:.0f} kt")
        if g_xw or g_tw:
            txt += f"; with gusts XW {g_xw:.0f} / TW {g_tw:.0f} kt"
        if temp_policy:
            txt += f"; temporary XW {worst['TEMP'][0]:.0f} / TW {worst['TEMP'][1]:.0f} kt"
        if notes:
            txt += " [" + "; ".join(sorted(notes)) + "]"
        if not xw_ok or tw_ok is False:
            rs = Status.INVALID
            txt += " - EXCEEDED"
        elif tw_ok is None:
            rs = Status.UNKNOWN
            txt += " - crosswind OK, tailwind not evaluated"
        elif not (t_xw_ok and t_tw_ok):
            rs = Status.CONDITIONAL
            txt += f" - temporary conditions exceed limits ({DUAL_APPROVAL})"
        else:
            rs = Status.VALID
            txt += " - OK"
        if gust_over and rs in (Status.VALID, Status.CONDITIONAL):
            rs = Status.CONDITIONAL
            txt += (" - gusts exceed the limits: may be disregarded at destination (OM-A 10.1.7.4; "
                    f"{DUAL_APPROVAL})")
        if reported_used and rs == Status.VALID:
            # a reported condition is an observation: it may change before the time of use
            rs = Status.CONDITIONAL
            txt += " (reported runway condition - verify the RWYCC at the time of use)"
        if xw_ok and tw_ok is not False:
            ok_runways.append(rw.designator)
            # F/O column (advice only): short / narrow runways are CM1 PF anyway (10.3.18.3.4.5)
            narrow = rw.width_m is not None and rw.width_m < pn("narrow_below_m", 45)
            short = rw.length_m is not None and rw.length_m < short_m
            if not (narrow or short):
                fo_cc = str(rep["rwycc"]) if reported_used else rwycc
                known, fo_lim = _fo_limit(ctx, fo_cc)
                xw_all = max(worst["APPLICABLE"][0], worst["TEMP"][0])
                if known and fo_lim is None:
                    fo_exceeded.append(f"RWY {rw.designator} (F/O not authorised at RWYCC {fo_cc})")
                elif known and xw_all > fo_lim:
                    fo_exceeded.append(f"RWY {rw.designator} (XW {xw_all:.0f} kt > F/O {fo_lim:.0f} kt, "
                                       f"RWYCC {fo_cc})")
        if rw.length_m is not None and rw.length_m < short_m and ac.oma_family:
            rs = combine_status([rs, Status.CONDITIONAL])
            txt += (f" (short runway: crosswind table valid for >= {short_m} m - verify; CM1 PF and performance "
                    "attention required, OM-A 10.3.18.3.4.5)")
        statuses.append(rs)
        r.details.append(txt)

    ctx.wind_ok_runways = ok_runways
    used_rep = sorted({v["runway"] + " " + v["codes"] for d, v in ctx.reported_rwycc.items()
                       if any(x.designator == d for x in runways) and v["rwycc"] < int(rwycc)})
    best = min(statuses, key=lambda s: {Status.VALID: 0, Status.CONDITIONAL: 1, Status.UNKNOWN: 2,
                                       Status.INVALID: 3}[s])
    r.status = best
    if best == Status.INVALID:
        r.reasons.append("Wind exceeds crosswind/tailwind limits on all usable runways.")
    elif best == Status.UNKNOWN:
        r.reasons.append(f"Crosswind within limits on RWY {', '.join(ok_runways)}; tailwind limit not configured - "
                         "runway wind suitability cannot be confirmed.")
        r.missing_info.append(f"Base tailwind limit for {ac.code} (aircraft limitation from the FCOM; enter in "
                              f"rule {R_TW}).")
    elif best == Status.CONDITIONAL:
        r.reasons.append(f"Wind within limits on RWY {', '.join(ok_runways)} subject to the conditions in the details.")
    else:
        r.reasons.append(f"Wind within limits on RWY {', '.join(ok_runways)}.")
    if used_rep:
        r.reasons.append("Reported runway condition used (lower than assumed from the weather): RWYCC "
                         + ", ".join(f"RWY {x}" for x in used_rep) + " - crosswind limits for these codes "
                         "(see details); verify the RWYCC at the time of use.")
    _snowtam_vs_table(ctx, r, runways)
    # crew advice from the 10.3.18.3.4.4 remarks - never changes the status (the dispatch limit is the captain's)
    if fo_exceeded:
        r.reasons.append("F/O crosswind limit exceeded on " + ", ".join(fo_exceeded) + ": the F/O may not be pilot "
                         "flying there - also an F/O during IOE (OM-A 10.3.18.3.4.4 F/O column, remark 3).")
    fo_gust = ctx.rules.param(R_XWIND, "fo_pf_max_gust_kt")
    if isinstance(fo_gust, (int, float)) and not isinstance(fo_gust, bool):
        found = _gust_windshear(ctx, winds, float(fo_gust))
        if found:
            txt = "; ".join(found)
            r.reasons.append(f"{txt[0].upper() + txt[1:]} expected: the F/O shall not act as PF (OM-A "
                             f"10.3.18.3.4.4 remark 6 - windshear or gust above {fo_gust:g} kt).")
    if approx and set(approx) & set(ok_runways) and r.status == Status.VALID:
        r.status = Status.CONDITIONAL
        r.reasons.append(f"Wind components for RWY {', '.join(sorted(set(approx) & set(ok_runways)))} use the runway "
                         "number as heading (true heading not entered) - verify if the wind is near a limit.")
    if precip:
        if r.status == Status.VALID:
            r.status = Status.CONDITIONAL
        lower = ""
        tab = ctx.rules.param(R_XWIND, ac.oma_family) if ac.oma_family else None
        if isinstance(tab, dict):
            ph = "takeoff" if ctx.role == AirportRole.DEPARTURE else "landing"
            lower = " (" + ", ".join(f"RWYCC {k}: {v if v is not None else 'not authorised'}"
                                     for k, v in tab[ph].items() if k in ("4", "3", "2", "1", "0")) + ")"
        r.reasons.append(f"Precipitation ({', '.join(sorted(precip))}) reported/forecast: limit evaluated for RWYCC 5 "
                         f"(wet/good). Verify the reported RWYCC - lower limits apply for RWYCC 4 and below{lower}."
                         + (" Frozen precipitation forecast - contaminated runway likely." if frozen else ""))
    if problems and r.status == Status.VALID:
        r.status = Status.CONDITIONAL
        r.reasons.append("Some wind data sources were not usable (see details).")
    if any(rw.is_reference for rw in runways):
        # headings not verified: a wind result based on them is never more than CONDITIONAL (SYS-001)
        if r.status == Status.VALID:
            r.status = Status.CONDITIONAL
        r.reasons.append(REFERENCE_NOTE)
    return r


def _precipitation_in_window(ctx: AirportContext) -> set[str]:
    found: set[str] = set()
    groups = []
    if _metar_applicable(ctx) and ctx.metar:
        groups.extend(ctx.metar.weather)
    if ctx.taf and ctx.has_window:
        periods, _ = _forecast_periods(ctx)
        for p in periods:
            if p.is_temporary and temporary_policy(ctx, p)[0] == "NOT_APPLICABLE":
                continue
            groups.extend(p.conditions.weather)
    for w in groups:
        if w.recent:
            continue
        if any(ph in PRECIP_CODES for ph in w.phenomena):
            found.add(w.raw)
    return found


# ---------------------------------------------------------------- approaches


def check_approaches(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.APPROACH, Status.VALID, rule_refs=["SYS-001"])
    a, eff = ctx.airport, ctx.notam_effects
    if a is None or not a.approaches:
        r.status = Status.UNKNOWN if ctx.role.is_arrival else Status.NOT_APPLICABLE
        r.reasons.append("No approach data available.")
        return r
    usable_rwys = {rw.designator for rw in ctx.usable_runways}
    rwy_state = {row["runway"]: Status(row["status"]) for row in ctx.runway_rows if row.get("status")}
    available, uncertain = [], []
    for ap in a.approaches:
        row = {"approach": ap.label, "runway": ap.runway, "type": ap.approach_type, "category": ap.category,
               "minimum_height_ft": ap.minimum_height_ft, "minimum_visibility_m": ap.minimum_visibility_m,
               "navaids": ", ".join(ap.required_navaids), "status": "", "remarks": []}
        st = Status.VALID
        if ap.category != "CIRCLING" and not a.runways:
            # published approach without runway data (e.g. Approach Minima Database only): availability not verified
            closed = eff and (ap.runway in eff.closed_runways or ap.runway in eff.possibly_closed_runways)
            st = Status.INVALID if eff and ap.runway in eff.closed_runways else Status.CONDITIONAL
            row["remarks"].append("runway closed by NOTAM" if st == Status.INVALID else
                                  "runway possibly closed by NOTAM" if closed else
                                  "runway data not entered - runway availability / dimensions not verified")
        elif ap.category != "CIRCLING" and ap.runway not in usable_rwys:
            st = Status.INVALID
            known = [rw.designator for rw in a.runways]
            if ap.runway not in known and all(rw.is_reference for rw in a.runways):
                # Only the reference list (NOT VERIFIED) contradicts the approach - it may be out of date (e.g. EINN
                # renumbered 06/24 -> 05/23, operator 2026-12-08). Not proven unusable: UNKNOWN, never VALID (SYS-001).
                st = Status.UNKNOWN
                row["remarks"].append(f"runway {ap.runway} is not in the reference runway list for {ctx.icao} "
                                      f"({', '.join(known)}; OurAirports, NOT VERIFIED - may be out of date, e.g. "
                                      "renumbered runways) - enter the airport's runways in the Airports database")
            elif ap.runway not in known:
                row["remarks"].append(f"runway {ap.runway} does not exist in the runway data for {ctx.icao} (runways: "
                                      f"{', '.join(known)}) - check the runway number of this approach")
            else:
                row["remarks"].append("runway not usable (see the runway check)")
        elif ap.category != "CIRCLING" and rwy_state.get(ap.runway) in (Status.CONDITIONAL, Status.UNKNOWN):
            # the approach is no more certain than its runway (e.g. LDA unknown) - audit 2026-11-20, SYS-001
            st = combine_status([st, rwy_state[ap.runway]])
            row["remarks"].append(f"runway {ap.runway} {rwy_state[ap.runway].value.lower()} (see the runway check)")
        if eff:
            is_ils = ap.approach_type.upper() in ("ILS", "LOC", "LLZ", "GLS")
            if is_ils and ap.runway in eff.ils_unserviceable:
                st = Status.INVALID
                row["remarks"].append("ILS U/S (NOTAM " + ", ".join(n.notam_id for n in eff.ils_unserviceable[ap.runway]) + ")")
            elif is_ils and (ap.runway in eff.ils_possibly_unserviceable or "*" in eff.ils_possibly_unserviceable):
                st = combine_status([st, Status.CONDITIONAL])
                ns = eff.ils_possibly_unserviceable.get(ap.runway) or eff.ils_possibly_unserviceable.get("*") or []
                row["remarks"].append("ILS possibly U/S (NOTAM " + ", ".join(n.notam_id for n in ns) +
                                      (", runway not stated" if ap.runway not in eff.ils_possibly_unserviceable
                                       else "") + ") - check")
            # glide path only: the ILS approach is lost, the LOC approach (its own chart entry) remains
            elif ap.category in ("CAT I", "CAT II", "CAT III") and is_ils and ap.runway in eff.gp_unserviceable:
                st = Status.INVALID
                row["remarks"].append("ILS U/S - glide path (NOTAM " +
                                      ", ".join(n.notam_id for n in eff.gp_unserviceable[ap.runway]) + ")")
            elif ap.category in ("CAT I", "CAT II", "CAT III") and is_ils and (
                    ap.runway in eff.gp_possibly_unserviceable or "*" in eff.gp_possibly_unserviceable):
                st = combine_status([st, Status.CONDITIONAL])
                row["remarks"].append("ILS glide path possibly U/S - check")
            for nav in ap.required_navaids:
                if nav in eff.navaids_unserviceable:
                    st = Status.INVALID
                    row["remarks"].append(f"navaid {nav} U/S (NOTAM " +
                                          ", ".join(n.notam_id for n in eff.navaids_unserviceable[nav]) + ")")
                elif nav in eff.navaids_possibly_unserviceable:
                    st = combine_status([st, Status.CONDITIONAL])
                    row["remarks"].append(f"navaid {nav} possibly U/S")
            for n in eff.approach_procedure_notams:
                if not n.runways or ap.runway in n.runways:
                    st = combine_status([st, Status.CONDITIONAL])
                    row["remarks"].append(f"procedure/minima NOTAM {n.notam_id} - review")
        if ap.minimum_height_ft is None or ap.minimum_visibility_m is None:
            st = combine_status([st, Status.UNKNOWN])
            row["remarks"].append("minima not recorded")
        lm = ctx.landing_minima.get(ap.label)
        if lm is not None:
            pens = [s.text for s in lm.steps if s.layer == "EQUIPMENT"]
            row["remarks"].extend(f"penalty: {p}" for p in pens)
            if lm.status != Status.VALID:
                st = combine_status([st, lm.status])
                row["remarks"].extend(lm.reasons)
        row["status"] = st.value
        ctx.approach_rows.append(row)
        if st == Status.VALID:
            available.append(ap)
        elif st in (Status.CONDITIONAL, Status.UNKNOWN):
            uncertain.append((ap, st))
        if row["remarks"]:
            r.details.append(f"{ap.label}: {st.value} - " + "; ".join(row["remarks"]))
    ctx.available_approaches = available + [ap for ap, s in uncertain if s == Status.CONDITIONAL]
    # for OM-A 10.1.7.4 note 1(b): separate runways, available by NOTAM, with an operational precision approach
    ok_rwys = {row["runway"] for row in ctx.runway_rows if row["status"] == Status.VALID.value}
    phys = {rw.designator: rw.physical_id for rw in a.runways}
    ctx.flags["precision_runways"] = sorted({phys.get(ap.runway, ap.runway) for ap in available
                                             if ap.category in ("CAT I", "CAT II", "CAT III") and ap.runway in ok_rwys})
    if not ctx.role.is_arrival:
        r.status = Status.NOT_APPLICABLE if available or uncertain else Status.UNKNOWN
        r.reasons.append("Approaches evaluated for the return-to-departure landing minima "
                         "(see Weather and take-off alternate requirement).")
        if available:
            r.reasons.append("Available: " + ", ".join(ap.label for ap in available) + ".")
        return r
    if available:
        r.status = Status.VALID
        r.reasons.append("Available approach(es): " + ", ".join(ap.label for ap in available) + ".")
        lost = [row["approach"] for row in ctx.approach_rows if row["status"] == Status.INVALID.value]
        if lost:
            r.reasons.append("Not available: " + ", ".join(lost) + ".")
    elif uncertain:
        r.status = combine_status([s for _, s in uncertain])
        r.reasons.append("No approach confirmed available; uncertain: " +
                         ", ".join(f"{ap.label} ({s.value})" for ap, s in uncertain))
    else:
        r.status = Status.INVALID
        why = [f"{row['approach']}: " + "; ".join(row["remarks"]) for row in ctx.approach_rows if row["remarks"]]
        r.reasons.append("No instrument approach available" + (" - " + " | ".join(why) if why else "") + ".")
    return r


# ---------------------------------------------------------------- weather vs minima


def _metar_rvr(ctx: AirportContext) -> Optional[int]:
    if not ctx.metar or not ctx.metar.rvr:
        return None
    rwys = set(ctx.wind_ok_runways or [rw.designator for rw in ctx.usable_runways])
    vals = [x.value_m for x in ctx.metar.rvr if x.value_m is not None and (not rwys or x.runway in rwys)]
    return min(vals) if vals else None


def _is_significant(raw: str, desc: str, phen: list[str], codes: set[str]) -> bool:
    if raw.startswith("VC") and "TS" not in raw:
        return False
    if desc in codes or any(p in codes for p in phen):
        return True
    return any(c in raw for c in codes if len(c) > 2)


def _effective_requirement(vis: Optional[int], rvr: Optional[int], opt: MinimaOption,
                           unknowns: list[str]) -> tuple[Optional[int], str, tuple[int, str]]:
    """(value, description, (required value, required label)). An option with an alternative RVR requirement
    (rvr_alt_m, e.g. '1/2 SM or RVR 1800 ft') uses it only when an RVR is reported, otherwise the visibility."""
    if opt.rvr_alt_m is not None and rvr is not None:
        return rvr, f"RVR {_fmt_vis(rvr)} (reported)", (opt.rvr_alt_m, f"RVR {opt.rvr_alt_m} m")
    value, name = _effective_visibility(vis, rvr, opt, unknowns)
    return value, name, (opt.vis_m, opt.vis_label)


def _effective_visibility(vis: Optional[int], rvr: Optional[int], opt: MinimaOption,
                          unknowns: list[str]) -> tuple[Optional[int], str]:
    """Value to compare with the option's visibility requirement - like with like:
    * VIS requirement: the (reported / forecast) visibility; an RVR is not used as a visibility.
    * RVR requirement: a reported RVR; otherwise the visibility converted per OM-A 10.1.5.2.8 if allowed.
    * legacy (unspecified) entries: reported RVR if available, else visibility (previous behaviour)."""
    if opt.vis_kind == "VIS":
        return vis, (f"visibility {_fmt_vis(vis)}" if vis is not None else "visibility")
    if opt.vis_kind == "RVR":
        if rvr is not None:
            return rvr, f"RVR {_fmt_vis(rvr)} (reported)"
        if vis is None:
            return None, "RVR"
        if opt.rvr_factor is None:
            unknowns.append(f"RVR minimum but only visibility {_fmt_vis(vis)} available - {opt.vis_note}")
            return None, "RVR"
        conv = int(vis * opt.rvr_factor)
        vis_txt = _fmt_vis(vis)
        return conv, f"visibility {vis_txt} = RVR {conv} m ({opt.vis_note})"
    if rvr is not None:
        return rvr, f"RVR {_fmt_vis(rvr)}"
    return vis, (f"vis {_fmt_vis(vis)}" if vis is not None else "visibility")


def _compare(reasons: list[str], details: list[str], label: str, vis: Optional[int], rvr: Optional[int],
             ceiling: tuple[Optional[int], bool], opt: MinimaOption, below_status: Optional[Status],
             policy_text: str, temporary: bool, raw: Optional[str]) -> Status:
    ceil, ceil_known = ceiling
    problems, unknowns = [], []
    eff_vis, vis_name, (req_v, req_label) = _effective_requirement(vis, rvr, opt, unknowns)
    if eff_vis is None:
        if not temporary and not unknowns:
            unknowns.append("visibility not available")
    elif eff_vis < req_v:
        problems.append(f"{vis_name} below required {req_label}")
    if opt.ceiling_ft:
        if not ceil_known:
            unknowns.append("ceiling height unknown")
        elif ceil is not None and ceil < opt.ceiling_ft:
            problems.append(f"ceiling {ceil} ft below required {opt.ceiling_ft} ft")
    if problems:
        if below_status is None:
            details.append(f"{label}: " + "; ".join(problems) + f" - {policy_text}.")
            return Status.VALID
        reasons.append(f"{label}: " + "; ".join(problems) + (f" [{raw}]" if raw else "") +
                       (f" - {policy_text}." if below_status != Status.INVALID or temporary else "."))
        return below_status
    if unknowns:
        reasons.append(f"{label}: " + "; ".join(unknowns) + ".")
        return Status.UNKNOWN
    details.append(f"{label}: {vis_name}, ceiling {'none' if ceil is None else str(ceil) + ' ft'} "
                   "- meets minima.")
    return Status.VALID


def _evaluate_option(ctx: AirportContext, opt: MinimaOption, periods: list[ForecastPeriod],
                     use_metar: bool) -> tuple[Status, list[str], list[str], bool, list[str]]:
    """Evaluate one minima option.

    Returns (status, reasons, details, prevailing_below, note1_groups) - note1_groups are temporary groups below
    minima that may only be disregarded 'on the condition of note 1' (OM-A 10.1.7.4)."""
    reasons: list[str] = []
    details: list[str] = []
    statuses: list[Status] = []
    prevailing_below = False
    note1: list[str] = []
    if use_metar and ctx.metar:
        s = _compare(reasons, details, "METAR (current)", ctx.metar.visibility_m, _metar_rvr(ctx), ctx.metar.ceiling,
                     opt, Status.INVALID, "", False, None)
        prevailing_below |= s == Status.INVALID
        statuses.append(s)
        trend = metar_trend_note(ctx)
        if trend:
            statuses.append(Status.CONDITIONAL)
            reasons.append(trend)
    for p in periods:
        label = f"TAF {p.source_label} {p.start:%d/%H%MZ}-{p.end:%d/%H%MZ}"
        if p.is_temporary:
            policy, why = temporary_policy(ctx, p)
            below, ptxt = _policy_status(policy)
            label += f" ({why})"
            s = _compare(reasons, details, label, p.conditions.visibility_m, None, p.conditions.ceiling,
                         opt, below, ptxt, True, p.source_raw)
            if policy == "MAY_DISREGARD_NOTE1" and s == Status.CONDITIONAL:
                note1.append(p.source_raw)
            statuses.append(s)
        else:
            s = _compare(reasons, details, label + " (prevailing)", p.conditions.visibility_m, None,
                         p.conditions.ceiling, opt, Status.INVALID, "", False, p.source_raw)
            prevailing_below |= s == Status.INVALID
            statuses.append(s)
    return (combine_status(statuses) if statuses else Status.UNKNOWN), reasons, details, prevailing_below, note1


_RANK = {Status.VALID: 0, Status.CONDITIONAL: 1, Status.UNKNOWN: 2, Status.INVALID: 3}


def check_weather(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.WEATHER, Status.VALID, rule_refs=[R_WXVAL, R_TAF, R_BELOW, "SYS-001"])
    ctx.rules.get(R_BELOW)
    statuses: list[Status] = []
    if ctx.role == AirportRole.DEPARTURE:
        r.status = Status.NOT_APPLICABLE
        r.rule_refs = [R_TOMIN]
        r.reasons.append("Departure: the only weather limitation is the take-off RVR - see 'Take-off minima' "
                         "(operator, 2026-11-16). No TAF-table application or return-landing minima.")
        return r
    if not ctx.has_window:
        r.status = Status.UNKNOWN
        r.reasons.append("Assessment period unknown (ETD/ETA missing).")
        ctx.flags["weather_status"] = Status.UNKNOWN
        return r
    r.details.append(f"Assessed period: {ctx.window_text}")
    r.details.extend(ctx.window_notes)
    if ctx.window_assumed:
        statuses.append(Status.CONDITIONAL)
        r.reasons.append("Assessment period is based on an assumption (see details) - enter the missing flight time.")
    r.details.append(f"TAF application: OM-A 10.1.7.4 row '{_taf_row_key(ctx)}'"
                     + (" (the table has no departure row - alternate row applied conservatively)"
                        if ctx.role == AirportRole.DEPARTURE else ""))

    mres = planning_options(ctx)
    r.rule_refs.extend(x for x in mres.rule_refs if x not in r.rule_refs)
    for x in mres.rule_refs:
        ctx.rules.get(x)
    forced = ctx.flags.get("forced_approach")
    if forced:  # approach chosen by the dispatcher: the planning minima must come from it
        chosen = [o for o in mres.options if forced in o.approaches]
        if not chosen:
            mres.problems.insert(0, f"Approach chosen by the dispatcher ({forced}) cannot be used for the planning "
                                    "minima - see the Approaches tab for the reason, or go back to automatic.")
        else:
            r.details.append(f"Approach chosen by the dispatcher: {forced}.")
        mres.options = chosen
    if not mres.options:
        statuses.append(Status.UNKNOWN)
        r.reasons.append(f"No planning minima could be determined ({mres.table}).")
        # say WHY: approaches dropped before the minima tables (runway, NOTAM, minima not recorded)
        for row in ctx.approach_rows:
            if row["status"] not in (Status.VALID.value, Status.CONDITIONAL.value) and row["remarks"]:
                r.reasons.append(f"{row['approach']} not used ({row['status']}): " + "; ".join(row["remarks"]) + ".")
        if not ctx.approach_rows:
            r.reasons.append("No approach entered for this airport.")
        r.reasons.extend(mres.problems)
        r.missing_info.append(f"Approach minima / categories for {ctx.icao} sufficient to apply {mres.table}.")
    else:
        r.details.extend(mres.problems)
        # planning minima are known without a forecast: export the lowest option now (replaced by the option
        # actually used once the forecast is compared)
        low = min(mres.options, key=lambda o: (o.ceiling_ft, o.vis_m))
        ctx.flags["planning_min"] = {"ceiling_ft": low.ceiling_ft, "vis_m": low.vis_m,
                                     "vis_kind": low.vis_kind or "VIS", "table": mres.table,
                                     "description": low.description, "approaches": list(low.approaches),
                                     "provisional": True}
        r.details.append(f"Planning minima ({mres.table}): {low.description}")

    sig_codes = set(ctx.rules.param("DEMO-WX-008", "codes", []) or [])
    chosen_opt = None  # minima option finally used (after the forecast comparison)

    # ---- METAR
    use_metar = False
    if ctx.metar is not None:
        fresh, msg = _metar_fresh(ctx)
        r.details.append(msg)
        if ctx.metar.has_errors:
            r.reasons.append("METAR has parse errors: " + "; ".join(str(m) for m in ctx.metar.messages
                                                                     if m.level == "ERROR"))
            fresh = False
        if ctx.metar.unparsed:
            r.reasons.append("METAR groups not interpreted: " + " ".join(ctx.metar.unparsed))
            statuses.append(Status.CONDITIONAL)
        if _metar_applicable(ctx):
            if not fresh and ctx.role == AirportRole.EDTO_ALTERNATE:
                # OM-A 10.5.1.7.2: EDTO alternates are declared on the forecast (TAF, SPECI, SIGMET)
                r.details.append("METAR not current - informational only; EDTO alternate assessed on the TAF "
                                 "(OM-A 10.5.1.7.2).")
            elif not fresh:
                statuses.append(Status.UNKNOWN)
                r.reasons.append(f"Current observation not usable: {msg}.")
            else:
                use_metar = True
        else:
            r.details.append("METAR is informational only (assessed period beyond the METAR applicability "
                             f"horizon or beyond the METAR validity, {R_WXVAL}).")
    elif _metar_applicable_time(ctx) and ctx.role != AirportRole.EDTO_ALTERNATE:
        statuses.append(Status.UNKNOWN)
        r.reasons.append("No METAR provided although the assessed period is near-term.")
        r.missing_info.append(f"Current METAR for {ctx.icao}.")

    # ---- TAF
    usable, msg = _taf_usable(ctx)
    periods: list[ForecastPeriod] = []
    if ctx.taf is not None and ctx.taf.unparsed:
        r.reasons.append("TAF groups not interpreted: " + " ".join(ctx.taf.unparsed))
        statuses.append(Status.CONDITIONAL)
    if not usable:
        statuses.append(Status.UNKNOWN)
        r.reasons.append(f"Forecast not usable: {msg}.")
        r.missing_info.append(f"Valid TAF for {ctx.icao} covering {ctx.window_text}.")
    else:
        periods, problems = _forecast_periods(ctx)
        for p in problems:
            statuses.append(Status.UNKNOWN)
            r.reasons.append(p + ".")
        if not periods:
            statuses.append(Status.UNKNOWN)
            r.reasons.append("No TAF period overlaps the assessed period.")

    no_met = ctx.metar is None and ctx.taf is None
    prevailing_below = False
    if mres.options and (periods or use_metar):
        evals = [(opt, *_evaluate_option(ctx, opt, periods, use_metar)) for opt in mres.options]
        evals.sort(key=lambda e: (_RANK[e[1]], e[0].ceiling_ft, e[0].vis_m))
        best = evals[0]
        statuses.append(best[1])
        prevailing_below = best[4]
        if best[5] and ctx.role == AirportRole.DESTINATION:
            ctx.flags["note1_groups"] = list(best[5])  # checked at flight level against the filed alternate(s)
        r.details = [d for d in r.details if not d.startswith("Planning minima (")]
        r.details.insert(0, f"Minima applied ({mres.table}): {best[0].description}")
        chosen_opt = best[0]
        ctx.flags["planning_min"] = {"ceiling_ft": best[0].ceiling_ft, "vis_m": best[0].vis_m,
                                     "vis_kind": best[0].vis_kind or "VIS", "table": mres.table,
                                     "description": best[0].description, "approaches": list(best[0].approaches)}
        r.reasons.extend(best[2])
        r.details.extend(best[3])
        # every planning option and its result ('What would make it valid', operator 2026-12-14) - the same
        # evaluation as above, nothing recalculated differently
        ctx.flags["option_results"] = [
            {"approaches": list(e[0].approaches), "description": e[0].description, "ceiling_ft": e[0].ceiling_ft,
             "vis_m": e[0].vis_m, "vis_kind": e[0].vis_kind or "VIS", "status": e[1].value,
             "reasons": list(e[2])[:3]} for e in evals]
        if len(evals) > 1:
            r.details.append("Other planning options: " + "; ".join(f"{e[0].description} -> {e[1].value}"
                                                                   for e in evals[1:4]))

    # significant weather (advisory - prevailing and METAR only; transient TEMPO not applicable per OM-A)
    sig = set()
    for p in periods:
        if p.is_temporary and temporary_policy(ctx, p)[0] == "NOT_APPLICABLE":
            for w in (p.change_conditions.weather if p.change_conditions else []):
                if _is_significant(w.raw, w.descriptor, w.phenomena, sig_codes):
                    r.details.append(f"{w.raw} in {p.source_label}: transient, not applicable per OM-A 10.1.7.4.")
            continue
        for w in p.conditions.weather:
            if _is_significant(w.raw, w.descriptor, w.phenomena, sig_codes):
                sig.add(f"{w.raw} ({p.source_label})")
    if use_metar and ctx.metar:
        for w in ctx.metar.weather:
            if _is_significant(w.raw, w.descriptor, w.phenomena, sig_codes):
                sig.add(f"{w.raw} (METAR)")
    if sig:
        statuses.append(Status.CONDITIONAL)
        r.rule_refs.append("DEMO-WX-008")
        ctx.rules.get("DEMO-WX-008")
        r.reasons.append("Significant weather: " + ", ".join(sorted(sig)) + " - review operational impact "
                         "(DEMO-WX-008 advisory).")
    ws = [g for p in periods for g in p.conditions.wind_shear]
    if ws:
        statuses.append(Status.CONDITIONAL)
        r.reasons.append("Wind shear forecast: " + ", ".join(ws))

    r.status = combine_status(statuses) if statuses else Status.UNKNOWN
    # company procedure 2026-11-24 section 4: forecast close to the FINAL minimum -> duty manager involvement
    # (not an addition to the minimum; checked only when the forecast meets it)
    if chosen_opt is not None and ctx.role != AirportRole.DEPARTURE and r.status in (Status.VALID,
                                                                                     Status.CONDITIONAL):
        items = manager_items(ctx, periods, chosen_opt)
        if items:
            r.status = combine_status([r.status, Status.CONDITIONAL])
            r.reasons.extend(items)
            r.rule_refs.append(R_MGR)
    ctx.flags["weather_status"] = r.status
    if chosen_opt is not None and usable and ctx.taf and ctx.taf.valid_from and ctx.taf.valid_to:
        # each TAF period over the whole TAF, compared with the minima used (Timeline, operator 2026-12-14) -
        # the same comparison as the check (_evaluate_option); display only
        tl = []
        for p in ctx.taf.periods_overlapping(ctx.taf.valid_from, ctx.taf.valid_to):
            try:
                st = _evaluate_option(ctx, chosen_opt, [p], False)[0]
            except Exception:  # display only: never break the check
                st = Status.UNKNOWN
            tl.append({"start": p.start.isoformat(), "end": p.end.isoformat(), "kind": p.kind or p.source_label,
                       "temporary": p.is_temporary, "raw": p.source_raw, "status": st.value})
        ctx.flags["taf_timeline"] = tl
    if periods:  # worst forecast in the assessed period (prevailing / including temporary groups)
        def worst(ps):
            vis = [p.conditions.visibility_m for p in ps if p.conditions.visibility_m is not None]
            ceil = [p.conditions.ceiling[0] for p in ps if p.conditions.ceiling[1] and p.conditions.ceiling[0]]
            return [min(vis) if vis else None, min(ceil) if ceil else None]
        ctx.flags["forecast_worst"] = {"prevailing": worst([p for p in periods if not p.is_temporary]),
                                       "all": worst(periods)}
    if ctx.role == AirportRole.DESTINATION:
        ctx.flags["closed"] = True if (prevailing_below or no_met) else (None if r.status == Status.UNKNOWN else False)
        if no_met:
            r.reasons.append("No meteorological information: destination considered CLOSED (OM-A 10.1.5.4.1).")
        elif prevailing_below:
            r.reasons.append("Forecast below planning minima at ETA: destination considered CLOSED (OM-A 10.1.5.4.1) "
                             "- two destination alternates and OCC Duty Manager authorisation required.")
    if ctx.role == AirportRole.DEPARTURE:
        ctx.flags["landing_minima_status"] = r.status
        if r.status == Status.INVALID:
            r.status = Status.CONDITIONAL
            r.reasons.insert(0, "Departure forecast below the landing minima for a return: a TAKE-OFF ALTERNATE is "
                                "required (OM-A 10.1.5.1.1).")
        elif r.status == Status.VALID:
            r.reasons.insert(0, "Departure forecast at or above landing minima - return possible; take-off "
                                "alternate not required by weather (OM-A 10.1.5.1.1).")
    elif r.status == Status.VALID:
        r.reasons.insert(0, "Forecast conditions at or above the OM-A planning minima throughout the period.")
    if ctx.role == AirportRole.DESTINATION:
        ctx.flags["no_alternate"] = _no_alternate_conditions(ctx)
    return r


R_MGR = "OPR-MGR-001"


def manager_items(ctx: AirportContext, periods: list, opt) -> list[str]:
    """Company procedure 2026-11-24 (section 4): duty manager involvement when the forecast (prevailing periods) is
    at most the configured margin above the FINAL minimum, or freezing fog / rain is forecast. Values from OPR-MGR-001
    (rule switched off or not configured -> no items)."""
    p = lambda k: ctx.rules.param(R_MGR, k)  # noqa: E731
    cm, vm, codes = p("ceiling_margin_ft"), p("vis_margin_m"), set(p("freezing_codes") or [])
    out: list[str] = []
    ceil_hit, vis_hit, frz = None, None, []
    for per in periods:
        label = f"TAF {per.source_label} {per.start:%d/%H%MZ}-{per.end:%d/%H%MZ}"
        groups = (per.change_conditions.weather if per.is_temporary and per.change_conditions
                  else per.conditions.weather)
        frz += [f"{w.raw} ({label})" for w in groups if any(c in w.raw for c in codes)]
        if per.is_temporary:
            continue  # TEMPO / PROB margins: not implemented (operator 2026-11-24)
        c = per.conditions
        if vm is not None and c.visibility_m is not None and c.visibility_m < VISIBILITY_10KM_OR_MORE:
            eff = int(c.visibility_m * opt.rvr_factor) if opt.vis_kind == "RVR" and opt.rvr_factor else c.visibility_m
            m = eff - opt.vis_m
            if 0 <= m <= vm and (vis_hit is None or m < vis_hit[0]):
                vis_hit = (m, eff, label)
        ceil, known = c.ceiling
        if cm is not None and opt.ceiling_ft and known and ceil is not None:
            m = ceil - opt.ceiling_ft
            if 0 <= m <= cm and (ceil_hit is None or m < ceil_hit[0]):
                ceil_hit = (m, ceil, label)
    if ceil_hit:
        out.append(f"Duty manager involvement required: forecast ceiling {ceil_hit[1]} ft is only {ceil_hit[0]} ft "
                   f"above the final minimum {opt.ceiling_ft} ft (margin {cm} ft, {ceil_hit[2]}).")
    if vis_hit:
        kind = "RVR (converted)" if opt.vis_kind == "RVR" and opt.rvr_factor else "visibility"
        out.append(f"Duty manager involvement required: forecast {kind} {vis_hit[1]} m is only {vis_hit[0]} m above "
                   f"the final minimum {opt.vis_m} m (margin 1/4 SM = {vm} m, {vis_hit[2]}).")
    if frz:
        out.append("Duty manager involvement required: freezing precipitation / fog forecast - "
                   + ", ".join(dict.fromkeys(frz)) + ".")
    if out:
        ctx.rules.get(R_MGR)
    return out


def _no_alternate_conditions(ctx: AirportContext) -> dict:
    """OM-A 10.1.5.4: conditions for dispatch without a destination alternate (rule OMA-10.1.5.4-06)."""
    rid = "OMA-10.1.5.4-06"
    p = lambda k, d: ctx.rules.param(rid, k, d)  # noqa: E731
    reasons: list[str] = []
    st: list[Status] = []
    ft = ctx.flight.flight_time_min
    max_ft = p("max_flight_time_min", 360)
    if ft is None:
        st.append(Status.UNKNOWN)
        reasons.append("planned flight time unknown")
    elif ft > max_ft:
        st.append(Status.INVALID)
        reasons.append(f"planned flight time {ft} min exceeds {max_ft} min")
    else:
        reasons.append(f"planned flight time {ft} min <= {max_ft} min")
    # 'two separate runways available and usable': confirmed runways only (runway check VALID, not merely
    # uncertain) and, when the wind was assessed, suitable for the wind (audit 2026-11-20)
    ok = {row["runway"] for row in ctx.runway_rows if row.get("status") == Status.VALID.value}
    if ctx.wind_ok_runways is not None:
        ok &= set(ctx.wind_ok_runways)
    phys = {rw.physical_id for rw in ctx.usable_runways if rw.designator in ok}
    if len(phys) < 2:
        st.append(Status.INVALID)
        reasons.append(f"only {len(phys)} separate usable runway(s) at destination (two required)")
    else:
        reasons.append(f"{len(phys)} separate usable runways ({', '.join(sorted(phys))})")
    low = best_lowest_minimum(ctx)
    if low is None:
        st.append(Status.UNKNOWN)
        reasons.append("no available instrument approach with minima")
        return {"status": combine_status(st), "reasons": reasons}
    h, v, circling_only = low
    req_c = max(h + p("ceiling_above_lowest_minimum_ft", 1500), p("ceiling_above_elevation_ft", 2000))
    req_v = max(p("vis_min_m", 5000), v + p("vis_above_lowest_m", 3000))
    span = f"ETA -{p('window_before_min', 60)}/+{p('window_after_min', 60)} min"
    reasons.append(f"required {span}: ceiling >= {req_c} ft, visibility >= {req_v} m"
                   + (" (circling only)" if circling_only else ""))
    if ctx.taf is None or ctx.flight.eta is None:
        st.append(Status.UNKNOWN)
        reasons.append(f"no TAF for the {span} period")
        return {"status": combine_status(st), "reasons": reasons}
    usable, why = _taf_usable(ctx)  # same test as the weather check (audit 2026-11-20: was skipped here)
    if not usable:
        st.append(Status.UNKNOWN)
        reasons.append(why)
        return {"status": combine_status(st), "reasons": reasons}
    if ctx.taf.unparsed:
        st.append(Status.UNKNOWN)
        reasons.append("TAF groups not interpreted: " + " ".join(ctx.taf.unparsed))
    ws = ctx.flight.eta - timedelta(minutes=p("window_before_min", 60))
    we = ctx.flight.eta + timedelta(minutes=p("window_after_min", 60))
    if not ctx.taf.covers(ws, we):
        st.append(Status.UNKNOWN)
        reasons.append(f"TAF does not cover {span}")
    for per in ctx.taf.periods_overlapping(ws, we):
        if per.is_temporary and temporary_policy(ctx, per)[0] == "NOT_APPLICABLE":
            continue
        vis = per.conditions.visibility_m
        ceil, known = per.conditions.ceiling
        if vis is None or not known:
            st.append(Status.UNKNOWN)
            reasons.append(f"{per.source_label}: visibility/ceiling unknown")
        elif vis < req_v or (ceil is not None and ceil < req_c):
            st.append(Status.INVALID)
            reasons.append(f"{per.source_label}: {_fmt_vis(vis)}, ceiling {ceil or 'none'} ft - below requirement")
    if not st:
        st.append(Status.VALID)
    return {"status": combine_status(st), "reasons": reasons}


# ---------------------------------------------------------------- take-off minima


def check_takeoff_minima(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.TAKEOFF_MINIMA, Status.VALID, rule_refs=[R_TOMIN, "SYS-001"])
    if ctx.role != AirportRole.DEPARTURE:
        r.status = Status.NOT_APPLICABLE
        r.reasons.append("Departure airport only.")
        return r
    """Operator (2026-11-16, Q1/Q2): the only departure weather limitation is take-off RVR (175 m per Ops Specs
    LVTO), assessed at ETD. RVR below 400 m requires LVP in force (OM-A 10.1.5.1.4)."""
    ctx.rules.get(R_TOMIN)
    lvp_below = ctx.rules.param(R_TOMIN, "lvp_below_m", 400)
    req = ctx.rules.param(R_TOMIN, "minimum_rvr_m", 175)
    basis = f"take-off minimum RVR {req} m (OM-A 10.1.5.1.3 / Ops Specs LVTO)"
    region = ctx.airport.region if ctx.airport else ""
    to_ft = region_rules.value(ctx.rules, region, "takeoff_min_rvr_ft")
    if to_ft is not None:  # USA / Canada operator sheet (OPR-USCAN-001): 600 ft
        r.rule_refs.append(region_rules.R_USCAN)
        req = region_rules.ft_m(to_ft)
        basis = f"take-off minimum RVR {to_ft} ft = {req} m ({region_rules.label(region)})"
    ac = ctx.aircraft
    spec = ctx.rules.param(R_OPSPEC, ac.oma_family) if ac and ac.oma_family else None
    if isinstance(spec, dict):
        r.rule_refs.append(R_OPSPEC)
        lvto = spec.get("lvto_rvr_m")
        if lvto is None:
            req = ctx.rules.param(R_TOMIN, "no_lvto_approval_minimum_m", 400)
            basis = f"take-off minimum {req} m - {ac.oma_family} has no LVTO approval in the Ops Specs (OM-A 2.3.1)"
        else:
            req = max(req, lvto)
    if (region_rules.value(ctx.rules, region, "lvto_inexperienced_captain", True) is False
            and ctx.flight.commander_inexperienced and lvp_below and req < lvp_below):
        # Canada sheet: LVO take-off only for captains with 100 hours or more (OM-A 6.1.4: inexperienced = less)
        req = lvp_below
        basis = (f"take-off minimum {req} m - {region_rules.NAMES[region]}: no LVO take-off for an inexperienced "
                 f"captain (operator sheet, OPR-USCAN-001)")
    r.details.append(f"Applied: {basis}; assessed at ETD {ctx.window_text.split(' - ')[0]}.")
    vals: list[tuple[str, Optional[int], bool]] = []  # (label, RVR/visibility, temporary)
    statuses: list[Status] = []
    if _metar_applicable_time(ctx):  # near-term departure: a current, fresh observation is required (SYS-001)
        fresh, msg = _metar_fresh(ctx)
        if not fresh:
            statuses.append(Status.UNKNOWN)
            r.reasons.append(f"Current observation not usable: {msg}.")
            r.missing_info.append(f"Current METAR for {ctx.icao}.")
    if _metar_applicable(ctx) and _metar_fresh(ctx)[0] and ctx.metar:
        rvr = _metar_rvr(ctx)
        vals.append(("METAR " + ("RVR" if rvr is not None else "visibility"),
                     rvr if rvr is not None else ctx.metar.visibility_m, False))
        trend = metar_trend_note(ctx)
        if trend:
            statuses.append(Status.CONDITIONAL)
            r.reasons.append(trend)
    if _taf_usable(ctx)[0]:
        periods, problems = _forecast_periods(ctx)
        r.details.extend(problems)
        for p in periods:
            vals.append((f"TAF {p.source_label} ({p.start:%d/%H%MZ}-{p.end:%d/%H%MZ})", p.conditions.visibility_m,
                         p.is_temporary))
    if not vals:
        r.status = Status.UNKNOWN
        r.reasons.append("No usable METAR/TAF for the departure time.")
        r.missing_info.append(f"Current METAR / valid TAF for {ctx.icao} at ETD.")
        return r
    for label, v, temp in vals:
        if v is None:
            if not temp:
                statuses.append(Status.UNKNOWN)
                r.reasons.append(f"{label}: visibility not available.")
            continue
        if v < req:
            statuses.append(Status.CONDITIONAL if temp else Status.INVALID)
            r.reasons.append(f"{label}: {_fmt_vis(v)} below {req} m" + (" (temporary - verify at departure)" if temp
                                                                         else "") + ".")
        elif v < lvp_below:
            statuses.append(Status.CONDITIONAL)
            r.reasons.append(f"{label}: {_fmt_vis(v)} - low visibility take-off: LVP must be in force at the airport "
                             "(OM-A 10.1.5.1.4).")
        else:
            statuses.append(Status.VALID)
            r.details.append(f"{label}: {_fmt_vis(v)} - at or above {req} m.")
    known = [(v, label) for label, v, _t in vals if v is not None]
    # for the result panel tile (operator 2026-12-04): worst RVR / visibility against the take-off minimum
    ctx.flags["takeoff"] = {"required_m": req, "worst_m": min(known)[0] if known else None,
                            "worst_label": min(known)[1] if known else ""}
    r.status = combine_status(statuses)
    if r.status == Status.VALID:
        r.reasons.insert(0, f"RVR/visibility at ETD at or above the take-off minimum ({req} m).")
    return r


# ---------------------------------------------------------------- RFF


def _rff_flow_flag(ctx: AirportContext, ac, a, eff) -> None:
    """Operator 2026-11-29 (OPR-RFF-001): Dispatch Flow marks RFF below the operator's category red (A330: 8).
    The lowest known category (published or NOTAM) is exported for the flow; nothing when it is not known."""
    fam = ac.oma_family if ac else ""
    red = (ctx.rules.param(R_RFF_FLOW, "flow_red_below", {}) or {}).get(fam)
    if red is None:
        return
    known = [(a.rff_category, "published (airport database)")] if a and a.rff_category is not None else []
    known += [(n.rff_category, f"NOTAM {n.notam_id}") for n in (eff.rff_notams if eff else [])
              if n.rff_category is not None]
    if known:
        cat, src = min(known, key=lambda x: x[0])
        ctx.rules.get(R_RFF_FLOW)
        ctx.flags["rff"] = {"available": cat, "source": src, "red_below": red, "family": fam}


def check_rff(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.RFF, Status.VALID, rule_refs=[R_RFF_TYPE, R_RFF_MIN, "SYS-001"])
    ac, a, eff = ctx.aircraft, ctx.airport, ctx.notam_effects
    _rff_flow_flag(ctx, ac, a, eff)
    req = None
    if ac and ac.oma_family:
        req = ctx.rules.param(R_RFF_TYPE, ac.oma_family)
    src_req = f"OM-A 10.1.4.2 ({ac.oma_family})" if req is not None and ac else ""
    if req is None and ac and ac.required_rff_category is not None:
        req, src_req = ac.required_rff_category, f"aircraft database ({'DEMO' if ac.is_demo else ac.data_source})"
    if req is None:
        r.status = Status.UNKNOWN
        r.reasons.append("Required RFF category for the aircraft type unknown.")
        return r
    p = lambda k, d: ctx.rules.param(R_RFF_MIN, k, d)  # noqa: E731
    floor = p("absolute_minimum_category", 4)
    if ctx.role == AirportRole.EDTO_ALTERNATE:
        # EDTO adequate aerodrome (OM-A 10.5.1): never below the airline's EDTO minimum RFF category either
        edto_min = ctx.rules.param("OMA-10.5.1-01", "adequate_min_rff")
        if isinstance(edto_min, (int, float)) and not isinstance(edto_min, bool) and edto_min > floor:
            floor = int(edto_min)
            r.rule_refs.append("OMA-10.5.1-01")
    published = a.rff_category if a else None
    if published is None:
        r.status = Status.UNKNOWN
        r.reasons.append("Published RFF category for the airport unknown.")
        r.missing_info.append(f"RFF category for {ctx.icao}.")
        return r
    cat, src = published, "published (airport database)"
    temporary: Optional[bool] = None
    rff_notams = [n for n in (eff.rff_notams if eff else []) if n.rff_category is not None]
    if eff and any(n.rff_category is None or n.requires_manual_review for n in eff.rff_notams):
        r.reasons.append("An RFF NOTAM could not be fully interpreted - verify the available category.")
        r.status = Status.CONDITIONAL
    if rff_notams:
        n = min(rff_notams, key=lambda x: x.rff_category)  # type: ignore[arg-type, return-value]
        if n.rff_category is not None and n.rff_category < cat:
            cat, src = n.rff_category, f"NOTAM {n.notam_id}"
            max_h = p("temporary_downgrade_max_hours", 72)
            if n.permanent or n.end is None or n.start is None:
                temporary = False
            else:
                dur = (n.end - n.start).total_seconds() / 3600
                temporary = dur <= max_h and not n.end_estimated
                r.details.append(f"NOTAM {n.notam_id} downgrade duration {dur:.0f} h"
                                 + (" (EST end - not treated as temporary)" if n.end_estimated else "")
                                 + f"; temporary-downgrade limit {max_h} h.")
    r.details.append(f"Aircraft RFFS category {req} ({src_req}); airport category {cat} ({src}).")
    if cat >= req:
        r.reasons.append(f"RFFS category {cat} meets the aircraft category {req}.")
        return r
    if region_rules.value(ctx.rules, a.region if a else "", "rff_no_reductions"):
        # USA operator sheet (OPR-USCAN-001): aircraft index, no reductions - every role
        r.rule_refs.append(region_rules.R_USCAN)
        r.status = Status.INVALID
        r.reasons.append(f"RFFS category {cat} below aircraft category {req} - "
                         f"{region_rules.NAMES[a.region]}: no reductions ({region_rules.label(a.region)}).")
        return r
    if ctx.role.is_alternate:
        below = p("alternate_categories_below", 2)
        allowed = max(req - below, floor)
        basis = f"alternate aerodrome: {below} categories below, not lower than Cat {floor}"
    elif temporary:
        below = p("temporary_downgrade_categories_below", 2)
        allowed = max(req - below, floor)
        basis = (f"temporary downgrade (<= {p('temporary_downgrade_max_hours', 72)} h): {below} categories below, "
                 f"not lower than Cat {floor}")
    else:
        below = p("dep_dest_categories_below", 1)
        allowed = max(req - below, floor)
        basis = f"departure/destination: {below} category below where the OM-A allows it, not lower than Cat {floor}"
    if cat >= allowed:
        r.status = combine_status([r.status, Status.CONDITIONAL])
        r.reasons.append(f"RFFS category {cat} below aircraft category {req} but within the OM-A minimum acceptable "
                         f"category {allowed} ({basis}). Coordination with the airport operator and a risk assessment "
                         "are required (OM-A 10.1.4.2.1).")
    else:
        r.status = Status.INVALID
        r.reasons.append(f"RFFS category {cat} below the OM-A minimum acceptable category {allowed} ({basis}).")
    r.details.append("If this aerodrome serves more than one purpose, the highest required category applies (note 1).")
    return r


# ---------------------------------------------------------------- NOTAMs


def _iap_not_used(ctx: AirportContext, eff) -> None:
    """Operator 2026-12-25 (OPR-NOTAM-002 'iap_only_approach_used'): an FAA approach procedure NOTAM (IAP) for an
    approach that is NOT the one the minima are built on is information; one for the approach used, or one whose
    approach cannot be read, stays for review (SYS-002)."""
    from .notam_analysis import iap_concerns
    r = ctx.rules.get("OPR-NOTAM-002")
    if not (r and r.is_active and (r.parameters or {}).get("iap_only_approach_used")):
        return
    labels = set((ctx.flags.get("planning_min") or {}).get("approaches") or [])
    aps = ctx.airport.approaches if ctx.airport else []
    used = [(ap.approach_type, ap.runway) for ap in aps if ap.label in labels]
    if not used:
        return
    for item in eff.items:
        if item.status != Status.CONDITIONAL or item.handled_by or item.notam.requires_manual_review:
            continue
        if iap_concerns(item.notam.text or item.notam.raw, used) is False:
            item.status = Status.VALID
            item.handled_by = "Approach procedure (not the approach used for the minima)"
            item.note = ("Approach procedure NOTAM for another approach - the minima use "
                         + ", ".join(sorted(labels)) + " (operator 2026-12-25, OPR-NOTAM-002).")


def check_notams(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.NOTAM, Status.VALID, rule_refs=["SYS-002", "DEMO-NOTAM-001", "SYS-001"])
    ctx.rules.get("SYS-002")
    if ctx.notam_nil_confirmed:
        r.reasons.append("Dispatcher confirmed NIL NOTAMs for this airport.")
        return r
    if not ctx.notams:
        r.status = Status.UNKNOWN
        r.reasons.append("No NOTAM information provided - absence of restrictions cannot be confirmed. "
                         "Enter NOTAMs, or 'NIL' if checked and none exist.")
        r.missing_info.append(f"NOTAMs for {ctx.icao}.")
        return r
    eff = ctx.notam_effects
    if eff is None:
        r.status = Status.UNKNOWN
        r.reasons.append("NOTAM analysis not available (assessment period unknown).")
        return r
    _iap_not_used(ctx, eff)
    statuses = []
    for item in eff.items:
        statuses.append(item.status)
        if item.status != Status.VALID:
            r.reasons.append(f"{item.notam.notam_id or '(no id)'}: {item.notam.interpretation} {item.note}")
        else:
            r.details.append(f"{item.notam.notam_id or '(no id)'}: {item.activity.value} - {item.note}")
    r.status = combine_status(statuses) if statuses else Status.VALID
    if r.status == Status.VALID:
        r.reasons.append(f"{len(eff.items)} NOTAM(s) analysed - no unresolved restriction "
                         "(effects evaluated in the dedicated checks).")
    return r


# ---------------------------------------------------------------- commander / OM-A authorisation


def check_commander(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.COMMANDER, Status.VALID, rule_refs=[R_INEXP, R_CAT, "OMA-6.1.4-01"])
    for x in r.rule_refs:
        ctx.rules.get(x)
    statuses: list[Status] = []
    inexp = ctx.flight.commander_inexperienced
    if inexp is None:
        statuses.append(Status.UNKNOWN)
        r.reasons.append("Commander experience category not entered (experienced / inexperienced per OM-A 6.1.4).")
        r.missing_info.append("Commander experience category.")
    elif inexp:
        statuses.append(Status.VALID)
        caps = [v for v in (ctx.rules.param(R_INEXP, "max_crosswind_kt"),
                            ctx.rules.param(R_XWIND, "inexperienced_captain_max_kt"))
                if isinstance(v, (int, float)) and not isinstance(v, bool)]
        xw = min(caps) if caps else None
        cat23 = ctx.rules.param(R_INEXP, "cat23_allowed", False)
        r.reasons.append("INEXPERIENCED captain (OM-A 6.1.4): increased minima applied in the weather check"
                         + (f", crosswind limited to {xw:g} kt in the wind check (OM-A 10.3.18.3.4.4 remark 4)"
                            if xw is not None else "")
                         + ("" if cat23 else ", CAT II/III not authorised") + " (OM-A 10.1.5.2.10).")
    else:
        statuses.append(Status.VALID)
        r.reasons.append("Experienced captain - no OM-A 10.1.5.2.10 restrictions.")
    a = ctx.airport
    if a is None:
        statuses.append(Status.UNKNOWN)
    else:
        cat = a.oma_category.upper()
        if not cat:
            statuses.append(Status.UNKNOWN)
            r.reasons.append("Aerodrome competence category (A/B/C, OM-A 10.1.4.3) not recorded for this airport.")
            r.missing_info.append(f"OM-A aerodrome category (A/B/C) for {a.icao}.")
        elif cat == "A":
            statuses.append(Status.VALID)
            r.details.append("Category A aerodrome - no additional commander qualification.")
        elif cat == "B":
            statuses.append(Status.CONDITIONAL)
            r.reasons.append("Category B aerodrome: commander must be briefed / self-briefed and certify it when "
                             "signing the OFP (OM-A 10.1.4.3).")
        elif cat == "C":
            statuses.append(Status.CONDITIONAL)
            r.reasons.append("Category C aerodrome: commander must have been briefed and visited as observer and/or "
                             "received simulator instruction certified by the Chief Pilot (OM-A 10.1.4.3) - confirm.")
        else:
            statuses.append(Status.UNKNOWN)
            r.reasons.append(f"Unrecognised aerodrome category '{a.oma_category}'.")
        if a.us_special_pic:
            statuses.append(Status.CONDITIONAL)
            r.reasons.append("USA Special PIC airport: PIC qualification required (pictorial presentation, observer "
                             "seat, or operation within 12 months) unless ceiling >= 1000 ft above lowest "
                             "MEA/MOCA/IAF altitude and visibility >= 3 SM (OM-A 10.1.4.3).")
    r.status = combine_status(statuses)
    return r


_USE_FOR_ROLE = {
    AirportRole.DEPARTURE: "DESTINATION",  # origins/destinations
    AirportRole.DESTINATION: "DESTINATION",
    AirportRole.DESTINATION_ALTERNATE: "ALTERNATE",
    AirportRole.TAKEOFF_ALTERNATE: "ALTERNATE",
    AirportRole.ENROUTE_ALTERNATE: "ALTERNATE",
    AirportRole.EDTO_ALTERNATE: "ALTERNATE",
}


def check_oma(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.OMA, Status.VALID, title="OM-A aerodrome authorisation", rule_refs=[R_AUTH])
    rule = ctx.rules.get(R_AUTH)
    a = ctx.airport
    if a is None:
        r.status = Status.UNKNOWN
        r.reasons.append("Airport not in database - authorisation unknown.")
        return r
    uses = [u.upper() for u in a.authorized_uses]
    need = _USE_FOR_ROLE.get(ctx.role, "DESTINATION")
    fam = ctx.aircraft.oma_family if ctx.aircraft else ""
    if fam:
        return _type_approval(ctx, r, a, fam, uses, need)
    if not uses:
        r.status = Status.UNKNOWN
        r.reasons.append("Authorisation for the operator's operations not recorded (OM-A 2.3.7 - authorised airports "
                         "list).")
        if rule:
            r.missing_info.append(rule.required_information)
    elif need in uses:
        r.reasons.append(f"Authorised for use as {need.lower()} (recorded: {', '.join(uses)}).")
    else:
        r.status = Status.INVALID
        r.reasons.append(f"Not authorised as {need.lower()} (recorded: {', '.join(uses)}). Non-scheduled / new "
                         "destinations require the OM-A 2.3.7.5 approval procedure.")
    home = [str(c).upper() for c in (ctx.rules.param(R_AUTH, "home_countries") or [])]
    if home and a.region == "" and a.country and a.country.upper() not in home:
        r.details.append("Outside the home country: operations to aerodromes without ATC tower service are not "
                         "permitted (OM-A 2.3.7.3).")
    return r


def _type_approval(ctx: AirportContext, r: CheckResult, a, fam: str, uses: list[str], need: str) -> CheckResult:
    """Authorisation from the imported per-type 'Authorized Airports' list (OM-A 2.3.7.2)."""
    st: list[Status] = []
    if fam not in a.approval_lists_loaded:
        r.status = Status.UNKNOWN
        r.reasons.append(f"{fam} authorised airports list not loaded - authorisation cannot be confirmed "
                         "(OM-A 2.3.7.2).")
        r.missing_info.append(f"'Authorized Airports' list for {fam}.")
        return r
    entry = a.type_approvals.get(fam)
    if entry is None:
        others = [f for f in a.type_approvals if f != fam]
        r.status = Status.INVALID
        r.reasons.append(f"{a.icao} is NOT on the {fam} authorised airports list"
                         + (f" (listed for {', '.join(others)} only)" if others else "")
                         + ". Non-scheduled / new destinations require the OM-A 2.3.7.5 approval procedure.")
        return r
    st.append(Status.VALID)
    r.reasons.append(f"{a.icao} is on the {fam} authorised airports list ('{entry.get('list')}', row "
                     f"{', '.join(str(x) for x in entry.get('rows', []))}).")
    # colour markings (red text / shading) carry no meaning per the operator (2026-11-16) - not assessed
    if entry.get("needs_review") and entry.get("issues"):
        st.append(Status.CONDITIONAL)
        r.reasons.append("List entry flagged for review: " + "; ".join(entry["issues"]) + ".")
    # operator 2026-11-16 (Q14/Q16): every airport on a type list is authorised as destination AND alternate
    list_uses = [u.upper() for u in (ctx.rules.param(R_AUTH, "list_authorized_uses", ["DESTINATION", "ALTERNATE"])
                                     or [])]
    if need not in list_uses:
        st.append(Status.UNKNOWN)
        r.reasons.append(f"The authorised airports list does not cover use as {need.lower()}.")
    else:
        r.details.append(f"Type list authorises {' and '.join(u.lower() for u in list_uses)} use.")
    if uses and need not in uses:
        st.append(Status.INVALID)
        r.reasons.append(f"Airport record restricts use to {', '.join(uses)} - not authorised as {need.lower()}.")
    if a.reference_stub:
        r.details.append("Airport is not in the airport database (runways, approaches, minima, RFF unknown).")
    r.status = combine_status(st)
    return r


def check_regulatory(ctx: AirportContext) -> CheckResult:
    r = CheckResult(CheckCategory.REGULATORY, Status.UNKNOWN, rule_refs=["PH-REG-001"], pending_implementation=True)
    rule = ctx.rules.get("PH-REG-001")
    r.reasons.append("State-specific / foreign operator requirements are not yet implemented.")
    if rule:
        r.missing_info.append(rule.required_information)
    return r


CheckFn = Callable[[AirportContext], CheckResult]

from .reminders import check_reminders  # noqa: E402 - OM-A reminders (operator 2026-12-11)

AIRPORT_CHECKS: list[CheckFn] = [
    check_airport_data,
    check_availability,
    check_runways,
    check_wind,
    check_approaches,
    check_weather,
    check_takeoff_minima,
    check_rff,
    check_notams,
    check_commander,
    check_oma,
    check_regulatory,
    check_reminders,
]

# EDTO en-route alternate (OM-A 10.5.1.7.1): weather minima in the window of suitability, crosswind, field
# conditions (NOTAM / SNOWTAM) and the airport being available / RFF (10.1.4.2 en-route alternate). Commander,
# take-off minima and state regulatory checks do not concern an en-route alternate.
EDTO_ALTERNATE_CHECKS: list[CheckFn] = [
    check_availability,
    check_runways,
    check_wind,
    check_approaches,
    check_weather,
    check_rff,
    check_notams,
    check_oma,
    check_reminders,
]

__all__ = ["AIRPORT_CHECKS", "EDTO_ALTERNATE_CHECKS", "wind_components", "worst_components", "classify_temporary", "Activity"]
