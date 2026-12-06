"""Visibility / RVR units for manually entered approach minima.

Published minima keep their ORIGINAL value and unit (e.g. "1/2 SM", "RVR 1800 FT"); a metre value is derived only
for numerical comparison. Visibility (VIS) and runway visual range (RVR) are different quantities and are never
treated as equivalent here - converting a visibility to an RVR is an OM-A rule (10.1.5.2.8), applied in the engine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Optional

M_PER_SM = 1609.344
M_PER_FT = 0.3048

VIS_UNITS = ["M", "KM", "SM"]
RVR_UNITS = ["M", "FT"]

# Operational region -> default input convention (a default only - every entry can use any unit).
REGIONS = ["EUROPE", "UNITED STATES", "CANADA", "ASIA", "MIDDLE EAST", "AFRICA", "SOUTH AMERICA", "OCEANIA",
           "OTHER"]
REGION_DEFAULTS: dict[str, tuple[str, str]] = {  # region -> (visibility unit, RVR unit)
    "EUROPE": ("M", "M"),
    "UNITED STATES": ("SM", "FT"),
    "CANADA": ("SM", "FT"),  # operator 2026-11-17 (Q21): Canadian charts print RVR in feet, like the USA
    "ASIA": ("M", "M"),
    "MIDDLE EAST": ("M", "M"),
    "AFRICA": ("M", "M"),
    "SOUTH AMERICA": ("M", "M"),
    "OCEANIA": ("M", "M"),
    "OTHER": ("M", "M"),
}


def region_defaults(region: str) -> tuple[str, str]:
    return REGION_DEFAULTS.get((region or "").upper(), ("M", "M"))


# ASCII digits only, bounded length: 'inf', '1e999', '5_5_0', '+550', non-Latin digits and very long digit strings
# are not numbers here (security test 2026-11-23: they gave 0 m / infinite minima or an unhandled error).
_FRACTION = re.compile(r"^(?:(\d{1,3})\s+)?(\d{1,3})\s*/\s*(\d{1,3})$", re.ASCII)
_DECIMAL = re.compile(r"^\d{1,7}(?:\.\d{1,4})?$", re.ASCII)


def parse_number(text: str) -> Optional[float]:
    """'800' -> 800, '1/2' -> 0.5, '1 1/4' -> 1.25, '1.5' -> 1.5. None if not a number."""
    t = (text or "").strip()
    if not t:
        return None
    m = _FRACTION.match(t)
    if m:
        whole, num, den = m.groups()
        if int(den) == 0:
            return None
        return float(int(whole or 0) + Fraction(int(num), int(den)))
    return float(t) if _DECIMAL.match(t) else None


def to_metres(value: float, unit: str) -> Optional[int]:
    u = (unit or "").upper()
    if u == "M":
        return int(round(value))
    if u == "KM":
        return int(round(value * 1000))
    if u == "SM":
        return int(round(value * M_PER_SM))
    if u == "FT":
        return int(round(value * M_PER_FT))
    return None


@dataclass(frozen=True)
class Visibility:
    kind: str  # "VIS" or "RVR"
    metres: int  # for numerical comparison only
    original: str  # as published / entered, e.g. "1/2 SM", "RVR 1800 FT"

    @property
    def label(self) -> str:
        unit_is_m = self.original.upper().endswith(" M")
        return self.original if unit_is_m else f"{self.original} ({self.metres} m)"


def make_visibility(kind: str, value_text: str, unit: str) -> Optional[Visibility]:
    v = parse_number(value_text)
    if v is None:
        return None
    if "/" in value_text and (unit or "").upper() != "SM":  # fractions are statute miles only
        return None
    m = to_metres(v, unit)
    if m is None or m <= 0:  # a minimum of 0 m ('0', '0.4', '0/1') is never published: refused, not stored
        return None
    prefix = "RVR " if kind == "RVR" else ""
    return Visibility(kind, m, f"{prefix}{value_text.strip()} {unit.upper()}")


_ENTRY = re.compile(r"^(?P<rvr>RVR|R)?\s*(?P<val>\d{1,7}(?:\.\d{1,4})?|\d{1,3}\s+\d{1,3}/\d{1,3}|\d{1,3}/\d{1,3})"
                    r"\s*(?P<unit>M|KM|SM|FT)?$", re.ASCII)

# Plain numbers above this are not a statute-mile visibility minimum (US / Canadian charts stop at 5 SM).
MAX_PLAIN_SM = 10
# US / Canadian charts print RVR in HUNDREDS of feet ("RVR 18" = 1800 ft). An RVR in feet below this value is read
# as hundreds of feet; the lowest RVR minimum in feet is 300 ft (CAT IIIB), so no real value is ambiguous.
RVR_FT_HUNDREDS_BELOW = 100


def _split(text: str, default_vis_unit: str, default_rvr_unit: str) -> Optional[tuple[str, str, str]]:
    """(kind, value, unit) of one minimum as printed. RVR without a unit takes ``default_rvr_unit``; an RVR in feet
    below 100 is hundreds of feet (US / Canada: 'RVR 18' = 1800 ft). A plain number is VIS in ``default_vis_unit``;
    in statute miles a plain number above 10 is refused (ambiguous: RVR feet or metres) - type the unit."""
    t = (text or "").strip().upper()
    m = _ENTRY.match(t)
    if not m:
        return None
    rvr_default = (default_rvr_unit or "M").upper()
    unit = m["unit"] or (rvr_default if m["rvr"] else ("SM" if "/" in m["val"] else default_vis_unit))
    kind = "RVR" if (m["rvr"] or unit == "FT") else "VIS"
    val = m["val"]
    if kind == "RVR" and unit not in RVR_UNITS:
        return None
    if kind == "VIS" and unit not in VIS_UNITS:
        return None
    if "/" in val and unit != "SM":  # fractions are statute miles only ('1/2 M' is not a minimum)
        return None
    if kind == "VIS" and unit == "SM" and not m["unit"] and "/" not in val:
        n = parse_number(val)
        if n is None or n > MAX_PLAIN_SM:
            return None
    if kind == "RVR" and unit == "FT":
        n = parse_number(val)
        if n is None or n != int(n):
            return None
        if n < RVR_FT_HUNDREDS_BELOW:
            val = str(int(n) * 100)
    return kind, val, unit


def parse_entry(text: str, default_vis_unit: str = "M", default_rvr_unit: str = "M") -> Optional[Visibility]:
    """Quick entry used in the EDTO table: '800' / '800M' (VIS m), '1/2SM' / '1 1/4 SM' (VIS SM),
    'RVR 550' / 'R550' (RVR in ``default_rvr_unit``), 'RVR 1800FT' / '1800FT' (RVR ft), 'RVR 18FT' (= 1800 ft).
    A plain number is VIS in ``default_vis_unit``."""
    s = _split(text, default_vis_unit, default_rvr_unit)
    return make_visibility(*s) if s else None


def split_entry(text: str, default_vis_unit: str = "M", default_rvr_unit: str = "M") -> Optional[tuple[str, str, str]]:
    """Like parse_entry, but returns (kind, value, unit) for storing a published minimum. An RVR in hundreds of
    feet is stored in feet ('RVR 18' with feet default -> ('RVR', '1800', 'FT'))."""
    s = _split(text, default_vis_unit, default_rvr_unit)
    return s if s and make_visibility(*s) is not None else None


def split_minimum(text: str, default_vis_unit: str = "M", default_rvr_unit: str = "M"
                  ) -> Optional[dict[str, tuple[str, str]]]:
    """A chart minimum that may give both an RVR and a visibility, as Jeppesen prints them in the USA / Canada:
    'RVR 18 or 1/2' -> {'RVR': ('1800', 'FT'), 'VIS': ('1/2', 'SM')}. One of each at most; None if not understood."""
    t = (text or "").strip()
    parts = [p for p in re.split(r"\s+OR\s+", t, flags=re.IGNORECASE) if p.strip()]
    if not parts or len(parts) > 2:
        return None
    out: dict[str, tuple[str, str]] = {}
    for p in parts:
        s = split_entry(p, default_vis_unit, default_rvr_unit)
        if s is None or s[0] in out:
            return None
        out[s[0]] = (s[1], s[2])
    return out


_HEIGHT = re.compile(r"^(?:(?:DA|DH|MDA|MDH|DA\(H\)|MDA\(H\))\s*)?(?P<a>\d{1,5})\s*'?\s*(?:\(\s*(?P<h>\d{1,5})\s*'?\s*\))?"
                     r"\s*(?:FT)?$", re.ASCII)


def parse_height(text: str) -> Optional[tuple[int, Optional[int]]]:
    """DH / MDH entry. '200' -> (200, None). Jeppesen DA(H) / MDA(H) as printed, "213'(200')" or 'DA 213 (200)',
    -> (200, 213): the height in brackets is used; the altitude is kept for the record. None if not understood."""
    m = _HEIGHT.match((text or "").strip().upper())
    if not m:
        return None
    if m["h"] is not None:
        return int(m["h"]), int(m["a"])
    return int(m["a"]), None
