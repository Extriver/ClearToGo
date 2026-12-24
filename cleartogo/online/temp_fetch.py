"""Hourly air-temperature forecast for one position from MET Norway Locationforecast (public, no account).

Operator decision 2026-12-20 (rule OPR-TMP-001): used only for the fuel tankering advice at the destination. The
request carries the latitude / longitude (4 decimals) and a generic program name - nothing about the user, the
operator or the flight. MET Norway's terms ask for an identifying User-Agent and attribution ('Weather data from
MET Norway'); data licence CC BY 4.0.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from . import https
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Callable, Optional

DEFAULT_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
USER_AGENT = "ClearToGo/1.0 https://github.com/Extriver/ClearToGo-releases"
ATTRIBUTION = "Weather data from MET Norway (api.met.no), licence CC BY 4.0"
MAX_BYTES = 5_000_000  # a real answer is ~100 kB
CACHE_S = 30 * 60  # MET Norway asks clients not to repeat the same request before the data changes

_cache: dict[tuple, tuple[float, "TempFetch"]] = {}


@dataclass
class TempFetch:
    series: list[tuple[datetime, float]] = field(default_factory=list)  # (UTC time, air temperature degC)
    updated_at: Optional[datetime] = None  # model run time given by MET Norway
    fetched_at: Optional[datetime] = None
    source: str = ""
    errors: list[str] = field(default_factory=list)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(UTC)


def parse_answer(data) -> tuple[list[tuple[datetime, float]], Optional[datetime]]:
    """(series, updated_at) from a Locationforecast JSON answer; bad entries are skipped."""
    props = data.get("properties") if isinstance(data, dict) else None
    if not isinstance(props, dict):
        raise ValueError("no 'properties' in the answer")
    updated = None
    try:
        updated = _time(props["meta"]["updated_at"])
    except Exception:
        pass
    series = []
    for item in props.get("timeseries") or []:
        try:
            t = _time(item["time"])
            v = item["data"]["instant"]["details"]["air_temperature"]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not -90 <= v <= 70:
                continue
            series.append((t, float(v)))
        except Exception:
            continue
    series.sort()
    return series, updated


def fetch_temperature(lat: float, lon: float, url: str = DEFAULT_URL, timeout_s: float = 15.0,
                      opener: Optional[Callable] = None) -> TempFetch:
    """Temperature forecast at one position. Never raises: problems are returned in ``errors``."""
    out = TempFetch(source=url, fetched_at=datetime.now(UTC))
    try:
        lat, lon = round(float(lat), 4), round(float(lon), 4)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (TypeError, ValueError):
        out.errors.append("No valid airport position - temperature forecast not downloaded.")
        return out
    key = (url, lat, lon)
    hit = _cache.get(key)
    if hit and opener is None and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    open_ = opener or (lambda req, timeout: https.urlopen(req, timeout))
    q = urllib.parse.urlencode({"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"})
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": USER_AGENT})
    try:
        with open_(req, timeout_s) as resp:
            body = resp.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("answer too large")
        out.series, out.updated_at = parse_answer(json.loads(body.decode("utf-8")))
    except Exception as exc:  # network, HTTP, JSON - reported, never fatal
        out.errors.append(f"Temperature forecast download failed: {exc}")
        return out
    if not out.series:
        out.errors.append("The temperature forecast answer had no temperatures - nothing used.")
        return out
    if opener is None:
        _cache[key] = (time.monotonic(), out)
    return out
