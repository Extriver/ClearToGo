"""Core enumerations."""

from __future__ import annotations

from enum import Enum
from typing import Iterable


class Status(str, Enum):
    """Assessment status. Precedence (worst first): INVALID > UNKNOWN > CONDITIONAL > VALID."""

    VALID = "VALID"
    CONDITIONAL = "CONDITIONAL"
    UNKNOWN = "UNKNOWN"
    INVALID = "INVALID"
    NOT_APPLICABLE = "N/A"


_PRECEDENCE = {
    Status.VALID: 0,
    Status.CONDITIONAL: 1,
    Status.UNKNOWN: 2,
    Status.INVALID: 3,
}


def combine_status(statuses: Iterable[Status]) -> Status:
    """Combine statuses conservatively.

    - N/A entries are ignored.
    - No applicable entries at all -> UNKNOWN (nothing was assessed, so nothing is approved),
      unless every entry is N/A, in which case N/A.
    - UNKNOWN outranks CONDITIONAL: an unverifiable item can never be treated as acceptable.
    """
    items = list(statuses)
    applicable = [s for s in items if s != Status.NOT_APPLICABLE]
    if not applicable:
        return Status.NOT_APPLICABLE if items else Status.UNKNOWN
    return max(applicable, key=lambda s: _PRECEDENCE[s])


class AirportRole(str, Enum):
    DEPARTURE = "DEPARTURE"
    DESTINATION = "DESTINATION"
    DESTINATION_ALTERNATE = "DESTINATION ALTERNATE"
    TAKEOFF_ALTERNATE = "TAKE-OFF ALTERNATE"
    ENROUTE_ALTERNATE = "EN-ROUTE ALTERNATE"
    EDTO_ALTERNATE = "EDTO ALTERNATE"

    @property
    def is_arrival(self) -> bool:
        return self != AirportRole.DEPARTURE

    @property
    def is_alternate(self) -> bool:
        return self in (
            AirportRole.DESTINATION_ALTERNATE,
            AirportRole.TAKEOFF_ALTERNATE,
            AirportRole.ENROUTE_ALTERNATE,
            AirportRole.EDTO_ALTERNATE,
        )


class RuleSourceType(str, Enum):
    REGULATORY = "REGULATORY"
    OMA = "OM-A"
    AIRPORT = "AIRPORT"
    AIRCRAFT = "AIRCRAFT"
    DISPATCHER = "DISPATCHER"
    SYSTEM = "SYSTEM"


class VerificationStatus(str, Enum):
    PLACEHOLDER = "PLACEHOLDER"  # No approved content yet - evaluation returns UNKNOWN
    DEMO = "DEMO"  # Fictional/demonstration parameters - never operational
    DRAFT = "DRAFT"  # Transcribed from source document, not yet verified
    UNDER_REVIEW = "UNDER REVIEW"
    VERIFIED = "VERIFIED"  # Verified against approved documentation
    SUPERSEDED = "SUPERSEDED"
    SYSTEM = "SYSTEM"  # Built-in safety principle of the application

    @property
    def is_operational(self) -> bool:
        return self in (VerificationStatus.VERIFIED, VerificationStatus.SYSTEM)


class Severity(str, Enum):
    INFO = "INFO"
    ADVISORY = "ADVISORY"
    RESTRICTIVE = "RESTRICTIVE"
    CRITICAL = "CRITICAL"


class CheckCategory(str, Enum):
    DATA = "Airport data"
    AVAILABILITY = "Airport availability / hours"
    RUNWAY = "Runway availability"
    WIND = "Wind / crosswind / tailwind"
    APPROACH = "Approach availability"
    WEATHER = "Weather"
    RFF = "Rescue & firefighting"
    NOTAM = "NOTAM restrictions"
    COMMANDER = "Commander experience"
    EDTO = "EDTO"
    OMA = "OM-A compliance"
    REGULATORY = "Regulatory requirements"
    TAKEOFF_MINIMA = "Take-off minima"
    FLIGHT_DATA = "Flight data completeness"
    ALTERNATE_REQ = "Destination alternate requirement"
    TAKEOFF_ALT_REQ = "Take-off alternate requirement"
    FUEL = "Fuel (OM-A 10.1.8)"
    REMINDER = "OM-A reminders"  # requirements the application cannot compute, for the dispatcher to check
