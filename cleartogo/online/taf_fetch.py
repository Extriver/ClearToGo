"""Fetch TAFs from the aviationweather.gov Data API (public, no account).

Operator decisions: TAFs for 'Generate TAFs' and the EDTO / alternate suggestions (2026-11-29/30, rule OPR-WXN-001);
TAFs and METARs on the Weather tab, decode only (2026-12-04, rule OPR-WXD-001). The request carries ICAO codes and a
generic client name - nothing about the user, the operator or the flight.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Callable, Optional

DEFAULT_URL = "https://aviationweather.gov/api/data/taf"
METAR_URL = "https://aviationweather.gov/api/data/metar"
USER_AGENT = "ClearToGo/1.0"
MAX_BYTES = 20_000_000  # largest answer read (a real one is a few kB)
_ICAO = re.compile(r"^[A-Z]{4}$")


@dataclass
class TafFetch:
    tafs: dict[str, str] = field(default_factory=dict)  # ICAO -> raw TAF exactly as received
    fetched_at: Optional[datetime] = None
    source: str = ""
    errors: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # asked for, no TAF in the answer


def fetch_tafs(codes: list[str], url: str = DEFAULT_URL, timeout_s: float = 15.0, batch: int = 40,
               opener: Optional[Callable] = None) -> TafFetch:
    """Latest TAF of each airport. Never raises: problems are returned in ``errors``."""
    want = list(dict.fromkeys(c.strip().upper() for c in codes if _ICAO.match(c.strip().upper())))
    out = TafFetch(source=url, fetched_at=datetime.now(UTC))
    open_ = opener or (lambda req, timeout: urllib.request.urlopen(req, timeout=timeout))
    for i in range(0, len(want), batch):
        part = want[i:i + batch]
        q = urllib.parse.urlencode({"ids": ",".join(part), "format": "json"})
        req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": USER_AGENT})
        try:
            with open_(req, timeout_s) as resp:
                body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:  # security audit 2026-12-07: a hostile answer cannot fill the memory
                raise ValueError("answer too large")
            data = json.loads(body.decode("utf-8")) if body.strip() else []
        except Exception as exc:  # network, HTTP, JSON - all reported, never fatal
            out.errors.append(f"TAF download failed for {', '.join(part)}: {exc}")
            continue
        if not isinstance(data, list):
            out.errors.append("Unexpected answer from the TAF service (not a list) - nothing used.")
            continue
        for item in data:
            if not isinstance(item, dict):
                continue
            icao = str(item.get("icaoId") or "").upper()
            raw = " ".join(str(item.get("rawTAF") or "").split())
            if icao not in part or not raw.startswith("TAF"):
                continue
            if str(item.get("mostRecent", "1")) == "0" and icao in out.tafs:
                continue  # keep the most recent one
            out.tafs[icao] = raw if raw.endswith("=") else raw + "="
    out.missing = [c for c in want if c not in out.tafs]
    return out


@dataclass
class MetarFetch:
    metars: dict[str, str] = field(default_factory=dict)  # ICAO -> latest raw METAR / SPECI exactly as received
    fetched_at: Optional[datetime] = None
    source: str = ""
    errors: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def fetch_metars(codes: list[str], url: str = METAR_URL, timeout_s: float = 15.0, batch: int = 40,
                 opener: Optional[Callable] = None) -> MetarFetch:
    """Latest METAR of each airport (Weather tab, OPR-WXD-001). Never raises: problems are returned in ``errors``."""
    want = list(dict.fromkeys(c.strip().upper() for c in codes if _ICAO.match(c.strip().upper())))
    out = MetarFetch(source=url, fetched_at=datetime.now(UTC))
    open_ = opener or (lambda req, timeout: urllib.request.urlopen(req, timeout=timeout))
    newest: dict[str, str] = {}
    for i in range(0, len(want), batch):
        part = want[i:i + batch]
        q = urllib.parse.urlencode({"ids": ",".join(part), "format": "json"})
        req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": USER_AGENT})
        try:
            with open_(req, timeout_s) as resp:
                body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:  # security audit 2026-12-07: a hostile answer cannot fill the memory
                raise ValueError("answer too large")
            data = json.loads(body.decode("utf-8")) if body.strip() else []
        except Exception as exc:  # network, HTTP, JSON - all reported, never fatal
            out.errors.append(f"METAR download failed for {', '.join(part)}: {exc}")
            continue
        if not isinstance(data, list):
            out.errors.append("Unexpected answer from the METAR service (not a list) - nothing used.")
            continue
        for item in data:
            if not isinstance(item, dict):
                continue
            icao = str(item.get("icaoId") or "").upper()
            raw = " ".join(str(item.get("rawOb") or "").split())
            if icao not in part or not raw:
                continue
            when = str(item.get("reportTime") or item.get("obsTime") or "")
            if icao in out.metars and when <= newest.get(icao, ""):
                continue  # keep the latest observation
            newest[icao] = when
            kind = "SPECI" if str(item.get("metarType", "")).upper() == "SPECI" else "METAR"
            text = raw if raw.startswith(("METAR", "SPECI")) else f"{kind} {raw}"
            out.metars[icao] = text if text.endswith("=") else text + "="
    out.missing = [c for c in want if c not in out.metars]
    return out
