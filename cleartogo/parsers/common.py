"""Shared parsing helpers for METAR / TAF groups."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

KT_PER_MPS = 1.943844
KT_PER_KMH = 0.539957
M_PER_SM = 1609.344
M_PER_FT = 0.3048

VISIBILITY_10KM_OR_MORE = 9999


@dataclass
class ParseMessage:
    level: str  # ERROR / WARNING / INFO
    message: str
    token: Optional[str] = None

    def __str__(self) -> str:
        tok = f" [{self.token}]" if self.token else ""
        return f"{self.level}: {self.message}{tok}"


def normalize(raw: str) -> str:
    text = (raw or "").upper().replace("=", " ")
    return " ".join(text.split())


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    m = month - 1 + delta
    return year + m // 12, m % 12 + 1


def resolve_day_time(day: int, hour: int, minute: int, reference: datetime) -> datetime:
    """Resolve a DDHHMM group to a full UTC datetime closest to ``reference``.

    Hour 24 is accepted (end of day). Raises ValueError when impossible.
    """
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    if not (1 <= day <= 31 and 0 <= hour <= 24 and 0 <= minute <= 59):
        raise ValueError(f"Invalid day/time {day:02d}{hour:02d}{minute:02d}")
    candidates = []
    for delta in (-1, 0, 1):
        y, m = shift_month(reference.year, reference.month, delta)
        try:
            base = datetime(y, m, day, tzinfo=timezone.utc)
        except ValueError:
            continue
        candidates.append(base + timedelta(hours=hour, minutes=minute))
    if not candidates:
        raise ValueError(f"Day {day} cannot be resolved near {reference:%Y-%m}")
    return min(candidates, key=lambda d: abs(d - reference))


# --------------------------------------------------------------------------- group dataclasses


@dataclass
class Wind:
    raw: str
    direction_deg: Optional[int]  # None when variable or missing
    speed_kt: Optional[int]
    gust_kt: Optional[int] = None
    variable: bool = False
    variation_from: Optional[int] = None
    variation_to: Optional[int] = None

    def describe(self) -> str:
        if self.speed_kt is None:
            return "wind missing"
        d = "VRB" if self.variable else f"{self.direction_deg:03d}°"
        s = f"{d} {self.speed_kt} kt"
        if self.gust_kt:
            s += f" gusting {self.gust_kt} kt"
        if self.variation_from is not None:
            s += f" (varying {self.variation_from:03d}°-{self.variation_to:03d}°)"
        return s


@dataclass
class Cloud:
    raw: str
    cover: str  # FEW SCT BKN OVC VV
    base_ft: Optional[int]
    cloud_type: str = ""

    @property
    def is_ceiling_layer(self) -> bool:
        return self.cover in ("BKN", "OVC", "VV")

    def describe(self) -> str:
        names = {"FEW": "few", "SCT": "scattered", "BKN": "broken", "OVC": "overcast", "VV": "vertical visibility"}
        base = f"{self.base_ft} ft" if self.base_ft is not None else "unknown height"
        t = f" {self.cloud_type}" if self.cloud_type else ""
        return f"{names.get(self.cover, self.cover)} {base}{t}"


@dataclass
class Rvr:
    raw: str
    runway: str
    value_m: Optional[int]
    prefix: str = ""  # P (more than) / M (less than)
    variable_max_m: Optional[int] = None
    trend: str = ""


@dataclass
class WeatherGroup:
    raw: str
    intensity: str = ""
    descriptor: str = ""
    phenomena: list[str] = field(default_factory=list)
    recent: bool = False

    def describe(self) -> str:
        return describe_weather(self)


_WX_NAMES = {
    "-": "light", "+": "heavy", "VC": "in vicinity",
    "MI": "shallow", "PR": "partial", "BC": "patches", "DR": "low drifting", "BL": "blowing",
    "SH": "showers", "TS": "thunderstorm", "FZ": "freezing",
    "DZ": "drizzle", "RA": "rain", "SN": "snow", "SG": "snow grains", "IC": "ice crystals",
    "PL": "ice pellets", "GR": "hail", "GS": "small hail", "UP": "unknown precipitation",
    "BR": "mist", "FG": "fog", "FU": "smoke", "VA": "volcanic ash", "DU": "dust", "SA": "sand",
    "HZ": "haze", "PY": "spray", "PO": "dust whirls", "SQ": "squalls", "FC": "funnel cloud",
    "SS": "sandstorm", "DS": "duststorm",
}


def describe_weather(w: WeatherGroup) -> str:
    parts = []
    if w.recent:
        parts.append("recent")
    if w.intensity:
        parts.append(_WX_NAMES.get(w.intensity, w.intensity))
    if w.descriptor:
        parts.append(_WX_NAMES.get(w.descriptor, w.descriptor))
    parts.extend(_WX_NAMES.get(p, p) for p in w.phenomena)
    return " ".join(parts) + f" ({w.raw})"


# --------------------------------------------------------------------------- regexes

WIND_RE = re.compile(
    r"^(?P<dir>\d{3}|VRB|///)(?P<spd>P?\d{2,3}|//)(?:G(?P<gust>P?\d{2,3}))?(?P<unit>KT|MPS|KMH)$"
)
WIND_VAR_RE = re.compile(r"^(?P<frm>\d{3})V(?P<to>\d{3})$")
VIS_M_RE = re.compile(r"^(?P<vis>\d{4})(?P<ndv>NDV)?$")
VIS_DIR_RE = re.compile(r"^(?P<vis>\d{4})(?P<dir>N|NE|E|SE|S|SW|W|NW)$")
VIS_SM_RE = re.compile(r"^(?P<p>[PM])?(?:(?P<whole>\d{1,2})(?!/))?(?:(?P<num>\d)/(?P<den>\d{1,2}))?SM$")
RVR_RE = re.compile(
    r"^R(?P<rwy>\d{2}[LCR]?)/(?P<pfx>[PM])?(?P<val>\d{4})(?:V(?P<vpfx>[PM])?(?P<vmax>\d{4}))?(?P<ft>FT)?(?:/?(?P<trend>[UDN]))?$"
)
CLOUD_RE = re.compile(r"^(?P<cov>FEW|SCT|BKN|OVC)(?P<h>\d{3}|///)(?P<type>CB|TCU|///)?$")
VV_RE = re.compile(r"^VV(?P<h>\d{3}|///)$")
WX_RE = re.compile(
    r"^(?P<re>RE)?(?P<int>[+-]|VC)?(?P<desc>MI|PR|BC|DR|BL|SH|TS|FZ)?"
    r"(?P<phen>(?:DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)+)?$"
)
NO_CLOUD_TOKENS = {"NSC", "NCD", "SKC", "CLR"}


def parse_wind(tok: str) -> Optional[Wind]:
    m = WIND_RE.match(tok)
    if not m:
        return None
    unit = m.group("unit")
    factor = {"KT": 1.0, "MPS": KT_PER_MPS, "KMH": KT_PER_KMH}[unit]

    def conv(v: Optional[str]) -> Optional[int]:
        if v is None or v == "//":
            return None
        return int(round(int(v.lstrip("P")) * factor))

    d = m.group("dir")
    return Wind(
        raw=tok,
        direction_deg=int(d) if d.isdigit() else None,
        speed_kt=conv(m.group("spd")),
        gust_kt=conv(m.group("gust")),
        variable=(d == "VRB"),
    )


def parse_visibility_sm(tok: str) -> Optional[int]:
    m = VIS_SM_RE.match(tok)
    if not m or not (m.group("whole") or m.group("num")):
        return None
    value = 0.0
    if m.group("whole"):
        value += int(m.group("whole"))
    if m.group("num"):
        den = int(m.group("den"))
        if den == 0:
            return None
        value += int(m.group("num")) / den
    meters = int(round(value * M_PER_SM))
    if m.group("p") == "P" and value >= 6:
        return VISIBILITY_10KM_OR_MORE
    if m.group("p") == "M":  # 'less than' (M1/4SM): true value unknown below it - treated as below every minimum
        return 0
    return meters


def parse_cloud(tok: str) -> Optional[Cloud]:
    m = CLOUD_RE.match(tok)
    if m:
        h = m.group("h")
        t = m.group("type") or ""
        return Cloud(raw=tok, cover=m.group("cov"), base_ft=None if h == "///" else int(h) * 100,
                     cloud_type="" if t == "///" else t)
    m = VV_RE.match(tok)
    if m:
        h = m.group("h")
        return Cloud(raw=tok, cover="VV", base_ft=None if h == "///" else int(h) * 100)
    return None


def parse_weather(tok: str) -> Optional[WeatherGroup]:
    m = WX_RE.match(tok)
    if not m or not (m.group("desc") or m.group("phen")):
        return None
    phen = m.group("phen") or ""
    return WeatherGroup(
        raw=tok,
        intensity=m.group("int") or "",
        descriptor=m.group("desc") or "",
        phenomena=[phen[i:i + 2] for i in range(0, len(phen), 2)],
        recent=bool(m.group("re")),
    )


def parse_rvr(tok: str) -> Optional[Rvr]:
    m = RVR_RE.match(tok)
    if not m:
        return None
    factor = M_PER_FT if m.group("ft") else 1.0
    val = int(round(int(m.group("val")) * factor))
    if m.group("pfx") == "M":  # 'less than' (e.g. M0050): strictly below the value
        val = max(val - 1, 0)
    vmax = int(round(int(m.group("vmax")) * factor)) if m.group("vmax") else None
    return Rvr(raw=tok, runway=m.group("rwy"), value_m=val, prefix=m.group("pfx") or "",
               variable_max_m=vmax, trend=m.group("trend") or "")


def merge_fractional_sm(tokens: list[str]) -> list[str]:
    """Join US visibility like '1 1/2SM' into a single token '1 1/2SM' -> '11/2SM' handled specially."""
    out: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if (t.isdigit() and len(t) == 1 and i + 1 < len(tokens)
                and re.match(r"^\d/\d{1,2}SM$", tokens[i + 1])):
            out.append(f"{t}+{tokens[i + 1]}")
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def parse_visibility_sm_token(tok: str) -> Optional[int]:
    """Handles merged tokens '1+1/2SM' as well as plain SM tokens."""
    if "+" in tok:
        whole, frac = tok.split("+", 1)
        m = re.match(r"^(\d)/(\d{1,2})SM$", frac)
        if not m or int(m.group(2)) == 0:
            return None
        # convert the whole value once: '1 1/4SM' = 1.25 SM = 2012 m (rounding 1 SM and 1/4 SM separately gave 2011)
        return int(round((int(whole) + int(m.group(1)) / int(m.group(2))) * M_PER_SM))
    return parse_visibility_sm(tok)


def ceiling_from_clouds(clouds: list[Cloud]) -> tuple[Optional[int], bool]:
    """Return (ceiling_ft, known). Ceiling = lowest BKN/OVC/VV layer.

    (None, True)  -> no ceiling layer reported (unlimited)
    (None, False) -> a ceiling layer exists but its height is unknown
    """
    layers = [c for c in clouds if c.is_ceiling_layer]
    if not layers:
        return None, True
    if any(c.base_ft is None for c in layers):
        known = [c.base_ft for c in layers if c.base_ft is not None]
        return (min(known) if known else None), False
    return min(c.base_ft for c in layers), True  # type: ignore[type-var]
