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
    "CANADA": ("SM", "M"),  # operator specification 2026-11-16 (RVR metres, visibility SM) - adjust per chart
    "ASIA": ("M", "M"),
    "MIDDLE EAST": ("M", "M"),
    "AFRICA": ("M", "M"),
    "SOUTH AMERICA": ("M", "M"),
    "OCEANIA": ("M", "M"),
    "OTHER": ("M", "M"),
}


def region_defaults(region: str) -> tuple[str, str]:
    return REGION_DEFAULTS.get((region or "").upper(), ("M", "M"))


_FRACTION = re.compile(r"^(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)$")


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
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v >= 0 else None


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
    if m is None:
        return None
    prefix = "RVR " if kind == "RVR" else ""
    return Visibility(kind, m, f"{prefix}{value_text.strip()} {unit.upper()}")


_ENTRY = re.compile(r"^(?P<rvr>RVR|R)?\s*(?P<val>\d+(?:\.\d+)?|\d+\s+\d+/\d+|\d+/\d+)\s*(?P<unit>M|KM|SM|FT)?$")


def parse_entry(text: str, default_vis_unit: str = "M") -> Optional[Visibility]:
    """Quick entry used in the EDTO table: '800' / '800M' (VIS m), '1/2SM' / '1 1/4 SM' (VIS SM),
    'RVR 550' / 'R550' (RVR m), 'RVR 1800FT' / '1800FT' (RVR ft). A plain number is VIS in ``default_vis_unit``."""
    t = (text or "").strip().upper()
    m = _ENTRY.match(t)
    if not m:
        return None
    unit = m["unit"] or ("M" if m["rvr"] else ("SM" if "/" in m["val"] else default_vis_unit))
    kind = "RVR" if (m["rvr"] or unit == "FT") else "VIS"
    if kind == "RVR" and unit not in RVR_UNITS:
        return None
    if kind == "VIS" and unit not in VIS_UNITS:
        return None
    if "/" in m["val"] and unit != "SM":  # fractions are statute miles only ('1/2 M' is not a minimum)
        return None
    return make_visibility(kind, m["val"], unit)


def split_entry(text: str, default_vis_unit: str = "M") -> Optional[tuple[str, str, str]]:
    """Like parse_entry, but returns (kind, value as written, unit) for storing a published minimum."""
    t = (text or "").strip().upper()
    m = _ENTRY.match(t)
    if not m or parse_entry(text, default_vis_unit) is None:
        return None
    unit = m["unit"] or ("M" if m["rvr"] else ("SM" if "/" in m["val"] else default_vis_unit))
    kind = "RVR" if (m["rvr"] or unit == "FT") else "VIS"
    return kind, m["val"], unit
