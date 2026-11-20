"""TAF parser with time-aware change-group timeline.

Semantics implemented (conservative):
* BASE  - prevailing conditions from the start of validity.
* FM    - prevailing conditions are completely replaced from the FM time.
* BECMG - changed elements replace the previous ones; during the transition
          period BOTH the old and the new conditions are considered possible.
* TEMPO / PROBxx / PROBxx TEMPO - temporary/probable conditions that overlay
          the prevailing conditions during their period (unspecified elements
          remain as prevailing).
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .common import (
    NO_CLOUD_TOKENS,
    VISIBILITY_10KM_OR_MORE,
    VIS_M_RE,
    Cloud,
    ParseMessage,
    WeatherGroup,
    Wind,
    ceiling_from_clouds,
    merge_fractional_sm,
    normalize,
    parse_cloud,
    parse_visibility_sm_token,
    parse_weather,
    parse_wind,
    resolve_day_time,
)

STATION_RE = re.compile(r"^[A-Z][A-Z0-9]{3}$")
ISSUE_RE = re.compile(r"^(?P<d>\d{2})(?P<h>\d{2})(?P<m>\d{2})Z$")
PERIOD_RE = re.compile(r"^(?P<d1>\d{2})(?P<h1>\d{2})/(?P<d2>\d{2})(?P<h2>\d{2})$")
FM_RE = re.compile(r"^FM(?P<d>\d{2})(?P<h>\d{2})(?P<m>\d{2})$")
PROB_RE = re.compile(r"^PROB(?P<p>\d{2})$")
TEMP_FC_RE = re.compile(r"^T[XN]M?\d{2}/\d{4}Z$")


@dataclass
class ForecastConditions:
    wind: Optional[Wind] = None
    visibility_m: Optional[int] = None
    cavok: bool = False
    weather: list[WeatherGroup] = field(default_factory=list)
    nsw: bool = False
    clouds: list[Cloud] = field(default_factory=list)
    no_cloud_code: str = ""
    wind_shear: list[str] = field(default_factory=list)

    @property
    def has_cloud_info(self) -> bool:
        return bool(self.clouds or self.no_cloud_code or self.cavok)

    @property
    def ceiling(self) -> tuple[Optional[int], bool]:
        if self.cavok or (self.no_cloud_code and not self.clouds):
            return None, True
        if not self.clouds:
            # no cloud group at all (and no CAVOK / NSC / NCD / SKC): cloud is a required TAF element - the ceiling
            # is UNKNOWN, never 'no ceiling' (SYS-001; audit 2026-11-20)
            return None, False
        return ceiling_from_clouds(self.clouds)

    def merged_with(self, change: "ForecastConditions") -> "ForecastConditions":
        """Return a copy where elements specified in ``change`` replace current ones."""
        out = copy.deepcopy(self)
        if change.wind is not None:
            out.wind = change.wind
        if change.cavok:
            out.cavok = True
            out.visibility_m = VISIBILITY_10KM_OR_MORE
            out.clouds = []
            out.no_cloud_code = ""
            out.weather = []
        else:
            if change.visibility_m is not None:
                out.visibility_m = change.visibility_m
                out.cavok = False
            if change.weather or change.nsw:
                out.weather = list(change.weather)
            if change.clouds or change.no_cloud_code:
                out.clouds = list(change.clouds)
                out.no_cloud_code = change.no_cloud_code
                out.cavok = False if change.clouds else out.cavok
        if change.wind_shear:
            out.wind_shear = list(change.wind_shear)
        return out

    def describe(self) -> str:
        parts = []
        if self.wind:
            parts.append(self.wind.describe())
        if self.cavok:
            parts.append("CAVOK")
        elif self.visibility_m is not None:
            parts.append("vis 10km+" if self.visibility_m >= VISIBILITY_10KM_OR_MORE else f"vis {self.visibility_m} m")
        if self.weather:
            parts.append(", ".join(w.raw for w in self.weather))
        elif self.nsw:
            parts.append("NSW")
        if self.clouds:
            parts.append(" ".join(c.raw for c in self.clouds))
        elif self.no_cloud_code:
            parts.append(self.no_cloud_code)
        return "; ".join(parts) if parts else "(no elements)"


@dataclass
class ChangeGroup:
    kind: str  # BASE, FM, BECMG, TEMPO, PROB, PROB TEMPO
    raw: str
    start: Optional[datetime]
    end: Optional[datetime]
    probability: Optional[int] = None
    conditions: ForecastConditions = field(default_factory=ForecastConditions)

    @property
    def is_temporary(self) -> bool:
        return self.kind in ("TEMPO", "PROB", "PROB TEMPO")

    @property
    def label(self) -> str:
        if self.kind.startswith("PROB"):
            return f"PROB{self.probability}" + (" TEMPO" if self.kind == "PROB TEMPO" else "")
        return self.kind


@dataclass
class ForecastPeriod:
    """A period of the resolved timeline overlapping an evaluation window."""

    start: datetime
    end: datetime
    conditions: ForecastConditions
    source_label: str
    source_raw: str
    is_temporary: bool
    probability: Optional[int] = None
    in_transition: bool = False
    change_conditions: Optional[ForecastConditions] = None  # the TEMPO/PROB group's own elements
    kind: str = ""  # BASE / FM / BECMG / TEMPO / PROB / PROB TEMPO


@dataclass
class Taf:
    raw: str
    station: str = ""
    issued_at: Optional[datetime] = None
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    amended: bool = False
    corrected: bool = False
    nil: bool = False
    cancelled: bool = False
    groups: list[ChangeGroup] = field(default_factory=list)
    temperature_groups: list[str] = field(default_factory=list)
    remarks: str = ""
    unparsed: list[str] = field(default_factory=list)
    messages: list[ParseMessage] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(m.level == "ERROR" for m in self.messages)

    def age_hours(self, now: datetime) -> Optional[float]:
        if not self.issued_at:
            return None
        return (now - self.issued_at).total_seconds() / 3600.0

    def covers(self, start: datetime, end: datetime) -> bool:
        return bool(self.valid_from and self.valid_to and self.valid_from <= start and self.valid_to >= end)

    # ------------------------------------------------------------------ timeline

    def prevailing_timeline(self) -> list[ForecastPeriod]:
        """Resolve BASE/FM/BECMG into (possibly overlapping) prevailing periods."""
        if not self.groups or not self.valid_from or not self.valid_to:
            return []
        base = self.groups[0]
        periods: list[ForecastPeriod] = []
        cur = base.conditions
        cur_start = self.valid_from
        cur_label, cur_raw = "BASE", base.raw
        events = sorted((g for g in self.groups[1:] if g.kind in ("FM", "BECMG") and g.start),
                        key=lambda g: g.start)  # type: ignore[arg-type, return-value]
        for g in events:
            assert g.start is not None
            if g.kind == "FM":
                periods.append(ForecastPeriod(cur_start, g.start, cur, cur_label, cur_raw, False))
                cur, cur_start, cur_label, cur_raw = g.conditions, g.start, "FM", g.raw
            else:  # BECMG: old conditions persist until end of transition
                t_end = g.end or g.start
                periods.append(ForecastPeriod(cur_start, t_end, cur, cur_label, cur_raw, False,
                                              in_transition=False))
                new = cur.merged_with(g.conditions)
                cur, cur_start, cur_label, cur_raw = new, g.start, "BECMG", g.raw
        periods.append(ForecastPeriod(cur_start, self.valid_to, cur, cur_label, cur_raw, False))
        return [p for p in periods if p.end > p.start]

    def periods_overlapping(self, start: datetime, end: datetime) -> list[ForecastPeriod]:
        """All prevailing and temporary periods overlapping [start, end]."""
        prevailing = self.prevailing_timeline()
        out = [p for p in prevailing if p.start < end and p.end > start]
        for g in self.groups[1:]:
            if not g.is_temporary or not g.start or not g.end:
                continue
            if not (g.start < end and g.end > start):
                continue
            # overlay on every prevailing period overlapping the temporary group
            overlaps = [p for p in prevailing if p.start < g.end and p.end > g.start] or prevailing[-1:]
            for p in overlaps:
                s, e = max(g.start, p.start), min(g.end, p.end)
                if e <= s:
                    continue
                out.append(ForecastPeriod(s, e, p.conditions.merged_with(g.conditions), g.label, g.raw, True,
                                          probability=g.probability, change_conditions=g.conditions,
                                          kind=g.kind))
        for p in out:
            if not p.kind:
                p.kind = p.source_label
        return out

    def summary_lines(self) -> list[str]:
        lines = []
        hdr = f"TAF {self.station}"
        if self.amended:
            hdr += " AMD"
        if self.issued_at:
            hdr += f" issued {self.issued_at:%d %b %H:%MZ}"
        if self.valid_from and self.valid_to:
            hdr += f", valid {self.valid_from:%d/%H%MZ} - {self.valid_to:%d/%H%MZ}"
        lines.append(hdr)
        if self.nil:
            lines.append("NIL - no forecast available")
        if self.cancelled:
            lines.append("CNL - forecast cancelled")
        for g in self.groups:
            span = ""
            if g.start and g.end:
                span = f"{g.start:%d/%H%MZ}-{g.end:%d/%H%MZ}"
            elif g.start:
                span = f"from {g.start:%d/%H%MZ}"
            lines.append(f"{g.label:<11} {span:<22} {g.conditions.describe()}")
        return lines


def _parse_conditions(tokens: list[str], taf: Taf) -> ForecastConditions:
    c = ForecastConditions()
    tokens = merge_fractional_sm(tokens)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if (w := parse_wind(tok)) is not None:
            c.wind = w
            continue
        if tok == "CAVOK":
            c.cavok = True
            c.visibility_m = VISIBILITY_10KM_OR_MORE
            continue
        if (vm := VIS_M_RE.match(tok)) and c.visibility_m is None:
            c.visibility_m = int(vm["vis"])
            continue
        if tok.endswith("SM") and (sm := parse_visibility_sm_token(tok)) is not None:
            c.visibility_m = sm
            continue
        if tok == "NSW":
            c.nsw = True
            continue
        if tok in NO_CLOUD_TOKENS:
            c.no_cloud_code = tok
            continue
        if (cl := parse_cloud(tok)) is not None:
            c.clouds.append(cl)
            continue
        if TEMP_FC_RE.match(tok):
            taf.temperature_groups.append(tok)
            continue
        if re.match(r"^WS\d{3}/\d{5}KT$", tok):
            c.wind_shear.append(tok)
            continue
        if (wx := parse_weather(tok)) is not None:
            c.weather.append(wx)
            continue
        taf.unparsed.append(tok)
        taf.messages.append(ParseMessage("WARNING", "Unrecognised TAF group - not interpreted", tok))
    return c


def _resolve_period(m: re.Match, ref: datetime, taf: Taf, raw: str) -> tuple[Optional[datetime], Optional[datetime]]:
    try:
        start = resolve_day_time(int(m["d1"]), int(m["h1"]), 0, ref)
        end = resolve_day_time(int(m["d2"]), int(m["h2"]), 0, start)
        if end < start:
            raise ValueError("period end before start")
        return start, end
    except ValueError as exc:
        taf.messages.append(ParseMessage("ERROR", f"Invalid period: {exc}", raw))
        return None, None


def parse_taf(raw: str, reference: Optional[datetime] = None) -> Taf:
    reference = reference or datetime.now(timezone.utc)
    taf = Taf(raw=(raw or "").strip())
    text = normalize(raw)
    if not text:
        taf.messages.append(ParseMessage("ERROR", "Empty TAF"))
        return taf
    tokens = text.split()
    if "RMK" in tokens:
        idx = tokens.index("RMK")
        taf.remarks = " ".join(tokens[idx + 1:])
        tokens = tokens[:idx]

    i = 0
    if i < len(tokens) and tokens[i] == "TAF":
        i += 1
    while i < len(tokens) and tokens[i] in ("AMD", "COR", "RTD"):
        taf.amended |= tokens[i] == "AMD"
        taf.corrected |= tokens[i] == "COR"
        i += 1
    if i < len(tokens) and STATION_RE.match(tokens[i]) and not PERIOD_RE.match(tokens[i]):
        taf.station = tokens[i]
        i += 1
    else:
        taf.messages.append(ParseMessage("ERROR", "Station identifier missing or invalid",
                                         tokens[i] if i < len(tokens) else None))
    if i < len(tokens) and (im := ISSUE_RE.match(tokens[i])):
        try:
            taf.issued_at = resolve_day_time(int(im["d"]), int(im["h"]), int(im["m"]), reference)
        except ValueError as exc:
            taf.messages.append(ParseMessage("ERROR", f"Issue time invalid: {exc}", tokens[i]))
        i += 1
    else:
        taf.messages.append(ParseMessage("WARNING", "Issue time (DDHHMMZ) missing - TAF age cannot be determined"))
    if i < len(tokens) and tokens[i] == "NIL":
        taf.nil = True
        return taf
    if i < len(tokens) and (pm := PERIOD_RE.match(tokens[i])):
        start, end = _resolve_period(pm, taf.issued_at or reference, taf, tokens[i])
        taf.valid_from, taf.valid_to = start, end
        i += 1
    else:
        taf.messages.append(ParseMessage("ERROR", "Validity period (DDHH/DDHH) missing"))
    if i < len(tokens) and tokens[i] == "CNL":
        taf.cancelled = True
        return taf

    # split remaining tokens into change groups
    ref = taf.valid_from or reference
    current = ChangeGroup(kind="BASE", raw="", start=taf.valid_from, end=None)
    buf: list[str] = []
    raw_buf: list[str] = []

    def close() -> None:
        current.conditions = _parse_conditions(buf, taf)
        current.raw = " ".join(raw_buf)
        taf.groups.append(current)

    while i < len(tokens):
        tok = tokens[i]
        fm = FM_RE.match(tok)
        prob = PROB_RE.match(tok)
        if fm or tok in ("BECMG", "TEMPO") or prob:
            close()
            buf, raw_buf = [], [tok]
            if fm:
                try:
                    st = resolve_day_time(int(fm["d"]), int(fm["h"]), int(fm["m"]), ref)
                except ValueError as exc:
                    taf.messages.append(ParseMessage("ERROR", f"Invalid FM time: {exc}", tok))
                    st = None
                current = ChangeGroup(kind="FM", raw="", start=st, end=None)
                i += 1
                continue
            kind = tok if not prob else "PROB"
            probability = int(prob["p"]) if prob else None
            i += 1
            if prob and i < len(tokens) and tokens[i] == "TEMPO":
                kind = "PROB TEMPO"
                raw_buf.append(tokens[i])
                i += 1
            st = en = None
            if i < len(tokens) and (pm := PERIOD_RE.match(tokens[i])):
                st, en = _resolve_period(pm, ref, taf, tokens[i])
                raw_buf.append(tokens[i])
                i += 1
            else:
                taf.messages.append(ParseMessage("ERROR", f"{kind} group without valid period", tok))
            current = ChangeGroup(kind=kind, raw="", start=st, end=en, probability=probability)
            continue
        buf.append(tok)
        raw_buf.append(tok)
        i += 1
    close()

    for g in taf.groups:
        if g.start and taf.valid_from and taf.valid_to and not (taf.valid_from <= g.start <= taf.valid_to):
            taf.messages.append(ParseMessage("WARNING", "Change group starts outside TAF validity", g.raw))
    if taf.groups and taf.groups[0].conditions.wind is None:
        taf.messages.append(ParseMessage("WARNING", "Base forecast has no wind group"))
    if taf.groups and taf.groups[0].conditions.visibility_m is None:
        taf.messages.append(ParseMessage("WARNING", "Base forecast has no visibility group"))
    return taf
