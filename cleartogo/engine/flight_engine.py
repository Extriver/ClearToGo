"""Flight-level assessment: orchestrates the airport assessments (OM-A Rev 41 logic).

Flight status = combination of the flight-level checks, the departure and the
destination. Alternates (destination and take-off) contribute through the
alternate requirement checks - an unsuitable alternate does not fail the
flight if the OM-A requirement is still satisfied by the other alternate(s).
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from .. import DISCLAIMER, ENGINE_VERSION
from ..core.enums import AirportRole, CheckCategory, Status, VerificationStatus, combine_status
from ..core.models import (
    AircraftType,
    AirportAssessment,
    AirportDataInput,
    AirportInfo,
    AppliedRule,
    CheckResult,
    Flight,
    FlightAssessment,
    utcnow,
)
from ..rules.rule import RuleSet
from .airport_engine import assess_airport, internal_error_check, oma_gate_checks
from .edto_approval import R_EDTO180, approved_180, diversion_distance, max_diversion_min

AirportLookup = Callable[[str], Optional[AirportInfo]]


def flight_roles(flight: Flight) -> list[tuple[str, AirportRole]]:
    roles: list[tuple[str, AirportRole]] = []
    if flight.departure:
        roles.append((flight.departure.upper(), AirportRole.DEPARTURE))
    if flight.destination:
        roles.append((flight.destination.upper(), AirportRole.DESTINATION))
    if flight.takeoff_alternate.strip():
        roles.append((flight.takeoff_alternate.strip().upper(), AirportRole.TAKEOFF_ALTERNATE))
    for alt in flight.alternates:
        if alt.strip():
            roles.append((alt.strip().upper(), AirportRole.DESTINATION_ALTERNATE))
    if flight.edto:
        for alt in flight.edto_alternates:
            if alt.strip():
                roles.append((alt.strip().upper(), AirportRole.EDTO_ALTERNATE))
    for alt in flight.enroute_alternates:
        if alt.strip():
            roles.append((alt.strip().upper(), AirportRole.ENROUTE_ALTERNATE))
    return roles


def _check_flight_data(flight: Flight, aircraft: Optional[AircraftType], rules: RuleSet) -> CheckResult:
    r = CheckResult(CheckCategory.FLIGHT_DATA, Status.VALID, rule_refs=["SYS-001", "OMA-2.3.3-01"])
    required = {
        "Flight number": flight.flight_number,
        "Flight date": flight.flight_date,
        "Departure airport": flight.departure,
        "Destination airport": flight.destination,
        "Aircraft type": flight.aircraft_type,
        "ETD": flight.etd,
        "ETA": flight.eta,
    }
    for name, val in required.items():
        if not val:
            r.status = Status.UNKNOWN
            r.missing_info.append(name)
    if r.missing_info:
        r.reasons.append("Missing flight data: " + ", ".join(r.missing_info) + ".")
    if flight.etd and flight.eta and flight.eta <= flight.etd:
        r.status = Status.INVALID
        r.reasons.append("ETA is not after ETD - flight times are inconsistent.")
    if flight.destination and flight.destination.upper() in [a.upper() for a in flight.alternates]:
        r.status = combine_status([r.status, Status.CONDITIONAL])
        r.reasons.append("Destination is also listed as an alternate.")
    if flight.aircraft_type and aircraft is None:
        r.details.append(f"Aircraft type '{flight.aircraft_type}' not found in the aircraft database.")
    fleet = rules.param("OMA-2.3.3-01", aircraft.oma_family) if aircraft and aircraft.oma_family else None
    if flight.registration and isinstance(fleet, list):
        if flight.registration.upper() in [x.upper() for x in fleet]:
            r.details.append(f"{flight.registration} is in the OM-A 2.3.3 approved list for {aircraft.oma_family}.")
        else:
            r.status = combine_status([r.status, Status.CONDITIONAL])
            r.reasons.append(f"Registration {flight.registration} not in the OM-A 2.3.3 approved list for "
                             f"{aircraft.oma_family} ({', '.join(fleet)}) - verify.")
    elif flight.registration and aircraft and aircraft.oma_family and aircraft.oma_family in (
            getattr(rules.get("OMA-2.3.3-01"), "parameters", None) or {}):
        # the approved list is empty or not a list (rules file edited by hand): the registration cannot be
        # verified - never pass it silently (security test 2026-12-11)
        r.status = combine_status([r.status, Status.CONDITIONAL])
        r.reasons.append(f"The OM-A 2.3.3 approved list for {aircraft.oma_family} is empty or not a list of "
                         f"registrations in the OM-A rules - verify {flight.registration}.")
    elif not flight.registration:
        r.details.append("Aircraft registration not entered.")
    if r.status == Status.VALID:
        r.reasons.append("Required flight data present and consistent.")
    return r


def _acceptable(a: AirportAssessment) -> Status:
    """How usable an alternate is: its implemented-checks status."""
    return a.implemented_checks_status


def _check_alternates(flight: Flight, rules: RuleSet, dest: Optional[AirportAssessment],
                      alts: list[AirportAssessment], dest_info: Optional[AirportInfo]) -> CheckResult:
    r = CheckResult(CheckCategory.ALTERNATE_REQ, Status.UNKNOWN,
                    rule_refs=["OMA-10.1.5.4-06", "OMA-10.1.5.4.1-01"])
    for x in r.rule_refs:
        rules.get(x)
    closed = dest.flags.get("closed") if dest else None
    required = (rules.param("OMA-10.1.5.4.1-01", "alternates_required_when_closed", 2) or 2) if closed else 1
    status_by = {a.icao: _acceptable(a) for a in alts}
    good = [i for i, s in status_by.items() if s == Status.VALID]
    cond = [i for i, s in status_by.items() if s == Status.CONDITIONAL]
    unknown = [i for i, s in status_by.items() if s == Status.UNKNOWN]
    bad = [i for i, s in status_by.items() if s == Status.INVALID]
    for i, s in status_by.items():
        r.details.append(f"Alternate {i}: implemented checks {s.value}")

    if closed:
        r.reasons.append("Destination considered CLOSED (OM-A 10.1.5.4.1): two destination alternates, both at "
                         "least at alternate minima, are required; fuel for the alternate requiring the greater "
                         "amount; dispatch must be authorised by the OCC Duty Manager.")
    usable = len(good) + len(cond)
    if alts and usable >= required:
        r.status = Status.CONDITIONAL if (closed or len(good) < required) else Status.VALID
        r.reasons.append(f"{usable} acceptable destination alternate(s) ({', '.join(good + cond)}); "
                         f"{required} required." + (" Alternates with conditions: " + ", ".join(cond) if cond else ""))
        if bad:
            r.details.append("Not acceptable: " + ", ".join(bad))
        return r
    if not alts:
        noalt = dest.flags.get("no_alternate") if dest else None
        if closed:
            r.status = Status.INVALID
            r.reasons.append("No destination alternate entered although the destination is considered closed.")
        elif noalt and noalt.get("status") == Status.VALID:
            r.status = Status.VALID
            r.reasons.append("Dispatch without destination alternate permitted (OM-A 10.1.5.4): " +
                             "; ".join(noalt.get("reasons", [])) + ".")
        elif dest_info and dest_info.isolated:
            r.status = Status.CONDITIONAL
            hours = rules.param(R_ISOL, "isolated_reserve_h")
            r.reasons.append("Isolated destination: no alternate required provided fuel for trip + "
                             + (f"{hours} h" if hours is not None else "the OM-A reserve (value not in the OM-A rules)")
                             + " at normal cruise consumption is carried (OM-A 10.1.5.4, 10.1.8.3) - verify fuel.")
        else:
            st = noalt.get("status") if noalt else Status.UNKNOWN
            r.status = Status.INVALID if st == Status.INVALID else Status.UNKNOWN
            r.reasons.append("No destination alternate entered. At least one is required unless the OM-A 10.1.5.4 "
                             "conditions are met" + (": " + "; ".join(noalt.get("reasons", [])) if noalt else "") + ".")
        return r
    if unknown:
        r.status = Status.UNKNOWN
        r.reasons.append(f"Alternate requirement cannot be confirmed: {usable} acceptable of {required} required; "
                         f"undetermined: {', '.join(unknown)}.")
    else:
        r.status = Status.INVALID
        r.reasons.append(f"Insufficient acceptable destination alternates: {usable} of {required} required "
                         f"(not acceptable: {', '.join(bad)}).")
    return r


def _check_takeoff_alternate(flight: Flight, rules: RuleSet, dep: Optional[AirportAssessment],
                             toalt: Optional[AirportAssessment]) -> CheckResult:
    r = CheckResult(CheckCategory.TAKEOFF_ALT_REQ, Status.UNKNOWN, rule_refs=["OMA-10.1.5.1.1-01"])
    rules.get("OMA-10.1.5.1.1-01")
    max_t = rules.param("OMA-10.1.5.1.1-01", "max_oei_time_min", 60) or 60
    lm = dep.flags.get("landing_minima_status") if dep else None
    if lm is None:
        # Operator 2026-11-16 (Q1): departure weather is assessed against the take-off RVR only, so the need for a
        # take-off alternate is the dispatcher's decision; an entered take-off alternate is still assessed.
        if toalt is None:
            r.status = Status.NOT_APPLICABLE
            r.reasons.append("No take-off alternate entered. Departure weather is assessed against the take-off RVR "
                             "only (operator policy); the take-off alternate decision (OM-A 10.1.5.1.1) rests with "
                             "the dispatcher.")
            return r
        statuses = [_acceptable(toalt)]
        if flight.takeoff_alternate_time_min is None:
            statuses.append(Status.UNKNOWN)
            r.reasons.append(f"Flight time to take-off alternate {toalt.icao} not entered (max {max_t} min OEI).")
        elif flight.takeoff_alternate_time_min > max_t:
            statuses.append(Status.INVALID)
            r.reasons.append(f"Take-off alternate {toalt.icao} at {flight.takeoff_alternate_time_min} min exceeds "
                             f"{max_t} min at single-engine cruise speed (OM-A 10.1.5.1.1).")
        r.status = combine_status(statuses)
        r.reasons.append(f"Take-off alternate {toalt.icao}: implemented checks {toalt.implemented_checks_status.value}.")
        return r
    if lm == Status.VALID:
        r.status = Status.VALID if toalt is None or _acceptable(toalt) != Status.INVALID else Status.CONDITIONAL
        r.reasons.append("Departure weather at or above landing minima - take-off alternate not required by "
                         "OM-A 10.1.5.1.1.")
        if toalt is not None:
            r.details.append(f"Take-off alternate {toalt.icao} entered: implemented checks "
                             f"{toalt.implemented_checks_status.value}.")
        return r
    if lm == Status.UNKNOWN:
        r.reasons.append("Cannot determine whether a take-off alternate is required (departure weather vs landing "
                         "minima UNKNOWN).")
        if toalt is not None:
            r.details.append(f"Take-off alternate {toalt.icao}: implemented checks {toalt.implemented_checks_status.value}.")
        return r
    # landing minima not met (INVALID) or only conditionally met
    need = "required" if lm == Status.INVALID else "may be required (departure weather conditional)"
    if toalt is None:
        r.status = Status.INVALID if lm == Status.INVALID else Status.CONDITIONAL
        r.reasons.append(f"Take-off alternate {need} (OM-A 10.1.5.1.1) but none entered. It must be within "
                         f"{max_t} min at single-engine cruise speed and be specified in the OFP.")
        return r
    statuses = [_acceptable(toalt)]
    if flight.takeoff_alternate_time_min is None:
        statuses.append(Status.UNKNOWN)
        r.reasons.append(f"Flight time to take-off alternate {toalt.icao} not entered (max {max_t} min OEI).")
    elif flight.takeoff_alternate_time_min > max_t:
        statuses.append(Status.INVALID)
        r.reasons.append(f"Take-off alternate {toalt.icao} at {flight.takeoff_alternate_time_min} min exceeds "
                         f"{max_t} min at single-engine cruise speed.")
    r.status = combine_status(statuses)
    r.reasons.append(f"Take-off alternate {need}: {toalt.icao} implemented checks "
                     f"{toalt.implemented_checks_status.value}.")
    return r


R_OPSPEC = "OMA-2.3.1-01"
R_EDTO_GEN = "OMA-10.5.1-01"
R_EDTO_ALT = "OMA-10.5.1.7-01"
R_EDTO_FUEL = "OMA-10.5.1.7.5-01"
R_EDTO_OPS = "OMA-10.5.2-01"


def _check_edto(flight: Flight, aircraft: Optional[AircraftType], rules: RuleSet,
                edto_alts: list[AirportAssessment]) -> CheckResult:
    r = CheckResult(CheckCategory.EDTO, Status.NOT_APPLICABLE,
                    rule_refs=[R_OPSPEC, R_EDTO_GEN, R_EDTO_ALT, R_EDTO_FUEL, R_EDTO_OPS])
    if not flight.edto:
        r.reasons.append("Flight not marked as EDTO.")
        return r
    for x in r.rule_refs:
        rules.get(x)
    st: list[Status] = []
    fam = aircraft.oma_family if aircraft else ""
    spec = rules.param(R_OPSPEC, fam) if fam else None
    if not isinstance(spec, dict):
        st.append(Status.UNKNOWN)
        r.reasons.append(f"No Operations Specifications EDTO data for aircraft type '{flight.aircraft_type or '-'}'.")
    else:
        regs = [x.upper() for x in (spec.get("edto_registrations") or [])]  # empty: no registration approved
        reg = flight.registration.upper()
        if not reg:
            st.append(Status.UNKNOWN)
            r.reasons.append("Registration not entered - EDTO approval is per aircraft (Ops Specs 2.3.1).")
            r.missing_info.append("Aircraft registration (EDTO approval).")
        elif reg not in regs:
            st.append(Status.INVALID)
            r.reasons.append(f"{reg} is NOT EDTO approved. Ops Specs (OM-A 2.3.1) EDTO {fam}: {', '.join(regs)}.")
        else:
            st.append(Status.VALID)
            r.details.append(f"{reg} EDTO approved (Ops Specs 2.3.1).")
        thr = spec.get("edto_threshold_min")
        if thr is None:  # Ops Specs value empty: the OM-A EDTO threshold (10.5.1), never a built-in value
            thr = rules.param("OMA-10.5.1-01", "threshold_min")
        mx = spec.get("edto_max_diversion_min")
        src = "Ops Specs 2.3.1"
        if reg in regs and approved_180(rules, reg):
            # operator statement 2026-12-06: approved for 180 min, OM-A not yet updated (OPR-EDTO180-001)
            mx, src = max_diversion_min(rules, fam, reg), f"operator statement, {R_EDTO180}"
            r.rule_refs.append(R_EDTO180)
            r.details.append(f"{reg} approved for EDTO {mx} min (operator statement 2026-12-06, {R_EDTO180} - OM-A "
                             "not yet updated).")
        chosen = {a.upper(): int(m) for a, m in flight.edto_alternate_minutes.items() if m}
        over = sorted(a for a, m in chosen.items() if a in {x.upper() for x in flight.edto_alternates}
                      and mx is not None and m > mx)
        if over:
            st.append(Status.INVALID)
            r.reasons.append(f"EDTO alternate(s) {', '.join(over)} planned with a {max(chosen[a] for a in over)} min "
                             f"circle - {reg or 'this aircraft'} is approved for {mx} min only ({src}).")
        planned = flight.edto_diversion_time_min
        if planned is None:
            st.append(Status.UNKNOWN)
            r.reasons.append("Planned maximum diversion time on the route not entered.")
            r.missing_info.append("EDTO planned maximum diversion time (from the CFP / route study).")
        elif mx is None:  # never 'within' an approval that is not in the rules (SYS-001)
            st.append(Status.UNKNOWN)
            r.reasons.append(f"Planned diversion time {planned} min: the approved maximum diversion time for "
                             f"{fam or 'this aircraft'} is not in the OM-A rules (Ops Specs 2.3.1) - cannot be checked.")
        elif planned > mx:
            st.append(Status.INVALID)
            r.reasons.append(f"Planned diversion time {planned} min exceeds the approved maximum {mx} min "
                             f"({src}).")
        else:
            st.append(Status.VALID)
            r.details.append(f"Planned diversion time {planned} min within approved {mx} min (threshold {thr} min)."
                             + (" Planned time does not exceed the threshold - EDTO rules may not apply."
                                if thr is not None and planned <= thr else ""))
        spd = (rules.param(R_EDTO_OPS, "diversion_speed_kt") or {}).get(fam)
        # distance of the circle each EDTO alternate is planned with (120 min unless 180 was chosen)
        used = {chosen.get(a.upper(), 120) for a in flight.edto_alternates} or {120}
        for m in sorted(used):
            dist, dsrc = diversion_distance(rules, fam, m)
            if dist:
                r.details.append(f"Area of operation: maximum diversion distance {dist:.0f} NM at {spd} kt OEI "
                                 f"diversion speed ({dsrc}).")
            else:
                r.details.append(f"Maximum diversion distance for {m} min unknown: {dsrc}.")
    no_window = [a for a in flight.edto_alternates if a.upper() not in flight.edto_alternate_windows]
    if no_window:
        st.append(Status.CONDITIONAL)
        r.reasons.append(f"WX window not entered for EDTO alternate(s) {', '.join(no_window)} - assessed over the whole "
                         "flight; enter the WX window.")
    if not edto_alts:
        st.append(Status.INVALID)
        r.reasons.append("No EDTO en-route alternate entered - alternates must be selected for every EDTO segment "
                         "(OM-A 10.5.1.7).")
    decisions = [edto_alternate_decision(a) for a in edto_alts]
    for d in decisions:
        st.append(d["status"])
        r.reasons.append(f"{d['icao']} ({d['window']}): {d['decision']}")
        r.reasons.append(f"{d['icao']} checks: " + " | ".join(f"{k} {v.value}" for k, v in d["checks"].items()))
        if d["required"]:
            r.reasons.append(f"{d['icao']} required: {d['required']}")
        r.reasons += [f"{d['icao']} {x}" for x in d["taf_lines"]]
        if d["action"]:
            r.reasons.append(f"{d['icao']}: {d['action']}")
        if d["to_check"]:
            r.reasons.append(f"{d['icao']} also check (OM-A 10.5.1.7.1): " + "; ".join(d["to_check"]))
    # headline verdict: approval, diversion time and every declared EDTO alternate in its WX window
    # (the dispatcher checklist below is always to be confirmed and is not part of this verdict)
    pre = combine_status(st) if st else Status.UNKNOWN
    bad = [d["icao"] for d in decisions if d["status"] == Status.INVALID]
    unk = [d["icao"] for d in decisions if d["status"] == Status.UNKNOWN]
    if pre == Status.INVALID:
        why = (f"{', '.join(bad)} NOT usable as EDTO alternate - select another alternate or re-route" if bad
               else "EDTO requirement not met - see below")
        verdict = f"NO-GO for EDTO: {why} (OM-A 10.5)."
    elif pre == Status.UNKNOWN:
        why = f"{', '.join(unk)} cannot be assessed" if unk else "information missing - see below"
        verdict = f"EDTO CANNOT BE CONFIRMED: {why}."
    else:
        verdict = ("GO for EDTO: all EDTO alternates meet the EDTO dispatch weather minima in their WX windows "
                   "(OM-A 10.5.1.7.2)" + (" - see the items to check." if pre == Status.CONDITIONAL else "."))
    r.reasons.insert(0, verdict)
    fuel = rules.get(R_EDTO_FUEL)
    st.append(Status.CONDITIONAL)
    fp = (fuel.parameters if fuel else {}) or {}
    q = lambda k, unit: f"{fp[k]}{unit}" if fp.get(k) is not None else "?"  # noqa: E731
    r.reasons.append("Dispatcher to confirm (not computed by this application): ETPs and Critical Point determined; "
                     "critical fuel scenario per OM-A 10.5.1.7.5 (CP to alternate worst case, "
                     f"{q('holding_min', ' min')} hold at {q('holding_ft', ' ft')}, APU, {q('wind_error_pct', '%')} "
                     f"wind error, icing allowance, {q('deterioration_pct', '%')} deterioration); EDTO maintenance "
                     "release / service check and MEL EDTO provisos; communication and navigation facilities "
                     "(10.5.1.7.4).")
    if fuel and fam:
        oei = (fuel.parameters.get("icing_oei_pct") or {}).get(fam)
        two = (fuel.parameters.get("icing_two_eng_pct") or {}).get(fam)
        if oei is not None:
            r.details.append(f"{fam} icing fuel allowance: OEI +{oei}%, two-engine +{two}%.")
    r.status = combine_status(st)
    return r


def edto_alternate_decision(a: AirportAssessment) -> dict:
    """Decision for one EDTO en-route alternate per OM-A 10.5.1.7.1 / 10.5.1.7.2.

    Decisive: TAF ceiling / visibility against the EDTO dispatch minima during the whole WX window.
    Any check that is NOT met (weather, crosswind, NOTAM closure, RFF, hours, authorisation) -> NOT USABLE.
    Items without data (e.g. NOTAMs not pasted, RFF not recorded) are listed to check, not hidden."""
    wx = a.check(CheckCategory.WEATHER)
    window = (f"WX window {a.window_start:%d %H%MZ}-{a.window_end:%H%MZ}" if a.window_start and a.window_end
              else "WX window unknown")
    required = ""
    taf_lines: list[str] = []
    if wx:
        required = next((x.split(": ", 1)[1] for x in wx.details if x.startswith("Minima applied")), "")
        taf_lines = [x for x in wx.reasons if x.startswith(("TAF", "METAR"))]
        taf_lines += [x for x in wx.details if x.startswith("TAF ") and not x.startswith("TAF application")]
    blocking = [c for c in a.checks if c.status == Status.INVALID]
    action = ""
    to_check = _edto_items_to_check(a, wx)
    if blocking:
        status = Status.INVALID
        why = ["TAF below the EDTO dispatch minima in the WX window" if c is wx else
               f"{c.title}: {c.reasons[0] if c.reasons else 'not met'}" for c in blocking]
        decision = "NOT USABLE as EDTO alternate - " + "; ".join(why)
    elif wx is None or wx.status == Status.UNKNOWN:
        status = Status.UNKNOWN
        decision = "CANNOT BE ASSESSED"
        txt = " ".join(wx.reasons) if wx else ""
        if "No planning minima" in txt:
            action = ("enter the planned approach on the EDTO alternate row (CAT I or NPA/circling, runway, DH/MDH ft, "
                      "visibility m) - the EDTO minima are DH/MDH and visibility plus the OM-A increments.")
        elif wx and wx.reasons:
            action = wx.reasons[0]
    else:
        status = Status.CONDITIONAL if (to_check or wx.status == Status.CONDITIONAL) else Status.VALID
        decision = "USABLE as EDTO alternate - TAF meets the EDTO dispatch minima for the whole WX window."
        if wx.status == Status.CONDITIONAL:
            taf_lines += [x for x in wx.reasons if x not in taf_lines]
    parts = {}
    for name, cat in (("Weather", CheckCategory.WEATHER), ("Approach", CheckCategory.APPROACH),
                      ("NOTAM", CheckCategory.NOTAM)):
        c = a.check(cat)
        parts[name] = c.status if c else Status.UNKNOWN
    parts["Overall"] = status
    return {"icao": a.icao, "window": window, "status": status, "decision": decision, "required": required,
            "taf_lines": taf_lines, "to_check": to_check, "action": action, "checks": parts}


_NOT_A_CAVEAT = ("Runway(s) available", "Wind within limits", "Available approach", "Take-off / landing performance")


def _edto_items_to_check(a: AirportAssessment, wx) -> list[str]:
    """Short list of the 10.5.1.7.1 items that could not be confirmed from the data supplied."""
    out: list[str] = []
    for c in a.checks:
        if c is wx or c.status not in (Status.UNKNOWN, Status.CONDITIONAL):
            continue
        cat = c.category
        if cat == CheckCategory.NOTAM and c.status == Status.UNKNOWN and not a.notam_items:
            out.append("NOTAMs / SNOWTAMs not pasted (field conditions)")
        elif cat == CheckCategory.RFF and c.status == Status.UNKNOWN:
            out.append("RFF category not recorded (en-route alternate minimum category: OM-A 10.1.4.2)")
        elif cat == CheckCategory.APPROACH and c.status == Status.UNKNOWN and wx and wx.status == Status.UNKNOWN:
            continue  # covered by the 'enter the planned approach' action
        else:
            caveats = [x for x in c.reasons if not x.startswith(_NOT_A_CAVEAT)]
            if caveats:
                out.append(f"{c.title}: {caveats[0]}")
            elif c.status == Status.UNKNOWN:
                out.append(f"{c.title}: {c.reasons[0] if c.reasons else 'unknown'}")
    return out


def _apply_note1(dest: Optional[AirportAssessment], alts: list[AirportAssessment], rules: RuleSet) -> None:
    """OM-A 10.1.7.4: a destination TEMPO/PROB below minima 'may be disregarded on the condition of note 1'.

    Note 1(b) - two separate runways, available by NOTAM, each with an operational precision approach at the filed
    alternate - is verified here (every destination alternate entered). Note 1(a) - 30 min additional fuel - cannot
    be computed and stays a dispatcher confirmation. If (b) is not met the deterioration applies (INVALID)."""
    if dest is None or not dest.flags.get("note1_groups"):
        return
    wx = dest.check(CheckCategory.WEATHER)
    if wx is None:
        return
    rules.get("OMA-10.1.7.4-01")
    groups = ", ".join(dest.flags["note1_groups"])
    if not alts:
        ok, lines = False, ["no destination alternate entered"]
    else:
        ok, lines = True, []
        for a in alts:
            pr = a.flags.get("precision_runways")
            if pr is None:
                ok = False
                lines.append(f"{a.icao}: approach data not available")
            elif len(pr) >= 2:
                lines.append(f"{a.icao}: {len(pr)} separate runways with an operational precision approach "
                             f"({', '.join(pr)})")
            else:
                ok = False
                lines.append(f"{a.icao}: only {len(pr)} separate runway(s) with an operational precision approach"
                             + (f" ({', '.join(pr)})" if pr else ""))
    if ok:
        wx.reasons.append(f"OM-A 10.1.7.4 note 1(b) MET at the filed alternate(s): {'; '.join(lines)}. Still required: "
                          f"note 1(a) 30 min additional fuel and dual approval to disregard [{groups}].")
    else:
        wx.status = Status.INVALID
        wx.reasons.append(f"OM-A 10.1.7.4 note 1(b) NOT MET ({'; '.join(lines)}) - the persistent deterioration "
                          f"[{groups}] cannot be disregarded and applies at the destination.")
        dest.flags["closed"] = True
    dest.status = combine_status(c.status for c in dest.checks)
    dest.implemented_checks_status = combine_status(c.status for c in dest.checks if not c.pending_implementation)


R_FUEL = "OMA-10.1.8.2-01"
R_TANKER = "OMA-10.1.8.2-02"
R_ISOL = "OMA-10.1.8.3-01"


def _check_fuel(flight: Flight, aircraft: Optional[AircraftType], rules: RuleSet,
                dest: Optional[AirportAssessment], dest_info: Optional[AirportInfo],
                alts: list[AirportAssessment]) -> CheckResult:
    """Verify the OFP fuel figures entered by the dispatcher against OM-A 10.1.8 (fuel is not computed here)."""
    r = CheckResult(CheckCategory.FUEL, Status.VALID, rule_refs=[R_FUEL])
    rules.get(R_FUEL)
    f = {k: v for k, v in (flight.fuel or {}).items() if v}
    p = lambda k: rules.param(R_FUEL, k)  # noqa: E731  (no built-in values: an empty one = UNKNOWN, SYS-001)
    st: list[Status] = []

    def _missing(what: str) -> None:
        st.append(Status.UNKNOWN)
        r.reasons.append(f"{what} is not in the OM-A rules (10.1.8.2) - this part of the fuel cannot be checked.")
    if not f:
        r.status = Status.UNKNOWN
        r.reasons.append("OFP fuel figures not entered - fuel policy (OM-A 10.1.8) not assessed.")
        r.missing_info.append("OFP fuel figures (block, taxi, trip, contingency, alternate, final reserve, "
                              "additional, extra).")
        return r
    missing = [k for k in ("block", "taxi", "trip", "final_reserve") if k not in f]
    if missing:
        st.append(Status.UNKNOWN)
        r.reasons.append("Missing OFP fuel figures: " + ", ".join(m.replace("_", " ") for m in missing) + ".")
    trip, taxi, block = f.get("trip", 0), f.get("taxi", 0), f.get("block", 0)
    cont, alt, fr = f.get("contingency", 0), f.get("alternate", 0), f.get("final_reserve", 0)
    add, extra, hff, cff = f.get("additional", 0), f.get("extra", 0), f.get("holding_ff"), f.get("cruise_ff")
    hold = (lambda m: hff * m / 60.0) if hff else None
    pct, c_min, fr_min, na_min = (p("contingency_pct"), p("contingency_min_hold_min"), p("final_reserve_hold_min"),
                                  p("no_alternate_hold_min"))
    if not hff:
        mins = " / ".join(f"{m} min" for m in (c_min, na_min, fr_min) if m is not None)
        r.details.append(f"Holding fuel flow not entered - holding-time minima ({mins or 'none in the rules'}) cannot "
                         "be verified exactly.")

    # contingency: a percentage of trip, at least a holding time (both from the OM-A rules)
    if trip:
        if pct is None:
            _missing("The contingency percentage of trip fuel")
        else:
            need = trip * pct / 100.0
            basis = f"{pct}% of trip = {need:.0f} kg"
            if hold and c_min is not None:
                h5 = hold(c_min)
                if h5 > need:
                    need, basis = h5, f"{c_min} min holding = {h5:.0f} kg (more than {pct}% of trip)"
            if cont + 0.5 < need:
                st.append(Status.INVALID)
                r.reasons.append(f"Contingency fuel {cont} kg below the OM-A minimum ({basis}).")
            else:
                r.details.append(f"Contingency {cont} kg >= {basis}.")
        if c_min is None:
            _missing("The contingency minimum holding time")
        elif not hold:
            st.append(Status.CONDITIONAL)
            r.reasons.append(f"Confirm contingency is at least {c_min} min holding (holding fuel flow not entered).")
    # final reserve: holding time
    if fr and hold:
        if fr_min is None:
            _missing("The final reserve holding time")
        else:
            h30 = hold(fr_min)
            if fr + 0.5 < h30:
                st.append(Status.INVALID)
                r.reasons.append(f"Final reserve {fr} kg below {fr_min} min holding ({h30:.0f} kg).")
            else:
                r.details.append(f"Final reserve {fr} kg >= {fr_min} min holding ({h30:.0f} kg).")
    # alternate / no alternate / isolated
    no_alt_hold = 0.0
    isolated = bool(dest_info and dest_info.isolated)
    if alts:
        if not alt:
            st.append(Status.INVALID)
            r.reasons.append("Destination alternate entered but no alternate fuel in the OFP figures.")
        else:
            r.details.append(f"Alternate fuel {alt} kg"
                             + (" - must cover the alternate requiring the greater amount (two alternates)."
                                if len(alts) > 1 else "."))
        if dest and dest.flags.get("closed") and len(alts) > 1:
            st.append(Status.CONDITIONAL)
            r.reasons.append("Destination considered closed with two alternates: confirm alternate fuel is for the "
                             "alternate requiring the greater amount (OM-A 10.1.5.4.1 / 10.1.8.2).")
    elif isolated:
        rules.get(R_ISOL)
        r.rule_refs.append(R_ISOL)
        reserve = block - taxi - trip if block and trip else None
        hours = rules.param(R_ISOL, "isolated_reserve_h")
        if hours is None:  # not in the OM-A rules: never a built-in value (SYS-001)
            st.append(Status.UNKNOWN)
            r.reasons.append("Isolated destination: the reserve time (hours at normal cruise consumption) is not in "
                             "the OM-A rules (10.1.8.3) - fuel cannot be checked.")
        elif cff and reserve is not None:
            need = cff * hours
            if reserve + 0.5 < need:
                st.append(Status.INVALID)
                r.reasons.append(f"Isolated destination: total reserve {reserve} kg below {hours} h at normal cruise "
                                 f"consumption ({need:.0f} kg) (OM-A 10.1.8.3).")
            else:
                r.details.append(f"Isolated destination: total reserve {reserve} kg >= {hours} h cruise ({need:.0f} kg).")
        else:
            st.append(Status.UNKNOWN)
            r.reasons.append(f"Isolated destination: enter the normal cruise fuel flow to verify the {hours} h "
                             "reserve (OM-A 10.1.8.3).")
    else:
        if na_min is None:
            _missing("The holding time required without a destination alternate")
        elif hold:
            no_alt_hold = hold(na_min)
            if add + extra + 0.5 < no_alt_hold:
                st.append(Status.INVALID)
                r.reasons.append(f"No destination alternate: reserve must include {na_min} min holding "
                                 f"({no_alt_hold:.0f} kg) - additional + extra fuel is only {add + extra} kg.")
            else:
                r.details.append(f"No alternate: {na_min} min holding ({no_alt_hold:.0f} kg) covered by "
                                 "additional/extra.")
        else:
            st.append(Status.CONDITIONAL)
            r.reasons.append(f"No destination alternate: confirm the reserve includes {na_min} min holding above "
                             "the destination (OM-A 10.1.8.2).")
    # additional fuel
    r.details.append("Additional fuel (critical engine-failure / depressurisation scenario) is taken from the OFP"
                     + (f": {add} kg." if add else " - none entered (only required if not covered by other "
                                                   "portions)."))
    if flight.edto:
        st.append(Status.CONDITIONAL)
        r.reasons.append("EDTO: confirm the critical fuel scenario (OM-A 10.5.1.7.5) is covered by the OFP fuel.")
    # block fuel vs minimum required
    if block and trip:
        minimum = taxi + trip + cont + alt + fr + add
        if block + 0.5 < minimum:
            st.append(Status.INVALID)
            r.reasons.append(f"Block fuel {block} kg is below the required minimum {minimum} kg (taxi {taxi} + trip "
                             f"{trip} + contingency {cont} + alternate {alt} + final reserve {fr} + additional {add}).")
        else:
            r.details.append(f"Block fuel {block} kg >= required minimum {minimum} kg (margin {block - minimum} kg; "
                             f"extra entered {extra} kg).")
    # tankering
    if flight.fuel_tankering:
        rules.get(R_TANKER)
        r.rule_refs.append(R_TANKER)
        fam = aircraft.oma_family if aircraft else ""
        tp = lambda k: rules.param(R_TANKER, k) or {}  # noqa: E731

        def tv(k):
            v = rules.param(R_TANKER, k)
            return "?" if v is None else v
        st.append(Status.CONDITIONAL)
        r.reasons.append(
            "Fuel tankering (OM-A 10.1.8.2): check the OM-A tankering policy; limited to "
            f"{tp('landing_weight_margin_kg').get(fam, '?')} kg below the restricted landing weight; on every "
            f"flight (operator 2026-12-20): destination OAT below {tv('oat_not_recommended_c')} degC not recommended, below "
            f"{tv('oat_not_permitted_c')} degC not permitted unless a minimum refuel of "
            f"{tp('min_refuel_t').get(fam, '?')} t is expected. Approx. {tp('burn_pct_per_hour').get(fam, '?')}% per "
            "hour of the tankered fuel is burned. See the destination Temperature tab for the landing OAT.")
        tank_rule = rules.get(R_TANKER)
        if tank_rule and tank_rule.description:
            r.details.append(f"OM-A 10.1.8.2 tankering policy (rules file): {tank_rule.description}")
    r.status = combine_status(st) if st else Status.VALID
    if r.status == Status.VALID:
        r.reasons.insert(0, "OFP fuel figures meet the OM-A 10.1.8 policy.")
    return r


def _check_oma_coverage(rules: RuleSet) -> CheckResult:
    r = CheckResult(CheckCategory.OMA, Status.UNKNOWN, title="OM-A sections not yet implemented",
                    rule_refs=["PH-OMA-GEN-001"], pending_implementation=True)
    rule = rules.get("PH-OMA-GEN-001")
    r.reasons.append(rule.description if rule else "OM-A coverage incomplete.")
    if rule:
        r.missing_info.append(rule.required_information)
    return r


def assess_flight(
    flight: Flight,
    airport_lookup: AirportLookup,
    aircraft: Optional[AircraftType],
    data_by_icao: dict[str, AirportDataInput],
    rules: RuleSet,
    now: Optional[datetime] = None,
) -> FlightAssessment:
    """Run a full flight assessment. Pure function of its inputs (plus ``now``)."""
    now = now or utcnow()
    rules.reset_usage()

    airports: list[AirportAssessment] = []
    infos: dict[str, Optional[AirportInfo]] = {}
    for icao, role in flight_roles(flight):
        info = infos.setdefault(icao, airport_lookup(icao))
        airports.append(assess_airport(flight, role, icao, info, aircraft, data_by_icao.get(icao), rules, now))

    dep = next((a for a in airports if a.role == AirportRole.DEPARTURE), None)
    dest = next((a for a in airports if a.role == AirportRole.DESTINATION), None)
    toalt = next((a for a in airports if a.role == AirportRole.TAKEOFF_ALTERNATE), None)
    alts = [a for a in airports if a.role == AirportRole.DESTINATION_ALTERNATE]
    edto_alts = [a for a in airports if a.role == AirportRole.EDTO_ALTERNATE]
    flight_checks: list[CheckResult] = []
    try:
        _apply_note1(dest, alts, rules)
    except Exception as exc:  # a rule value of the wrong kind: UNKNOWN, never a crash or a pass
        flight_checks.append(internal_error_check("_apply_note1", exc))

    dest_info = infos.get(flight.destination.upper()) if flight.destination else None
    for fn, args in ((_check_flight_data, (flight, aircraft, rules)),
                     (_check_takeoff_alternate, (flight, rules, dep, toalt)),
                     (_check_alternates, (flight, rules, dest, alts, dest_info)),
                     (_check_edto, (flight, aircraft, rules, edto_alts)),
                     (_check_fuel, (flight, aircraft, rules, dest, dest_info, alts)),
                     (_check_oma_coverage, (rules,))):
        try:
            flight_checks.append(fn(*args))
        except Exception as exc:
            flight_checks.append(internal_error_check(fn.__name__, exc))
    flight_checks[:0] = oma_gate_checks(rules)
    primary = [a for a in (dep, dest) if a is not None]
    status = combine_status([c.status for c in flight_checks] + [a.status for a in primary])
    implemented = combine_status([c.status for c in flight_checks if not c.pending_implementation] +
                                 [a.implemented_checks_status for a in primary])

    applied: list[AppliedRule] = []
    non_operational = False
    for rid in list(rules.used):
        rule = rules.get(rid)
        if rule is None:
            continue
        applied.append(AppliedRule(rule.rule_id, rule.title, rule.source_type.value, rule.reference,
                                   rule.revision or "-", rule.verification_status.value))
        if not rule.verification_status.is_operational:
            non_operational = True
    uses_demo = non_operational or flight.is_demo or any(a.is_demo_data for a in airports) or bool(
        aircraft and aircraft.is_demo)

    disclaimers = [DISCLAIMER]
    if uses_demo:
        kinds = sorted({r.verification_status for r in applied
                        if r.verification_status not in (VerificationStatus.VERIFIED.value,
                                                         VerificationStatus.SYSTEM.value)})
        disclaimers.append("This assessment uses demonstration data and/or rules that are not verified "
                           f"({', '.join(kinds)}). It is NOT an operational approval.")
    if getattr(rules, "warnings", None):
        disclaimers.append("RULE BASE WARNING - check the Operational Rules page before relying on this result: "
                           + "; ".join(rules.warnings[:8])
                           + (f"; and {len(rules.warnings) - 8} more" if len(rules.warnings) > 8 else ""))
    return FlightAssessment(
        flight=flight, status=status, implemented_checks_status=implemented, generated_at=now,
        engine_version=ENGINE_VERSION, flight_checks=flight_checks, airports=airports, rules_applied=applied,
        uses_demo_content=uses_demo, disclaimers=disclaimers,
    )
