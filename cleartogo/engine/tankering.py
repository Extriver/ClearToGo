"""Fuel tankering - destination temperature at landing (operator 2026-12-20).

The OM-A tankering rule (``R_TANKER``) gives the destination OAT limits (may be considered above the first value,
not recommended below it, not permitted below the second, with a minimum-refuel exception) and, by operator decision,
applies them on every flight and warns of visible moisture at the destination. Every value is read from the rule;
nothing is built in (SYS-001).

Where the temperature at landing comes from, in this order:
  1. the value the dispatcher entered (e.g. from the OFP / weather briefing);
  2. the hourly model forecast downloaded for the airport position (rule OPR-TMP-001) - interpolated between the two
     forecast hours around the landing time, never extrapolated;
  3. none -> UNKNOWN (never 'allowed').
The TAF max / min temperature groups (TX / TN) can settle the question on their own: a TAF minimum above the limit
(the whole TAF period is warmer), or a TAF maximum below the 'not permitted' limit. The METAR temperature is shown on
the timeline as 'now' only. Display / advice only: the result does not change the flight status.
Pure (no Qt / DB / network).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from ..core.enums import Status
from ..parsers.common import resolve_day_time
from ..parsers.metar import parse_metar
from ..parsers.taf import parse_taf

R_TANKER = "OMA-10.1.8.2-02"
R_TMP = "OPR-TMP-001"
_TXN = re.compile(r"^T(?P<k>[XN])(?P<m>M?)(?P<t>\d{2})/(?P<d>\d{2})(?P<h>\d{2})Z$")


@dataclass
class TempPoint:
    time: datetime
    temp_c: float
    source: str  # 'METAR' / 'TAF max' / 'TAF min'


@dataclass
class ModelForecast:
    """Hourly forecast for the airport position (downloaded, OPR-TMP-001)."""
    series: list[tuple[datetime, float]]
    source: str = ""
    updated_at: Optional[datetime] = None


@dataclass
class TankeringResult:
    status: Status
    verdict: str
    landing_time: Optional[datetime]
    oat_c: Optional[float] = None
    oat_source: str = ""
    points: list[TempPoint] = field(default_factory=list)
    series: list[tuple[datetime, float]] = field(default_factory=list)
    limits: tuple[Optional[float], Optional[float]] = (None, None)  # (not recommended below, not permitted below)
    moisture: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)  # other conditions of the rule, to confirm
    rule_refs: list[str] = field(default_factory=list)


def taf_temperatures(taf_raw: str, reference: Optional[datetime] = None) -> list[TempPoint]:
    """TAF TX / TN groups as dated points (resolved against the TAF validity)."""
    if not taf_raw.strip():
        return []
    taf = parse_taf(taf_raw, reference=reference)
    ref = taf.valid_from or taf.issued_at
    out = []
    for tok in taf.temperature_groups:
        m = _TXN.match(tok)
        if not m or ref is None:
            continue
        try:
            t = resolve_day_time(int(m["d"]), int(m["h"]), 0, ref)
        except ValueError:
            continue
        temp = -int(m["t"]) if m["m"] else int(m["t"])
        out.append(TempPoint(t, float(temp), "TAF max" if m["k"] == "X" else "TAF min"))
    return sorted(out, key=lambda p: p.time)


def interpolate(series: list[tuple[datetime, float]], at: datetime) -> Optional[float]:
    """Value at ``at`` between the two forecast times around it (linear); None outside the forecast."""
    pts = sorted(series)
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t0 <= at <= t1:
            if t1 == t0:
                return v0
            return round(v0 + (v1 - v0) * (at - t0).total_seconds() / (t1 - t0).total_seconds(), 1)
    if pts and pts[-1][0] == at:
        return pts[-1][1]
    return None


def visible_moisture(taf_raw: str, metar_raw: str, start: datetime, end: datetime, codes: list[str],
                     reference: Optional[datetime] = None) -> list[str]:
    """TAF groups in force in [start, end] (and the METAR) that forecast / report one of ``codes``."""
    want = {c.upper() for c in codes}
    out: list[str] = []
    if taf_raw.strip():
        taf = parse_taf(taf_raw, reference=reference or start)
        for p in taf.periods_overlapping(start, end):
            cond = p.change_conditions if p.is_temporary and p.change_conditions else p.conditions
            hits = [w.raw for w in cond.weather if not w.recent and set(w.phenomena) & want]
            if hits:
                label = p.kind or p.source_label
                out.append(f"TAF {label} {p.start:%d/%H%MZ}-{p.end:%d/%H%MZ}: {' '.join(dict.fromkeys(hits))}")
    if metar_raw.strip():
        m = parse_metar(metar_raw, reference=reference or start)
        hits = [w.raw for w in m.weather if not w.recent and set(w.phenomena) & want]
        if hits:
            when = f" {m.observed_at:%d/%H%MZ}" if m.observed_at else ""
            out.append(f"METAR{when} (now): {' '.join(hits)}")
    return list(dict.fromkeys(out))


def assess_tankering(rules, family: str, landing_time: Optional[datetime], window: tuple, taf_raw: str,
                     metar_raw: str, forecast: Optional[ModelForecast], manual_oat: Optional[float],
                     reference: Optional[datetime] = None) -> TankeringResult:
    """``reference`` dates the TAF / METAR groups (the calculation time; default the landing time)."""
    reference = reference or landing_time
    res = TankeringResult(Status.UNKNOWN, "", landing_time, rule_refs=[R_TANKER])
    rule = rules.get(R_TANKER) if rules is not None else None
    if rule is None:
        res.verdict = "Tankering rule not in the OM-A rules on this computer - not assessed."
        return res
    p = lambda k: rules.param(R_TANKER, k)  # noqa: E731
    lo_rec, lo_perm = p("oat_not_recommended_c"), p("oat_not_permitted_c")
    res.limits = (lo_rec, lo_perm)
    refuel = (p("min_refuel_t") or {}).get(family)
    res.items = [str(x) for x in (p("other_conditions") or [])]
    # timeline points
    res.points = taf_temperatures(taf_raw, reference)
    if metar_raw.strip():
        m = parse_metar(metar_raw, reference=reference)
        if m.temperature_c is not None and m.observed_at:
            res.points.append(TempPoint(m.observed_at, float(m.temperature_c), "METAR"))
    res.points.sort(key=lambda x: x.time)
    if forecast is not None:
        res.series = sorted(forecast.series)
        res.rule_refs.append(R_TMP)
    # visible moisture (operator 2026-12-20)
    codes = p("visible_moisture_codes")
    start, end = window if window and window[0] and window[1] else (
        (landing_time - timedelta(hours=1), landing_time + timedelta(hours=1)) if landing_time else (None, None))
    if codes and start and end:
        res.moisture = visible_moisture(taf_raw, metar_raw, start, end, list(codes), reference)
    elif not codes:
        res.reasons.append("Visible-moisture warning not configured in the tankering rule.")
    if lo_rec is None or lo_perm is None:
        res.verdict = "Destination OAT limits are not in the OM-A tankering rule - not assessed."
        return res
    if landing_time is None:
        res.verdict = "Landing time unknown - the temperature at landing cannot be determined."
        return res
    # the temperature at landing
    if manual_oat is not None:
        res.oat_c, res.oat_source = float(manual_oat), "entered by the dispatcher"
    elif forecast is not None:
        v = interpolate(forecast.series, landing_time)
        if v is not None:
            upd = f", updated {forecast.updated_at:%d %b %H%MZ}" if forecast.updated_at else ""
            res.oat_c, res.oat_source = v, f"model forecast ({forecast.source}{upd})"
        else:
            res.reasons.append("The downloaded forecast does not cover the landing time.")
    taf = parse_taf(taf_raw, reference=reference) if taf_raw.strip() else None
    covers = bool(taf and taf.valid_from and taf.valid_to and taf.valid_from <= landing_time <= taf.valid_to)
    tn = [x.temp_c for x in res.points if x.source == "TAF min"]
    tx = [x.temp_c for x in res.points if x.source == "TAF max"]
    decided = None
    if covers and tn and min(tn) > lo_rec:
        decided = (Status.VALID, f"TAF minimum temperature {min(tn):g} °C is above {lo_rec:g} °C for the whole "
                                 "TAF period")
    elif covers and tx and max(tx) < lo_perm:
        decided = (Status.INVALID, f"TAF maximum temperature {max(tx):g} °C is below {lo_perm:g} °C for the "
                                   "whole TAF period")
    if res.oat_c is not None and covers and tn and tx and not (min(tn) - 1 <= res.oat_c <= max(tx) + 1):
        res.reasons.append(f"The landing OAT {res.oat_c:g} °C ({res.oat_source}) is outside the TAF range "
                           f"{min(tn):g} to {max(tx):g} °C - check it.")
    exception = (f" Exception (crew decision): a minimum refuel of {refuel:g} t expected for the next flight."
                 if isinstance(refuel, (int, float)) else "")
    if decided:
        res.status, why = decided
        if res.oat_c is None:
            res.oat_source = "TAF max / min"
    else:
        why = ""
        if res.oat_c is None:
            res.verdict = ("Temperature at landing unknown - download the forecast or enter the expected landing "
                           "OAT.")
            res.status = Status.UNKNOWN
            return res
        if res.oat_c > lo_rec:
            res.status = Status.VALID
        elif res.oat_c < lo_perm:
            res.status = Status.INVALID
        else:
            res.status = Status.CONDITIONAL
        why = f"OAT at landing {res.oat_c:g} °C ({res.oat_source})"
    text = {Status.VALID: f"Tankering may be considered: {why} - above {lo_rec:g} °C.",
            Status.CONDITIONAL: f"Tankering NOT RECOMMENDED: {why} - {lo_rec:g} °C or below.",
            Status.INVALID: f"Tankering NOT PERMITTED: {why} - below {lo_perm:g} °C.{exception}"}
    res.verdict = text[res.status]
    if res.moisture:
        res.reasons.insert(0, "Visible moisture at the destination around landing: " + "; ".join(res.moisture))
        if res.status == Status.VALID:
            res.status = Status.CONDITIONAL
            res.verdict += " WARNING: visible moisture forecast."
    if res.oat_source.startswith("model"):
        res.reasons.append("The landing OAT is a weather-model forecast, not an official aviation forecast - "
                           "confirm it before deciding.")
    return res


def short_verdict(res: TankeringResult) -> str:
    """One or two words for badges: MAY BE CONSIDERED / NOT RECOMMENDED / NOT PERMITTED / UNKNOWN."""
    if res.status is Status.VALID:
        return "MAY BE CONSIDERED"
    if res.status is Status.INVALID:
        return "NOT PERMITTED"
    if res.status is Status.CONDITIONAL:
        return "NOT RECOMMENDED" if "NOT RECOMMENDED" in res.verdict else "MAY BE CONSIDERED - CHECK"
    return "UNKNOWN"


def assess_for_flight(fa, rules, family: str, forecast: Optional[ModelForecast] = None,
                      manual_oat: Optional[float] = None) -> Optional[TankeringResult]:
    """Tankering at the destination of a calculated flight (None when the flight has no destination result)."""
    from ..core.enums import AirportRole
    dest = next((a for a in fa.airports if a.role == AirportRole.DESTINATION), None)
    if dest is None:
        return None
    return assess_tankering(rules, family, fa.flight.eta, (dest.window_start, dest.window_end), dest.taf_raw or "",
                            dest.metar_raw or "", forecast, manual_oat, reference=fa.generated_at)


def download_forecast(rules, icao: str, repo=None, fetcher=None) -> tuple[Optional[ModelForecast], str]:
    """Forecast for the airport position (rule OPR-TMP-001): (forecast or None, message). Never raises."""
    from ..data.geodata import airport_position
    pos = airport_position(icao, repo)
    if pos is None:
        return None, f"No position for {icao} - the temperature forecast cannot be downloaded."
    url = rules.param(R_TMP, "source_url", None) if rules is not None else None
    if not url:
        return None, "Rule OPR-TMP-001 (temperature forecast source) has no URL - not downloaded."
    timeout = float(rules.param(R_TMP, "timeout_s", 15) or 15)
    if fetcher is None:
        from ..online import temp_fetch
        fetcher = temp_fetch.fetch_temperature
    res = fetcher(pos[0], pos[1], url=url, timeout_s=timeout)
    if res.series:
        return ModelForecast(res.series, "MET Norway", res.updated_at), \
            f"Temperature forecast downloaded for {icao} ({len(res.series)} hours)."
    return None, " ".join(res.errors) or "No temperature forecast received."
