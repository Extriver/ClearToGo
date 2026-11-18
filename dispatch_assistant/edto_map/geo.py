"""Geometry for the EDTO map.

Input syntax (operator, 2026-11-16):
    IA: LLBG LGAV EDDB   -> intermediate airports, 60-minute circles
    EA: LLBG LGAV EDDB   -> extended airports, 120-minute circles (drawn on top)

Circles are geodesic: every point is at the same great-circle distance from the airport (spherical earth,
R = 3440.065 NM). The map uses an azimuthal equidistant projection centred on the airports, so distances from
the centre are true and circles keep their shape.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

EARTH_NM = 3440.065
CIRCLE_TYPES = {"IA": 60, "EA": 120}


@dataclass
class CircleSpec:
    kinds: dict[str, list[str]] = field(default_factory=lambda: {"IA": [], "EA": []})
    errors: list[str] = field(default_factory=list)


def parse_spec(text: str) -> CircleSpec:
    """Parse lines like 'IA: LLBG LGAV' / 'EA LLBG,LGAV'. Unknown tokens are reported, never ignored."""
    spec = CircleSpec()
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip().upper()
        if not line:
            continue
        m = re.match(r"^(IA|EA)\s*:?\s*(.*)$", line)
        if not m:
            spec.errors.append(f"Line {n}: must start with IA or EA - '{raw.strip()}'")
            continue
        kind, rest = m.group(1), m.group(2)
        for tok in re.split(r"[\s,;]+", rest):
            if not tok:
                continue
            if re.fullmatch(r"[A-Z]{4}", tok):
                if tok not in spec.kinds[kind]:
                    spec.kinds[kind].append(tok)
            else:
                spec.errors.append(f"Line {n}: '{tok}' is not a 4-letter ICAO code")
    return spec


def destination(lat: float, lon: float, bearing_deg: float, dist_nm: float) -> tuple[float, float]:
    """Great-circle destination point."""
    p1, l1, b = math.radians(lat), math.radians(lon), math.radians(bearing_deg)
    d = dist_nm / EARTH_NM
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def distance_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_NM * math.asin(min(1.0, math.sqrt(a)))


def circle(lat: float, lon: float, radius_nm: float, n: int = 180) -> list[tuple[float, float]]:
    return [destination(lat, lon, 360.0 * i / n, radius_nm) for i in range(n + 1)]


def great_circle(lat1: float, lon1: float, lat2: float, lon2: float, step_nm: float = 60.0
                 ) -> list[tuple[float, float]]:
    """Points along the great circle from (lat1, lon1) to (lat2, lon2), about every ``step_nm``."""
    d = distance_nm(lat1, lon1, lat2, lon2)
    n = max(1, int(d // step_nm))
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    delta = d / EARTH_NM
    if delta < 1e-9:
        return [(lat1, lon1), (lat2, lon2)]
    out = []
    for i in range(n + 1):
        f = i / n
        a = math.sin((1 - f) * delta) / math.sin(delta)
        b = math.sin(f * delta) / math.sin(delta)
        x = a * math.cos(p1) * math.cos(l1) + b * math.cos(p2) * math.cos(l2)
        y = a * math.cos(p1) * math.sin(l1) + b * math.cos(p2) * math.sin(l2)
        z = a * math.sin(p1) + b * math.sin(p2)
        out.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
    return out


class AzimuthalEquidistant:
    """Azimuthal equidistant projection; x/y in NM from the centre (x east, y north)."""

    def __init__(self, lat0: float, lon0: float):
        self.p0, self.l0 = math.radians(lat0), math.radians(lon0)
        self.lat0, self.lon0 = lat0, lon0

    def project(self, lat: float, lon: float) -> Optional[tuple[float, float]]:
        """None for points on the far side of the earth (more than 120 deg away) to avoid wrap-around."""
        p, l = math.radians(lat), math.radians(lon)
        cos_c = math.sin(self.p0) * math.sin(p) + math.cos(self.p0) * math.cos(p) * math.cos(l - self.l0)
        cos_c = max(-1.0, min(1.0, cos_c))
        c = math.acos(cos_c)
        if c > math.radians(120):
            return None
        k = 1.0 if c < 1e-9 else c / math.sin(c)
        x = k * math.cos(p) * math.sin(l - self.l0)
        y = k * (math.cos(self.p0) * math.sin(p) - math.sin(self.p0) * math.cos(p) * math.cos(l - self.l0))
        return x * EARTH_NM, y * EARTH_NM


def centre_of(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Spherical mean of (lat, lon) points."""
    if not points:
        return 0.0, 0.0
    x = y = z = 0.0
    for lat, lon in points:
        p, l = math.radians(lat), math.radians(lon)
        x += math.cos(p) * math.cos(l)
        y += math.cos(p) * math.sin(l)
        z += math.sin(p)
    lon = math.degrees(math.atan2(y, x))
    lat = math.degrees(math.atan2(z, math.hypot(x, y)))
    return lat, lon
