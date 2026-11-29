"""Download the North Atlantic track messages from the FAA NOTAM Management Service (public JSON behind
https://nms.aim.faa.gov/nat). Operator decision 2026-11-30 (rule OPR-NAT-001). The request carries no data about the
user, the operator or the flight - it is a plain GET of the public message list."""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Callable, Optional

DEFAULT_URL = "https://nms.aim.faa.gov/datanat/nat.json"
USER_AGENT = "DispatchAssistant/1.0"


@dataclass
class NatFetch:
    items: list = field(default_factory=list)
    fetched_at: Optional[datetime] = None
    source: str = ""
    errors: list[str] = field(default_factory=list)


def fetch_nat(url: str = DEFAULT_URL, timeout_s: float = 15.0, opener: Optional[Callable] = None) -> NatFetch:
    """Never raises: problems are returned in ``errors``."""
    out = NatFetch(source=url, fetched_at=datetime.now(UTC))
    open_ = opener or (lambda req, timeout: urllib.request.urlopen(req, timeout=timeout))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with open_(req, timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        out.errors.append(f"NAT track download failed: {exc}")
        return out
    if not isinstance(data, list):
        out.errors.append("Unexpected answer from the NAT service (not a list) - nothing used.")
        return out
    out.items = data
    return out
