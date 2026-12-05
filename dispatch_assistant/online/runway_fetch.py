"""Download the OurAirports runway list (public domain) for Settings > 'Import runway records'.
Operator decision 2026-12-05 (rule OPR-RWY-001). Plain GET of the public file: no data about the user, the operator or
any flight is sent."""

from __future__ import annotations

import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Optional

DEFAULT_URL = "https://davidmegginson.github.io/ourairports-data/runways.csv"
USER_AGENT = "DispatchAssistant/1.0"
MAX_BYTES = 40 * 1024 * 1024


@dataclass
class RunwayFetch:
    data: bytes = b""
    source: str = ""
    errors: list[str] = field(default_factory=list)


def fetch_runways(url: str = DEFAULT_URL, timeout_s: float = 60.0, opener: Optional[Callable] = None) -> RunwayFetch:
    """Never raises: problems are returned in ``errors``."""
    out = RunwayFetch(source=url)
    open_ = opener or (lambda req, timeout: urllib.request.urlopen(req, timeout=timeout))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with open_(req, timeout_s) as resp:
            data = resp.read(MAX_BYTES + 1)
    except Exception as exc:  # noqa: BLE001
        out.errors.append(f"Runway list download failed: {exc}")
        return out
    if len(data) > MAX_BYTES:
        out.errors.append("Runway list larger than expected - not used.")
        return out
    out.data = data
    return out
