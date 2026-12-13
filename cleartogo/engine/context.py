"""Assessment context passed between checks for one airport."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from ..core.enums import AirportRole
from ..core.models import AircraftType, AirportDataInput, AirportInfo, Approach, Flight, Runway
from ..parsers.metar import Metar
from ..parsers.notam import Notam
from ..parsers.taf import Taf
from ..rules.rule import RuleSet
from .notam_analysis import NotamEffects


@dataclass
class AirportContext:
    flight: Flight
    role: AirportRole
    icao: str
    airport: Optional[AirportInfo]
    aircraft: Optional[AircraftType]
    data: Optional[AirportDataInput]
    metar: Optional[Metar]
    taf: Optional[Taf]
    notams: list[Notam]
    notam_nil_confirmed: bool
    window_start: Optional[datetime]
    window_end: Optional[datetime]
    now: datetime
    rules: RuleSet
    window_notes: list[str] = field(default_factory=list)
    window_assumed: bool = False
    flags: dict = field(default_factory=dict)  # facts exported to flight-level checks
    landing_minima: dict = field(default_factory=dict)  # approach label -> LandingMinima (landing_minima.py)
    # derived during evaluation (filled by earlier checks)
    notam_effects: Optional[NotamEffects] = None
    usable_runways: list[Runway] = field(default_factory=list)
    wind_ok_runways: Optional[list[str]] = None  # None -> not evaluated
    runway_wind: dict = field(default_factory=dict)  # runway -> (worst applicable XW, TW) kt
    available_approaches: list[Approach] = field(default_factory=list)
    runway_rows: list[dict] = field(default_factory=list)
    approach_rows: list[dict] = field(default_factory=list)
    # reported runway condition codes (SNOWTAM / dispatcher): runway -> {"rwycc": lowest, "codes": "5/5/4",
    # "source": text} - both ends of the runway (operator 2026-12-14)
    reported_rwycc: dict = field(default_factory=dict)

    @property
    def has_window(self) -> bool:
        return self.window_start is not None and self.window_end is not None

    @property
    def window_text(self) -> str:
        if not self.has_window:
            return "assessment period unknown"
        assert self.window_start and self.window_end
        return f"{self.window_start:%d %b %H:%MZ} - {self.window_end:%d %b %H:%MZ}"
