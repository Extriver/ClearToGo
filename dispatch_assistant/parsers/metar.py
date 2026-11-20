"""METAR / SPECI parser (ICAO Annex 3 format with common FAA variations)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .common import (
    NO_CLOUD_TOKENS,
    VISIBILITY_10KM_OR_MORE,
    VIS_DIR_RE,
    VIS_M_RE,
    WIND_VAR_RE,
    Cloud,
    ParseMessage,
    Rvr,
    WeatherGroup,
    Wind,
    ceiling_from_clouds,
    merge_fractional_sm,
    normalize,
    parse_cloud,
    parse_rvr,
    parse_visibility_sm_token,
    parse_weather,
    parse_wind,
    resolve_day_time,
)

STATION_RE = re.compile(r"^[A-Z][A-Z0-9]{3}$")
TIME_RE = re.compile(r"^(?P<d>\d{2})(?P<h>\d{2})(?P<m>\d{2})Z$")
TEMP_RE = re.compile(r"^(?P<t>M?\d{2})/(?P<dp>M?\d{2})?$")
QNH_RE = re.compile(r"^Q(?P<q>\d{4})$")
ALT_RE = re.compile(r"^A(?P<a>\d{4})$")
RWY_STATE_RE = re.compile(r"^R\d{2}[LCR]?/(\d{6}|CLRD//|CLRD\d{2}|SNOCLO|[0-9/]{6})$|^R/SNOCLO$")
TREND_KEYS = {"NOSIG", "TEMPO", "BECMG"}


def _temp(v: Optional[str]) -> Optional[int]:
    if v is None:
        return None
    return -int(v[1:]) if v.startswith("M") else int(v)


@dataclass
class Metar:
    raw: str
    report_type: str = "METAR"
    station: str = ""
    observed_at: Optional[datetime] = None
    auto: bool = False
    corrected: bool = False
    nil: bool = False
    wind: Optional[Wind] = None
    visibility_m: Optional[int] = None
    visibility_raw: str = ""
    min_visibility_m: Optional[int] = None
    cavok: bool = False
    rvr: list[Rvr] = field(default_factory=list)
    weather: list[WeatherGroup] = field(default_factory=list)
    clouds: list[Cloud] = field(default_factory=list)
    no_cloud_code: str = ""
    temperature_c: Optional[int] = None
    dewpoint_c: Optional[int] = None
    qnh_hpa: Optional[int] = None
    altimeter_inhg: Optional[float] = None
    other_groups: list[str] = field(default_factory=list)
    trend: str = ""
    remarks: str = ""
    unparsed: list[str] = field(default_factory=list)
    messages: list[ParseMessage] = field(default_factory=list)

    # ------------------------------------------------------------------ derived

    @property
    def ceiling(self) -> tuple[Optional[int], bool]:
        if self.cavok or (self.no_cloud_code and not self.clouds):
            return None, True
        if not self.clouds:
            # no cloud group, or '//////' (AUTO: cloud not observed): the ceiling is UNKNOWN, never 'no ceiling'
            # (SYS-001; audit 2026-11-20)
            return None, False
        return ceiling_from_clouds(self.clouds)

    @property
    def has_errors(self) -> bool:
        return any(m.level == "ERROR" for m in self.messages)

    def age_minutes(self, now: datetime) -> Optional[float]:
        if not self.observed_at:
            return None
        return (now - self.observed_at).total_seconds() / 60.0

    def summary_lines(self) -> list[str]:
        lines = [f"{self.report_type} {self.station} observed "
                 f"{self.observed_at:%d %b %Y %H:%MZ}" if self.observed_at else f"{self.report_type} {self.station}"]
        if self.nil:
            lines.append("NIL report - no observation available")
            return lines
        if self.wind:
            lines.append(f"Wind: {self.wind.describe()}")
        if self.cavok:
            lines.append("CAVOK (visibility 10 km or more, no cloud below 5000 ft / MSA, no significant weather)")
        elif self.visibility_m is not None:
            vis = "10 km or more" if self.visibility_m >= VISIBILITY_10KM_OR_MORE else f"{self.visibility_m} m"
            lines.append(f"Visibility: {vis}")
        for r in self.rvr:
            lines.append(f"RVR RWY {r.runway}: {r.prefix}{r.value_m} m" +
                         (f" varying to {r.variable_max_m} m" if r.variable_max_m else "") +
                         (f" trend {r.trend}" if r.trend else ""))
        for w in self.weather:
            lines.append(f"Weather: {w.describe()}")
        if self.clouds:
            lines.append("Cloud: " + ", ".join(c.describe() for c in self.clouds))
        elif self.no_cloud_code:
            lines.append(f"Cloud: {self.no_cloud_code}")
        ceil, known = self.ceiling
        lines.append("Ceiling: " + ("none reported" if ceil is None and known
                                     else f"{ceil} ft" if known else "UNKNOWN height"))
        if self.temperature_c is not None:
            lines.append(f"Temperature / dew point: {self.temperature_c} / {self.dewpoint_c} °C")
        if self.qnh_hpa:
            lines.append(f"QNH: {self.qnh_hpa} hPa")
        if self.altimeter_inhg:
            lines.append(f"Altimeter: {self.altimeter_inhg:.2f} inHg")
        if self.trend:
            lines.append(f"Trend: {self.trend}")
        return lines


def parse_metar(raw: str, reference: Optional[datetime] = None) -> Metar:
    """Parse a single METAR/SPECI. ``reference`` resolves the DDHHMM group (defaults to now UTC)."""
    reference = reference or datetime.now(timezone.utc)
    m = Metar(raw=(raw or "").strip())
    text = normalize(raw)
    if not text:
        m.messages.append(ParseMessage("ERROR", "Empty METAR"))
        return m

    tokens = merge_fractional_sm(text.split())
    i = 0
    if tokens[i] in ("METAR", "SPECI"):
        m.report_type = tokens[i]
        i += 1
    if i < len(tokens) and tokens[i] == "COR":
        m.corrected = True
        i += 1
    if i < len(tokens) and STATION_RE.match(tokens[i]):
        m.station = tokens[i]
        i += 1
    else:
        m.messages.append(ParseMessage("ERROR", "Station identifier missing or invalid",
                                       tokens[i] if i < len(tokens) else None))
    if i < len(tokens) and (tm := TIME_RE.match(tokens[i])):
        try:
            m.observed_at = resolve_day_time(int(tm["d"]), int(tm["h"]), int(tm["m"]), reference)
        except ValueError as exc:
            m.messages.append(ParseMessage("ERROR", f"Observation time invalid: {exc}", tokens[i]))
        i += 1
    else:
        m.messages.append(ParseMessage("ERROR", "Observation time (DDHHMMZ) missing",
                                       tokens[i] if i < len(tokens) else None))

    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok == "NIL":
            m.nil = True
            continue
        if tok == "AUTO":
            m.auto = True
            continue
        if tok == "COR":
            m.corrected = True
            continue
        if tok == "RMK":
            m.remarks = " ".join(tokens[i:])
            break
        if tok in TREND_KEYS:
            m.trend = " ".join(tokens[i - 1:])
            if "RMK" in tokens[i:]:
                idx = tokens.index("RMK", i)
                m.trend = " ".join(tokens[i - 1:idx])
                m.remarks = " ".join(tokens[idx + 1:])
            break
        if (w := parse_wind(tok)) is not None:
            if m.wind is not None:
                m.messages.append(ParseMessage("WARNING", "Duplicate wind group", tok))
            m.wind = w
            continue
        if (vm := WIND_VAR_RE.match(tok)) and m.wind is not None:
            m.wind.variation_from = int(vm["frm"])
            m.wind.variation_to = int(vm["to"])
            continue
        if tok == "CAVOK":
            m.cavok = True
            m.visibility_m = VISIBILITY_10KM_OR_MORE
            m.visibility_raw = tok
            continue
        if (vd := VIS_DIR_RE.match(tok)) and m.visibility_m is not None:
            m.min_visibility_m = int(vd["vis"])
            continue
        if (vv := VIS_M_RE.match(tok)) and m.visibility_m is None:
            m.visibility_m = int(vv["vis"])
            m.visibility_raw = tok
            continue
        if tok.endswith("SM") and (sm := parse_visibility_sm_token(tok)) is not None:
            m.visibility_m = sm
            m.visibility_raw = tok.replace("+", " ")
            continue
        if (r := parse_rvr(tok)) is not None:
            m.rvr.append(r)
            continue
        if RWY_STATE_RE.match(tok):
            m.other_groups.append(tok)
            m.messages.append(ParseMessage("INFO", "Runway state group retained but not decoded", tok))
            continue
        if tok in NO_CLOUD_TOKENS:
            m.no_cloud_code = tok
            continue
        if (c := parse_cloud(tok)) is not None:
            m.clouds.append(c)
            continue
        if (t := TEMP_RE.match(tok)):
            m.temperature_c = _temp(t["t"])
            m.dewpoint_c = _temp(t["dp"])
            continue
        if (q := QNH_RE.match(tok)):
            m.qnh_hpa = int(q["q"])
            continue
        if (a := ALT_RE.match(tok)):
            m.altimeter_inhg = int(a["a"]) / 100.0
            continue
        if tok == "WS":
            # wind shear group: WS R27 / WS ALL RWY
            grp = [tok]
            if i + 1 < len(tokens) and tokens[i] == "ALL" and tokens[i + 1] == "RWY":
                grp += tokens[i:i + 2]
                i += 2
            elif i < len(tokens) and re.match(r"^R(WY)?\d{2}[LCR]?$", tokens[i]):
                grp.append(tokens[i])
                i += 1
            m.other_groups.append(" ".join(grp))
            m.messages.append(ParseMessage("WARNING", "Wind shear reported", " ".join(grp)))
            continue
        if tok == "NSW":
            continue
        if (wx := parse_weather(tok)) is not None:
            m.weather.append(wx)
            continue
        if set(tok) <= {"/"}:
            m.messages.append(ParseMessage("WARNING", "Missing/not-reported group", tok))
            continue
        m.unparsed.append(tok)
        m.messages.append(ParseMessage("WARNING", "Unrecognised group - not interpreted", tok))

    if not m.nil:
        if m.wind is None:
            m.messages.append(ParseMessage("WARNING", "Wind group not found"))
        if m.visibility_m is None:
            m.messages.append(ParseMessage("WARNING", "Visibility group not found"))
        if not m.cavok and not m.clouds and not m.no_cloud_code:
            m.messages.append(ParseMessage("WARNING", "Cloud group not found"))
    return m
