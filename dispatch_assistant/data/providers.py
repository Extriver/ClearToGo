"""Data-source provider interfaces.

The assessment engine never talks to a data source directly. Providers return
``AirportDataInput`` objects (raw text + source + retrieval timestamp), so an
authorised API provider can later replace manual entry without changing the
engine.

Phase 1 ships only the manual provider. See docs/DATA_SOURCES.md for the
investigation of authorised sources.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone

from ..core.models import AirportDataInput


class OperationalDataProvider(ABC):
    name: str = "abstract"
    authorised: bool = False

    @abstractmethod
    def fetch(self, icao: str) -> AirportDataInput:
        """Return raw METAR/TAF/NOTAM text for an airport. Must never fabricate data."""


class ManualProvider(OperationalDataProvider):
    """Data typed or pasted by the dispatcher."""

    name = "Manual entry (dispatcher)"
    authorised = True

    def __init__(self) -> None:
        self._store: dict[str, AirportDataInput] = {}

    def set(self, icao: str, metar: str = "", taf: str = "", notams: str = "", is_demo: bool = False,
            source: str | None = None) -> AirportDataInput:
        d = AirportDataInput(icao=icao.upper(), metar_raw=metar, taf_raw=taf, notam_raw=notams,
                             source=source or self.name, entered_at=datetime.now(timezone.utc), is_demo=is_demo)
        self._store[icao.upper()] = d
        return d

    def fetch(self, icao: str) -> AirportDataInput:
        return self._store.get(icao.upper(), AirportDataInput(icao=icao.upper(), source=self.name))
