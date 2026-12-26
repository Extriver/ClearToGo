"""Time windows in which each airport is assessed.

OM-A 10.1.5.1.2 / 10.1.5.4 (rule OMA-10.1.5.4-01):
* Destination: at the ETA.
* Destination alternate: from 1 h before the earliest ETA to 1 h after the latest ETA at the alternate.
* Take-off alternate: from 1 h before to 1 h after the ETA at the take-off alternate (10.1.5.1.1).
* Departure: not defined by the OM-A - dispatcher-configured window (DEMO-WX-003).

A zero-length window (destination "at ETA") is represented as [t, t + 1 min].
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, Optional

from ..core.enums import AirportRole
from ..core.models import Flight
from ..rules.rule import RuleSet

POINT = timedelta(minutes=1)


def assessment_window(flight: Flight, role: AirportRole, rules: RuleSet, icao: str = "", isolated: bool = False
                      ) -> tuple[Optional[datetime], Optional[datetime], list[str], bool]:
    """Return (start, end, notes, assumed). ``assumed`` = period based on an assumption (input missing)."""
    notes: list[str] = []
    if role == AirportRole.DEPARTURE:
        if flight.etd is None:
            return None, None, ["ETD not provided - departure assessment time unknown"], False
        dep = "ETD" if flight.times_basis != "STD/STA" else "STD"
        notes.append(f"Departure assessed at {dep} {flight.etd:%H:%MZ} - no departure time window (operator).")
        return flight.etd, flight.etd + POINT, notes, False

    p = "OMA-10.1.5.4-01"
    if role == AirportRole.TAKEOFF_ALTERNATE:
        if flight.etd is None:
            return None, None, ["ETD not provided - take-off alternate period unknown"], False
        b = rules.param(p, "alternate_before_min")
        a = rules.param(p, "alternate_after_min")
        if b is None or a is None:
            return None, None, [f"Rule {p} not configured"], False
        if flight.takeoff_alternate_time_min:
            eta_alt = flight.etd + timedelta(minutes=flight.takeoff_alternate_time_min)
            notes.append(f"ETA at take-off alternate = ETD + {flight.takeoff_alternate_time_min} min; "
                         f"period ETA -{b} / +{a} min (OM-A 10.1.5.1.1).")
            return eta_alt - timedelta(minutes=b), eta_alt + timedelta(minutes=a), notes, False
        notes.append("Flight time to the take-off alternate not entered: period assumed from ETD -1 h to "
                     "ETD + 2 h (covers any alternate within 60 min) - enter the flight time for an exact period.")
        return flight.etd - timedelta(minutes=b), flight.etd + timedelta(minutes=60 + a), notes, True

    if role == AirportRole.EDTO_ALTERNATE:
        # operator 2026-11-16 (Q9): the EDTO validity period (window of suitability) is entered by the dispatcher
        if flight.etd is None:
            return None, None, ["ETD missing - EDTO alternate period unknown"], False
        # operator 2026-11-16: the WX window (period of validity, OM-A 10.5.1.7.3) of each EDTO alternate is entered
        # by the dispatcher and used exactly as entered
        win = flight.edto_alternate_windows.get(icao.upper())
        if win and len(win) == 2 and win[0] is not None and win[1] is not None and win[1] > win[0]:
            start, end = flight.etd + timedelta(minutes=win[0]), flight.etd + timedelta(minutes=win[1])
            notes.append(f"EDTO WX window as entered: {start:%d %H:%MZ} - {end:%d %H:%MZ} (OM-A 10.5.1.7.3).")
            return start, end, notes, False
        end = (flight.eta or flight.etd) + timedelta(minutes=60)
        notes.append("WX window not entered for this EDTO alternate: assumed from departure to arrival + 1 h (whole "
                     "flight) - enter the WX window.")
        return flight.etd, end, notes, True

    if role == AirportRole.ENROUTE_ALTERNATE:
        # 60-min en-route airport (not EDTO): WX window entered by the dispatcher, used exactly as entered
        if flight.etd is None:
            return None, None, ["ETD missing - en-route airport period unknown"], False
        win = flight.enroute_alternate_windows.get(icao.upper())
        if win and len(win) == 2 and win[0] is not None and win[1] is not None and win[1] > win[0]:
            start, end = flight.etd + timedelta(minutes=win[0]), flight.etd + timedelta(minutes=win[1])
            notes.append(f"60-min en-route airport WX window as entered: {start:%d %H:%MZ} - {end:%d %H:%MZ}.")
            return start, end, notes, False
        end = (flight.eta or flight.etd) + timedelta(minutes=60)
        notes.append("WX window not entered for this 60-min en-route airport: assumed from departure to arrival "
                     "+ 1 h (whole flight) - enter the WX window.")
        return flight.etd, end, notes, True

    if flight.eta is None:
        return None, None, ["ETA not provided - arrival assessment period unknown"], False

    if role == AirportRole.DESTINATION and isolated:
        b = rules.param("OMA-10.1.8.3-01", "isolated_wx_before_min", 120)
        a = rules.param("OMA-10.1.8.3-01", "isolated_wx_after_min", 120)
        notes.append(f"Isolated destination: weather assessed from ETA -{b} min to ETA +{a} min at landing minima "
                     "(OM-A 10.1.8.3).")
        return flight.eta - timedelta(minutes=b), flight.eta + timedelta(minutes=a), notes, False

    if role == AirportRole.DESTINATION:
        b = rules.param(p, "destination_before_min")
        a = rules.param(p, "destination_after_min")
        if b is None or a is None:
            return None, None, [f"Rule {p} not configured"], False
        start = flight.eta - timedelta(minutes=b)
        end = flight.eta + timedelta(minutes=a)
        if end <= start:
            end = start + POINT
        notes.append("Destination assessed at the ETA (OM-A 10.1.5.4)." if (a, b) == (0, 0)
                     else f"Destination period ETA -{b} / +{a} min.")
        return start, end, notes, False

    # destination / en-route / EDTO alternates
    b = rules.param(p, "alternate_before_min")
    a = rules.param(p, "alternate_after_min")
    if b is None or a is None:
        return None, None, [f"Rule {p} not configured"], False
    win = flight.alternate_eta_windows.get(icao.upper())
    if flight.etd and win and len(win) == 2 and win[0] is not None and win[1] is not None and win[1] >= win[0]:
        early, late = flight.etd + timedelta(minutes=win[0]), flight.etd + timedelta(minutes=win[1])
        start, end = early - timedelta(minutes=b), late + timedelta(minutes=a)
        notes.append(f"Alternate period (OM-A 10.1.5.1.2 / 10.1.5.4): {b} min before the earliest ETA "
                     f"{early:%H:%MZ} to {a} min after the latest ETA {late:%H:%MZ} = {start:%d %H:%MZ} - "
                     f"{end:%d %H:%MZ}.")
        return start, end, notes, False
    t = flight.alternate_times_min.get(icao.upper())
    if t:
        eta_alt = flight.eta + timedelta(minutes=t)
        notes.append(f"ETA at alternate = destination ETA + {t} min; period ETA -{b} / +{a} min "
                     "(OM-A 10.1.5.4).")
        return eta_alt - timedelta(minutes=b), eta_alt + timedelta(minutes=a), notes, False
    # operator 2026-11-16: the destination-alternate ETA is taken as the destination arrival time (ETA, or STA when
    # no estimate is entered); period = arrival -1 h to arrival +1 h (OM-A 10.1.5.1.2)
    arr = "ETA" if flight.times_basis != "STD/STA" else "STA"
    start, end = flight.eta - timedelta(minutes=b), flight.eta + timedelta(minutes=a)
    notes.append(f"Alternate period (OM-A 10.1.5.1.2, operator policy): destination {arr} {flight.eta:%H:%MZ} -{b} min "
                 f"to +{a} min = {start:%d %H:%MZ} - {end:%d %H:%MZ}.")
    return start, end, notes, False


def taf_periods(flight: Flight, rules: RuleSet, isolated: Callable[[str], bool] = lambda _c: False
                ) -> dict[str, tuple[datetime, datetime]]:
    """ICAO -> the whole period its TAF must cover (all its roles together), for choosing among several pasted /
    downloaded TAFs of one airport (operator 2026-12-26). Airports without a known period are left out."""
    from .flight_engine import flight_roles
    out: dict[str, tuple[datetime, datetime]] = {}
    for icao, role in flight_roles(flight):
        try:
            start, end, _n, _a = assessment_window(flight, role, rules, icao, isolated=isolated(icao))
        except Exception:  # noqa: BLE001 - the airport's own check reports a window problem
            continue
        if start is None or end is None:
            continue
        if icao in out:
            start, end = min(start, out[icao][0]), max(end, out[icao][1])
        out[icao] = (start, end)
    return out
