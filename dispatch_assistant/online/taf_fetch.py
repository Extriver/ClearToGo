"""Fetch TAFs from the aviationweather.gov Data API (public, no account).

Operator decision 2026-11-29 (rule OPR-WXN-001): used ONLY to suggest replacement EDTO airports. The request carries
ICAO codes and a generic client name - nothing about the user, the operator or the flight.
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
USER_AGENT = "DispatchAssistant/1.0"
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
                body = resp.read()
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
