"""Assess a single airport in a given role."""

from __future__ import annotations

import re

from dataclasses import replace
from datetime import datetime
from typing import Optional

from ..core.enums import AirportRole, Status, combine_status
from ..core.models import (
    AircraftType,
    AirportAssessment,
    AirportDataInput,
    AirportInfo,
    Approach,
    CheckResult,
    DataSourceRecord,
    Flight,
    Runway,
)
from ..parsers.metar import parse_metar
from ..parsers.notam import parse_notams
from ..parsers.taf import parse_taf
from ..rules.rule import RuleSet
from . import region_rules
from .charts import apply_charts
from .landing_minima import compute_landing_minima
from .checks import AIRPORT_CHECKS, EDTO_ALTERNATE_CHECKS
from .context import AirportContext
from .notam_analysis import analyze_notams
from .windows import assessment_window


APPROACH_TYPE = {"CAT I": "ILS", "NPA": "NPA", "CIRCLING": "CIRCLING"}


def planned_entry(flight: Flight, role: AirportRole, icao: str) -> dict:
    """Approach chosen by the dispatcher for this airport (flow / EDTO row), or {}."""
    code = icao.upper()
    if role == AirportRole.EDTO_ALTERNATE and flight.edto_alternate_minima.get(code):
        return flight.edto_alternate_minima[code]
    return flight.planned_approaches.get(code) or {}


def edto_airport(flight: Flight, icao: str, airport: Optional[AirportInfo],
                 data: Optional[AirportDataInput], entry: Optional[dict] = None) -> tuple[Optional[AirportInfo], list[str]]:
    """Complete the airport record with what the dispatcher supplied for this flight - the runway line of the
    pasted briefing (designators / length) and the approach chosen for this airport (it then replaces the other
    approaches). Nothing is invented: runway headings stay unknown (runway number used, CONDITIONAL)."""
    notes: list[str] = []
    entry = entry if entry is not None else (flight.edto_alternate_minima.get(icao.upper()) or {})
    rwy_line = data.runways_raw if data else ""
    if not entry and not rwy_line:
        return airport, notes
    from ..parsers.briefing import parse_runway_line
    a = replace(airport) if airport else AirportInfo(icao=icao.upper(), name="(not in database)", reference_stub=True)
    if not a.country.strip():
        # country from the bundled reference list (as for database records) - it selects the OM-A 'USA only' /
        # 'Canada only' tables; without it a US / Canadian EDTO airport would silently get none (audit 2026-11-20)
        from ..data.geodata import US_TERRITORIES, airport_reference
        ref = airport_reference(a.icao)
        if ref and ref[0] and ref[0] not in US_TERRITORIES:
            a.country, a.country_source = ref[0], "reference list (OurAirports, ISO code)"
    if rwy_line and not a.runways:
        rw = []
        for e1, e2, ft in parse_runway_line(rwy_line):
            m = int(ft * 0.3048)
            rw += [Runway(e1, None, m), Runway(e2, None, m)]
        a.runways = rw
        notes.append(f"Runways from the pasted briefing: {rwy_line} (length ft; headings from runway numbers).")
    if entry and entry.get("min_ft") is not None and entry.get("vis_m") is not None:
        cat = entry.get("approach", "CAT I")
        rwy = str(entry.get("runway", "")).upper()
        a.approaches = [Approach(rwy, entry.get("approach_type") or APPROACH_TYPE.get(cat, cat), entry.get("label") or f"RWY {rwy or '-'} (entered)",
                                 int(entry["min_ft"]), int(entry["vis_m"]), [], cat in ("CAT I", "CAT II", "CAT III"),
                                 cat, bool(entry.get("alternate_minima_authorized", True)), vis_kind=entry.get("vis_kind", "VIS"), vis_text=entry.get("vis_text", ""),
                                 lighting_class=entry.get("lighting_class", ""), source=entry.get("source", ""),
                                 approach_lighting=entry.get("approach_lighting", ""),
                                 faf_mm=bool(entry.get("faf_mm")))]
        if rwy and a.runways and rwy not in {r.designator for r in a.runways}:
            notes.append(f"Planned runway {rwy} is not in the runway list.")
        notes.append(f"Planned approach entered by the dispatcher: {cat} RWY {rwy or '-'}, "
                     f"{'DH' if cat == 'CAT I' else 'MDH'} {entry['min_ft']} ft, visibility {entry['vis_m']} m.")
    return a, notes


def oma_rules_missing_check() -> CheckResult:
    """Installed application before the OM-A rules were imported: nothing can be assessed against the OM-A."""
    from ..core.enums import CheckCategory
    return CheckResult(CheckCategory.OMA, Status.UNKNOWN, title="OM-A rules not imported",
                       reasons=["The OM-A rules are not loaded on this computer, so the result cannot be based on "
                                "the OM-A (SYS-001)."],
                       missing_info=["Import the OM-A rules: Settings > OM-A rules > 'Import OM-A rules...'"],
                       rule_refs=["SYS-001"])


# Every OM-A rule the calculations read (engine/*.py). Some calculations carry a fallback number for a missing
# parameter; with the rule missing that number must never be used silently (another operator's pack, a damaged
# rule base): the result is UNKNOWN and the missing rules are named (operator 2026-12-07, SYS-001).
REQUIRED_OMA_RULES = (
    "OMA-10.1.4.2-01", "OMA-10.1.4.2.1-01", "OMA-10.1.4.3-01", "OMA-10.1.5.1.1-01", "OMA-10.1.5.1.3-01",
    "OMA-10.1.5.2.1-01", "OMA-10.1.5.2.10-01", "OMA-10.1.5.2.3-01", "OMA-10.1.5.2.8-01",
    "OMA-10.1.5.4-01", "OMA-10.1.5.4-02", "OMA-10.1.5.4-03", "OMA-10.1.5.4-04", "OMA-10.1.5.4-05", "OMA-10.1.5.4-06",
    "OMA-10.1.5.4.1-01", "OMA-10.1.7-01", "OMA-10.1.7.4-01", "OMA-10.1.8.2-01", "OMA-10.1.8.2-02", "OMA-10.1.8.3-01",
    "OMA-10.3.18.1.8-01", "OMA-10.3.18.3.4.4-01", "OMA-10.3.18.3.4.4-02", "OMA-10.3.18.3.4.5-01", "OMA-10.5.1-01",
    "OMA-10.5.1.7-01", "OMA-10.5.1.7.5-01", "OMA-10.5.2-01", "OMA-2.3.1-01", "OMA-2.3.3-01", "OMA-2.3.7-01",
    "OMA-6.1.4-01",
)


def required_rules_missing(rules: RuleSet) -> list[str]:
    return [rid for rid in REQUIRED_OMA_RULES if rules.get(rid) is None]


def oma_rules_incomplete_check(missing: list[str]) -> CheckResult:
    from ..core.enums import CheckCategory
    return CheckResult(CheckCategory.OMA, Status.UNKNOWN, title="OM-A rules incomplete",
                       reasons=[f"{len(missing)} OM-A rule(s) used by the calculations are not in this computer's "
                                f"rule base: {', '.join(missing)}. The result cannot be based on the OM-A (SYS-001)."],
                       missing_info=["Import a complete OM-A rules pack: Settings > OM-A rules > 'Import OM-A rules...'"],
                       rule_refs=["SYS-001"])


def oma_gate_checks(rules: RuleSet) -> list[CheckResult]:
    """UNKNOWN checks to put first when the OM-A rules are missing or incomplete (empty list = complete)."""
    if not rules.has_oma_rules():
        return [oma_rules_missing_check()]
    missing = required_rules_missing(rules)
    return [oma_rules_incomplete_check(missing)] if missing else []


_STEP = {"check_weather": "weather", "check_wind": "wind", "check_rff": "rescue & firefighting",
         "check_takeoff_minima": "take-off minima", "assessment_window": "time window", "landing minima":
         "landing minima", "_check_edto": "EDTO", "_check_fuel": "fuel", "_check_alternates": "alternates"}


def internal_error_check(where: str, exc: BaseException):
    """A step that failed (e.g. a rule value of the wrong kind in a rules file): UNKNOWN, never a crash or a pass.
    An EMPTY OM-A value (MissingRuleValue) is reported as such, with the rule and the value to enter."""
    from ..core.enums import CheckCategory
    from ..rules.rule import MissingRuleValue
    if isinstance(exc, MissingRuleValue):
        return CheckResult(CheckCategory.DATA, Status.UNKNOWN, title=f"OM-A value missing ({_STEP.get(where, where)})",
                           reasons=[str(exc)], rule_refs=[exc.rule_id],
                           missing_info=[f"OM-A value '{exc.key}' of rule {exc.rule_id}."])
    return CheckResult(CheckCategory.DATA, Status.UNKNOWN, title=f"Internal error in {where}",
                       reasons=[f"Check failed with an internal error: {exc!r}. Result cannot be relied upon - "
                                "check the values of the OM-A rules (Operational Rules page)."])


def assess_airport(flight: Flight, role: AirportRole, icao: str, airport: Optional[AirportInfo],
                   aircraft: Optional[AircraftType], data: Optional[AirportDataInput],
                   rules: RuleSet, now: datetime) -> AirportAssessment:
    supplied: list[str] = []
    # published minima (Approach Minima Database) for the aircraft category; EDTO: category C (OM-A 10.5.1.7.2)
    cat = "C" if role == AirportRole.EDTO_ALTERNATE else (aircraft.approach_category if aircraft else "")
    # USA / Canada (operator sheet OPR-USCAN-001, 2026-12-16): Vref up to 140 kt CAT C, above CAT D - every role
    vref = flight.vref_kt
    vref_default = vref is None and aircraft is not None and aircraft.default_vref_kt is not None
    if vref_default:
        vref = aircraft.default_vref_kt          # operator 2026-12-25: default Vref of the aircraft type
    cat, cat_note = region_rules.approach_category(cat, airport.region if airport else "", vref, rules)
    if vref_default and cat_note:
        cat_note = cat_note.replace(f"Vref {vref} kt", f"Vref {vref} kt (default of the aircraft type {aircraft.code})", 1)
    airport, supplied = apply_charts(airport, cat)
    forced = ""
    if role != AirportRole.DEPARTURE:
        entry = planned_entry(flight, role, icao)
        cid = entry.get("chart_id") if entry else None
        hit = next((ap for ap in (airport.approaches if airport else []) if cid and ap.chart_id == cid), None)
        if hit is not None:
            # saved approach chosen by the dispatcher: every approach is still evaluated (Approaches tab), the
            # planning minima must come from the chosen one
            forced = hit.label
            entry = {}
        airport, more = edto_airport(flight, icao, airport, data, entry)
        supplied += more
    failures: list[CheckResult] = []  # a rule value of the wrong kind (hand-edited rules file) -> UNKNOWN, never a crash
    try:
        start, end, window_notes, assumed = assessment_window(flight, role, rules, icao,
                                                              isolated=bool(airport and airport.isolated))
    except Exception as exc:
        start = end = None
        window_notes, assumed = [], False
        failures.append(internal_error_check("assessment_window", exc))

    metar = parse_metar(data.metar_raw, reference=_obs_reference(data, now)) if data and data.metar_raw.strip() else None
    taf = parse_taf(data.taf_raw, reference=_obs_reference(data, now)) if data and data.taf_raw.strip() else None
    notam_text = data.notam_raw.strip() if data else ""
    nil_confirmed = notam_text.upper() in ("NIL", "NIL NOTAM", "NO NOTAM", "NONE")
    notams = [] if nil_confirmed else parse_notams(notam_text)

    ctx = AirportContext(
        flight=flight, role=role, icao=icao, airport=airport, aircraft=aircraft, data=data,
        metar=metar, taf=taf, notams=notams, notam_nil_confirmed=nil_confirmed,
        window_start=start, window_end=end, now=now, rules=rules, window_notes=window_notes,
        window_assumed=assumed,
    )
    if cat_note:
        ctx.flags["approach_category"] = {"category": cat, "note": cat_note, "vref": vref,
                                          "vref_default": vref_default}
    if start and end:
        try:
            ctx.notam_effects = analyze_notams(
                notams, icao, start, end,
                informational_categories=rules.param("DEMO-NOTAM-001", "informational_categories", []),
                operator_relevance=({**_opr_notam(rules), "airport_role": role.name} if _opr_notam(rules) else None))
        except Exception as exc:
            failures.append(internal_error_check("NOTAM analysis", exc))
    try:
        ctx.reported_rwycc = reported_rwycc(flight, icao, data, now)
        if ctx.reported_rwycc:
            ctx.flags["rwycc"] = dict(ctx.reported_rwycc)
        if data and data.snowtam_raw.strip():
            ctx.flags["snowtam_raw"] = data.snowtam_raw.strip()
    except Exception as exc:
        failures.append(internal_error_check("runway condition reports", exc))
    if forced:
        ctx.flags["forced_approach"] = forced
    try:
        _apply_landing_minima(ctx, cat)
    except Exception as exc:
        failures.append(internal_error_check("landing minima", exc))

    checks: list[CheckResult] = list(failures)
    for fn in (EDTO_ALTERNATE_CHECKS if role == AirportRole.EDTO_ALTERNATE else AIRPORT_CHECKS):
        try:
            checks.append(fn(ctx))
        except Exception as exc:  # never let a failing check silently pass
            checks.append(internal_error_check(fn.__name__, exc))

    checks[:0] = oma_gate_checks(rules)
    if supplied:
        for c in checks:
            if c.category.name in ("RUNWAY", "APPROACH"):
                c.details[:0] = supplied
                break
    status = combine_status(c.status for c in checks)
    implemented = combine_status(c.status for c in checks if not c.pending_implementation)

    sources: list[DataSourceRecord] = []
    parse_messages: list[str] = []
    if metar:
        sources.append(DataSourceRecord("METAR", data.source if data else "", data.entered_at if data else None,
                                        f"observed {metar.observed_at:%d %b %Y %H:%MZ}" if metar.observed_at else
                                        "observation time unknown"))
        parse_messages += [f"METAR {m}" for m in metar.messages]
    if taf:
        sources.append(DataSourceRecord("TAF", data.source if data else "", data.entered_at if data else None,
                                        f"issued {taf.issued_at:%d %b %Y %H:%MZ}" if taf.issued_at else
                                        "issue time unknown"))
        parse_messages += [f"TAF {m}" for m in taf.messages]
    if notam_text:
        sources.append(DataSourceRecord("NOTAM", data.source if data else "", data.entered_at if data else None,
                                        "dispatcher-confirmed NIL" if nil_confirmed else f"{len(notams)} NOTAM(s)"))
        for n in notams:
            parse_messages += [f"NOTAM {n.notam_id or '(no id)'} {m}" for m in n.messages]
    if airport:
        sources.append(DataSourceRecord("AIRPORT DB", airport.data_source or "local database", None,
                                        "FICTIONAL DEMO DATA" if airport.is_demo else ""))
    if aircraft:
        sources.append(DataSourceRecord("AIRCRAFT DB", aircraft.data_source or "local database", None,
                                        "FICTIONAL DEMO DATA" if aircraft.is_demo else ""))

    return AirportAssessment(
        icao=icao,
        role=role,
        airport_name=airport.name if airport else "(not in database)",
        status=status,
        implemented_checks_status=implemented,
        window_start=start,
        window_end=end,
        checks=checks,
        metar_raw=metar.raw if metar else "",
        metar_summary=metar.summary_lines() if metar else [],
        taf_raw=taf.raw if taf else "",
        taf_summary=taf.summary_lines() if taf else [],
        notam_items=[i.as_row() for i in ctx.notam_effects.items] if ctx.notam_effects else
        [{"id": n.notam_id, "raw": n.raw, "interpretation": n.interpretation, "status": "UNKNOWN",
          "note": "Not analysed (assessment period unknown)", "category": n.category.value,
          "validity": n.validity_text(), "activity": "", "manual_review": True,
          "review_reasons": [], "type": n.notam_type, "q_code": n.q_code, "confidence": n.confidence,
          "activity_reason": "", "handled_by": ""} for n in notams],
        runway_rows=ctx.runway_rows,
        approach_rows=ctx.approach_rows,
        data_sources=sources,
        parse_messages=parse_messages,
        is_demo_data=bool((airport and airport.is_demo) or (data and data.is_demo)),
        flags={**ctx.flags, "wind_ok_runways": (list(ctx.wind_ok_runways)
                                                 if ctx.wind_ok_runways is not None else None),
               # country / OM-A region (USA / CANADA / ''): shown in the calculation (operator 2026-11-28)
               "country": ctx.airport.country if ctx.airport else "",
               "region": ctx.airport.region if ctx.airport else "",
               # the operator's USA / Canada sheet (OPR-USCAN-001) is in this computer's rules (2026-12-19)
               "region_sheet": bool(ctx.airport and region_rules.sheet(rules, ctx.airport.region))},
    )


def reported_rwycc(flight: Flight, icao: str, data: Optional[AirportDataInput], now: datetime) -> dict:
    """Runway condition codes reported for the airport: SNOWTAM (latest assessment per runway) and the dispatcher's
    entry (Dispatch Flow, used instead of the SNOWTAM for that runway). Applied to both ends of the runway."""
    from ..parsers.snowtam import parse_codes, parse_snowtams, reciprocal
    out: dict[str, dict] = {}

    def put(rwy: str, codes, src: str, when, detail: Optional[dict] = None) -> None:
        for d in {rwy, reciprocal(rwy)} if re.match(r"^\d{2}", rwy) else {rwy}:
            prev = out.get(d)
            if prev is None or (when or now) >= (prev.get("_when") or now):
                out[d] = {"rwycc": min(codes), "codes": "/".join(str(c) for c in codes), "source": src,
                          "_when": when, "runway": rwy, **(detail or {})}
    if data and data.snowtam_raw.strip():
        for t in parse_snowtams(data.snowtam_raw, now):
            for r in t.runways:
                # per-third codes, condition and depth: cross-checked against the OM-A table in the wind check
                put(r.runway, r.codes, f"SNOWTAM {t.number} {t.location} assessed "
                    + (f"{r.assessed_at:%d %H:%MZ}" if r.assessed_at else "(time not read)"), r.assessed_at,
                    {"thirds": list(r.codes), "condition": list(r.condition), "depth": list(r.depth)})
    for rwy, txt in ((flight.runway_conditions or {}).get(icao) or {}).items():
        codes = parse_codes(txt)
        if codes and re.match(r"^\d{2}[LCR]?$", rwy):
            for d in (rwy, reciprocal(rwy)):
                out[d] = {"rwycc": min(codes), "codes": "/".join(str(c) for c in codes),
                          "source": "entered by the dispatcher", "_when": None, "runway": rwy}
    for v in out.values():
        v.pop("_when", None)
    return out


def _opr_notam(rules: RuleSet) -> Optional[dict]:
    r = rules.get("OPR-NOTAM-002")
    return dict(r.parameters) if r and r.is_active else None


def _apply_landing_minima(ctx: AirportContext, cat: str) -> None:
    """Published minima -> OM-A floors -> equipment penalties (from the NOTAMs) = landing minima used by every
    planning calculation of this airport. The calculation record is exported for the report."""
    a = ctx.airport
    if a is None or not a.approaches or ctx.role == AirportRole.DEPARTURE:
        return
    adjusted, record = [], []
    for ap in a.approaches:
        outages = ctx.notam_effects.outages_for(ap.runway) if ctx.notam_effects else {}
        lm = compute_landing_minima(ap, cat, outages, ctx.rules,
                                    ctx.aircraft.oma_family if ctx.aircraft else "", a.region)
        adjusted.append(lm.approach)
        ctx.landing_minima[lm.approach.label] = lm
        record.append({"approach": lm.approach.label, "status": lm.status.value, "reasons": list(lm.reasons),
                       "steps": [{"layer": s.layer, "text": s.text, "ref": s.ref, "h": s.height_ft, "v": s.vis_m,
                                  "eq": s.eq, "notams": _penalty_notams(ctx, ap.runway, s.eq)} for s in lm.steps],
                       "landing": [lm.approach.minimum_height_ft, lm.approach.minimum_visibility_m,
                                   lm.approach.vis_kind]})
    ctx.airport = replace(a, approaches=adjusted)
    ctx.flags["minima_calc"] = record
    # NOTAM id -> penalties it caused (shown on the NOTAM so the dispatcher sees why the minimum went up)
    pen: dict[str, list[dict]] = {}
    for rec in record:
        for st in rec["steps"]:
            for nid in st.get("notams") or []:
                pen.setdefault(nid, []).append({"approach": rec["approach"], "eq": st["eq"], "text": st["text"]})
    ctx.flags["notam_penalties"] = pen


def _obs_reference(data: Optional[AirportDataInput], now: datetime) -> datetime:
    """Reference time used to resolve DDHHMM groups: when the data was entered/retrieved."""
    return data.entered_at if data and data.entered_at else now


def _penalty_notams(ctx, runway: str, eq: str) -> list[str]:
    """NOTAM ids that reported ``eq`` unserviceable for ``runway`` (or without a runway)."""
    eff = ctx.notam_effects
    if not eq or eff is None:
        return []
    return [n.notam_id or "(no id)" for n in eff.equipment_notams.get(eq, [])
            if not n.runways or runway in n.runways]
