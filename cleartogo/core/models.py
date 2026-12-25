"""Domain data classes used by the assessment engine.

These are plain dataclasses, independent of the database and of the UI.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Optional

from .enums import AirportRole, CheckCategory, Status


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- reference data


REFERENCE_RUNWAYS = "OurAirports reference list (NOT VERIFIED)"


@dataclass
class Runway:
    designator: str  # e.g. "09" or "27L" (single runway direction)
    true_heading_deg: Optional[float] = None  # used for wind components (METAR/TAF winds are TRUE)
    length_m: Optional[int] = None
    width_m: Optional[int] = None
    tora_m: Optional[int] = None
    toda_m: Optional[int] = None
    asda_m: Optional[int] = None
    lda_m: Optional[int] = None
    surface: str = ""
    lighting: str = ""  # free text, tokens recognised: HIRL MIRL LIRL REDL (edge), CL RCLL (centreline), RCLM
    # "" = entered by the dispatcher; REFERENCE_RUNWAYS = bundled OurAirports list (NOT VERIFIED, never saved)
    data_source: str = ""

    @property
    def is_reference(self) -> bool:
        return self.data_source == REFERENCE_RUNWAYS

    @property
    def lighting_tokens(self) -> set[str]:
        import re
        return set(re.split(r"[^A-Z0-9]+", self.lighting.upper())) - {""}

    @property
    def has_edge_lights(self) -> bool:
        return bool(self.lighting_tokens & {"HIRL", "MIRL", "LIRL", "REDL", "EDGE"})

    @property
    def has_centreline_lights(self) -> bool:
        return bool(self.lighting_tokens & {"CL", "RCLL", "CENTRELINE", "CENTERLINE"})

    @property
    def has_centreline_marking(self) -> bool:
        return "RCLM" in self.lighting_tokens

    @property
    def physical_id(self) -> str:
        """Identifier of the physical runway: '09' and '27' -> '09/27'; '09L' and '27R' -> '09L/27R'."""
        import re
        m = re.match(r"^(\d{2})([LCR]?)$", self.designator.upper())
        if not m:
            return self.designator.upper()
        n, side = int(m.group(1)), m.group(2)
        rn = (n + 18 - 1) % 36 + 1
        rside = {"L": "R", "R": "L", "C": "C", "": ""}[side]
        a, b = f"{n:02d}{side}", f"{rn:02d}{rside}"
        return "/".join(sorted([a, b]))


APPROACH_CATEGORIES = ("CAT I", "CAT II", "CAT III", "NPA", "CIRCLING", "VISUAL")


def default_approach_category(approach_type: str) -> str:
    t = approach_type.upper()
    if t in ("ILS", "GLS", "PAR", "MLS"):
        return "CAT I"
    if t in ("CIRCLING", "CTL"):
        return "CIRCLING"
    if t == "VISUAL":
        return "VISUAL"
    return "NPA"  # LOC, VOR, NDB, RNP (LNAV), ... - must be confirmed from the chart


@dataclass
class Approach:
    runway: str
    approach_type: str  # ILS, LOC, RNP, VOR, NDB, VISUAL, CIRCLING ...
    name: str = ""
    minimum_height_ft: Optional[int] = None  # DH / MDH above threshold (circling: MDH above aerodrome)
    minimum_visibility_m: Optional[int] = None  # required visibility / RVR
    required_navaids: list[str] = field(default_factory=list)  # navaid identifiers
    is_precision: bool = False
    category: str = ""  # CAT I / CAT II / CAT III / NPA / CIRCLING / VISUAL (OM-A 10.1.5.4 table rows)
    alternate_minima_authorized: bool = True  # False if the chart states alternate minima not authorised
    # Published-minima metadata (Approach Minima Database). vis_kind "VIS" or "RVR"; "" = legacy entry (unspecified)
    vis_kind: str = ""
    vis_text: str = ""  # original published value, e.g. "RVR 1800 FT", "1/2 SM"
    lighting_class: str = ""  # OM-A 10.1.5.2.8 lighting row: HI / OTHER / NONE / "" unknown
    source: str = ""  # chart reference / date / aircraft category the values come from
    # OM-A 10.1.5.2.3 / 10.1.5.2.4 facility class: FULL (ALS >= 720 m) / INTERMEDIATE (420-719 m) /
    # BASIC (< 420 m) / NIL / "" not entered
    approach_lighting: str = ""
    faf_mm: bool = False  # LOC approach with FAF and middle marker (OM-A 10.1.5.2.3 note 5)
    chart_id: Optional[int] = None  # Approach Minima Database entry it comes from

    def __post_init__(self) -> None:
        if not self.category:
            self.category = default_approach_category(self.approach_type)

    @property
    def label(self) -> str:
        return self.name or f"{self.approach_type} RWY {self.runway}"

    @property
    def is_straight_in(self) -> bool:
        return self.category in ("CAT I", "CAT II", "CAT III", "NPA")


BELOW_SEA_LEVEL_FT = 80  # an aerodrome down to 80 ft below MSL (EHAM -11, Atyrau -72) may have DA/MDA below DH/MDH


@dataclass
class ChartMinima:
    """Published minima of one approach for one aircraft category, as entered from the Jeppesen chart."""

    aircraft_cat: str  # A / B / C / D
    da_ft: Optional[int] = None  # DA (altitude)
    dh_ft: Optional[int] = None  # DH (height)
    mda_ft: Optional[int] = None
    mdh_ft: Optional[int] = None
    vis_value: str = ""  # original text, e.g. "800", "1/2", "1 1/4"
    vis_unit: str = ""  # M / KM / SM
    rvr_value: str = ""  # original text, e.g. "550", "1800"
    rvr_unit: str = ""  # M / FT
    remarks: str = ""

    def visibility(self):
        from .units import make_visibility
        return make_visibility("VIS", self.vis_value, self.vis_unit) if self.vis_value and self.vis_unit else None

    def rvr(self):
        from .units import make_visibility
        return make_visibility("RVR", self.rvr_value, self.rvr_unit) if self.rvr_value and self.rvr_unit else None

    def validate(self) -> list[str]:
        """Entry problems (empty list = consistent). Nothing is corrected automatically."""
        from .units import RVR_UNITS, VIS_UNITS
        out = []
        if self.aircraft_cat not in ("A", "B", "C", "D"):
            out.append("aircraft category must be A, B, C or D")
        for name in ("da_ft", "dh_ft", "mda_ft", "mdh_ft"):
            v = getattr(self, name)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
                return [f"{name.split('_')[0].upper()} must be a whole number of feet"]  # not comparable below
            if v is not None and not (0 <= v <= 20000):
                out.append(f"{name.split('_')[0].upper()} {v} ft out of range")
        if self.dh_ft is not None and self.mdh_ft is not None:
            out.append("enter DA/DH (precision) OR MDA/MDH (non-precision), not both")
        # an altitude below its height only at an aerodrome below sea level (EHAM -11 ft, EHRD -15 ft): allowed
        # down to BELOW_SEA_LEVEL_FT, beyond that it is an entry error
        if self.da_ft is not None and self.dh_ft is not None and self.da_ft < self.dh_ft - BELOW_SEA_LEVEL_FT:
            out.append("DA is lower than DH")
        if self.mda_ft is not None and self.mdh_ft is not None and self.mda_ft < self.mdh_ft - BELOW_SEA_LEVEL_FT:
            out.append("MDA is lower than MDH")
        if self.vis_value and (self.vis_unit not in VIS_UNITS or self.visibility() is None):
            out.append(f"visibility '{self.vis_value} {self.vis_unit}' not understood (units {', '.join(VIS_UNITS)})")
        elif "/" in self.vis_value and self.vis_unit != "SM":
            out.append(f"visibility '{self.vis_value} {self.vis_unit}': a fraction is statute miles - choose SM")
        if "/" in self.rvr_value:
            out.append(f"RVR '{self.rvr_value}': RVR is a whole number of metres or feet")
        if self.rvr_value and (self.rvr_unit not in RVR_UNITS or self.rvr() is None):
            out.append(f"RVR '{self.rvr_value} {self.rvr_unit}' not understood (units {', '.join(RVR_UNITS)})")
        if not (self.vis_value or self.rvr_value):
            out.append("no visibility / RVR minimum entered")
        if all(getattr(self, n) is None for n in ("da_ft", "dh_ft", "mda_ft", "mdh_ft")):
            out.append("no DA/DH or MDA/MDH entered")
        return out


@dataclass
class ApproachChart:
    """One published approach (Jeppesen chart), entered manually by the dispatcher."""

    icao: str
    runway: str
    approach_type: str  # ILS, LOC, RNAV, RNP, VOR, NDB, GLS, CIRCLING ...
    oma_category: str  # OM-A table row: CAT I / CAT II / CAT III / NPA / CIRCLING
    name: str = ""
    lighting_req: str = ""  # applicable runway / approach lighting requirements (free text from the chart)
    lighting_class: str = ""  # OM-A 10.1.5.2.8: HI (HI approach + runway lighting) / OTHER / NONE / "" unknown
    tdze_ft: Optional[int] = None  # TDZE / threshold elevation (to derive a height from a DA/MDA)
    remarks: str = ""
    chart_ref: str = ""  # e.g. "11-1"
    chart_date: str = ""  # chart revision / effective date as printed
    last_verified: Optional[date] = None
    needs_verification: bool = False
    minima: list[ChartMinima] = field(default_factory=list)
    id: Optional[int] = None
    alternate_minima_authorized: bool = True  # False: chart says alternate minima not authorised (OM-A 10.1.5.4)
    approach_lighting: str = ""  # FULL / INTERMEDIATE / BASIC / NIL / "" (OM-A 10.1.5.2.3 / 10.1.5.2.4)
    faf_mm: bool = False

    @property
    def label(self) -> str:
        return self.name or (f"{self.approach_type} RWY {self.runway}" if self.runway else self.approach_type)

    @property
    def verification_due(self) -> bool:
        return self.needs_verification or self.last_verified is None

    def minima_for(self, cat: str) -> Optional[ChartMinima]:
        return next((m for m in self.minima if m.aircraft_cat == cat.upper()), None)


@dataclass
class AirportInfo:
    icao: str
    name: str
    iata: str = ""
    country: str = ""
    jurisdiction: str = ""  # authority label, informational only in Phase 1
    elevation_ft: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    operating_hours: str = ""  # "H24" or "HHMM-HHMM" (UTC); empty = unknown
    rff_category: Optional[int] = None
    runways: list[Runway] = field(default_factory=list)
    approaches: list[Approach] = field(default_factory=list)
    is_demo: bool = False
    data_source: str = ""
    notes: str = ""
    # OM-A 2.3.7 / 10.1.4.3 data (from "ISRAIR Authorized Airports & Preferred Alternates")
    oma_category: str = ""  # "A", "B", "C" or "" (not recorded)
    authorized_uses: list[str] = field(default_factory=list)  # DESTINATION / ALTERNATE / REFUELING; [] = unknown
    isolated: bool = False  # isolated aerodrome (OM-A 10.1.5.4 / 10.1.8.4)
    us_special_pic: bool = False  # USA Special PIC airport (OM-A 10.1.4.3)
    # type approvals from imported 'Authorized Airports' lists: family -> {marking, needs_review, issues, list}
    type_approvals: dict[str, dict] = field(default_factory=dict)
    approval_lists_loaded: list[str] = field(default_factory=list)  # families whose list has been imported
    reference_stub: bool = False  # True: not in the airport DB - record built from an approval list only
    # Approach Minima Database. ops_region is an INPUT CONVENTION only (default units) - it never drives
    # regulatory applicability (USA / Canada OM-A provisions stay keyed on the country, see ``region``).
    ops_region: str = ""
    country_source: str = ""  # "" = entered in the record; otherwise where the country came from (reference list)
    vis_unit_default: str = ""  # M / KM / SM
    rvr_unit_default: str = ""  # M / FT
    charts: list[ApproachChart] = field(default_factory=list)

    @property
    def region(self) -> str:
        """'USA', 'CANADA' or '' - used ONLY where the OM-A explicitly gives USA/Canada provisions."""
        c = self.country.strip().upper()
        if c in ("USA", "US", "UNITED STATES", "UNITED STATES OF AMERICA"):
            return "USA"
        if c in ("CANADA", "CA", "CAN"):
            return "CANADA"
        return ""

    @property
    def unit_defaults(self) -> tuple[str, str]:
        """(visibility unit, RVR unit) for minima typed without a unit: the airport record's own setting, else its
        input region, else its country (USA / Canada: SM and feet, as printed on their charts), else metres."""
        from .units import region_defaults
        if self.ops_region:
            vis, rvr = region_defaults(self.ops_region)
        else:
            vis, rvr = region_defaults({"USA": "UNITED STATES", "CANADA": "CANADA"}.get(self.region, ""))
        return (self.vis_unit_default or vis), (self.rvr_unit_default or rvr)


@dataclass
class AircraftType:
    code: str
    name: str
    engine_count: Optional[int] = None
    max_crosswind_kt: Optional[float] = None  # fallback when no OM-A crosswind table exists for the type
    max_tailwind_kt: Optional[float] = None
    min_runway_length_m: Optional[int] = None
    min_runway_width_m: Optional[int] = None
    required_rff_category: Optional[int] = None  # fallback when not defined by OM-A 10.1.4.2
    is_demo: bool = False
    data_source: str = ""
    approach_category: str = ""  # ICAO aircraft approach category (A-D)
    oma_family: str = ""  # key into OM-A tables, e.g. "A320" / "A330"
    # typical landing Vref entered by the operator (operator 2026-12-25): used for the USA / Canada approach category
    # when the flight has no Vref of its own; the flight's Vref always wins
    default_vref_kt: Optional[int] = None


# --------------------------------------------------------------------------- flight input


@dataclass
class Flight:
    flight_number: str
    flight_date: Optional[date]
    departure: str
    destination: str
    alternates: list[str] = field(default_factory=list)
    registration: str = ""
    aircraft_type: str = ""
    etd: Optional[datetime] = None  # UTC - EFFECTIVE departure time (ETD if entered, otherwise STD)
    eta: Optional[datetime] = None  # UTC - EFFECTIVE arrival time (ETA if entered, otherwise STA)
    std: Optional[datetime] = None  # scheduled times (record)
    sta: Optional[datetime] = None
    times_basis: str = "ETD/ETA"  # "STD/STA" when no estimates were entered
    commander_name: str = ""
    dispatcher_name: str = ""  # the dispatcher who prepared the flight (Dispatch Flow: required, operator 2026-12-13)
    commander_category: str = ""  # "EXPERIENCED" / "INEXPERIENCED" (OM-A 6.1.4) / "" not entered
    edto: bool = False
    edto_diversion_time_min: Optional[int] = None
    remarks: str = ""
    is_demo: bool = False
    alternate_times_min: dict[str, int] = field(default_factory=dict)  # flight time destination -> alternate (legacy)
    # earliest / latest ETA at each destination alternate, minutes after ETD (OM-A 10.1.5.1.2 / 10.1.5.4)
    alternate_eta_windows: dict[str, list[int]] = field(default_factory=dict)
    takeoff_alternate: str = ""
    takeoff_alternate_time_min: Optional[int] = None  # flight time departure -> T/O alternate (OEI)
    crew_cat23_qualified: bool = False  # crew qualified to use CAT II/III minima / credit
    vref_kt: Optional[int] = None  # planned landing Vref (USA / Canada approach category, OPR-USCAN-001)
    captain_narrow_runway_trained: bool = False  # OM-A 10.3.18.3.4.5
    edto_alternates: list[str] = field(default_factory=list)  # EDTO en-route alternates
    # OFP fuel figures in kg (entered by the dispatcher). Keys: block, taxi, trip, contingency, alternate,
    # final_reserve, additional, extra, holding_ff (kg/h at 1500 ft), cruise_ff (kg/h, isolated destination)
    fuel: dict[str, int] = field(default_factory=dict)
    fuel_tankering: bool = False
    edto_eep: Optional[datetime] = None  # EDTO entry point time (UTC), entered by the dispatcher
    edto_exp: Optional[datetime] = None  # EDTO exit point time (UTC), entered by the dispatcher
    # minutes after ETD of the earliest / latest ETA at each EDTO alternate (from the CFP)
    edto_alternate_windows: dict[str, list[int]] = field(default_factory=dict)
    # planned approach at each EDTO alternate, entered by the dispatcher (used when the airport database has no
    # minima): {"approach": "CAT I" | "NPA" | "CIRCLING", "runway": "26", "min_ft": DH/MDH, "vis_m": visibility}
    edto_alternate_minima: dict[str, dict] = field(default_factory=dict)
    # EDTO diversion time chosen per EDTO alternate (120 / 180 min; operator 2026-12-06, OPR-EDTO180-001);
    # an alternate not listed = 120 min
    edto_alternate_minutes: dict[str, int] = field(default_factory=dict)
    # 60-minute en-route airports - NOT EDTO; WX window in
    # minutes after ETD, entered by the dispatcher. Planning minima: the airport country's alternate table
    enroute_alternates: list[str] = field(default_factory=list)
    enroute_alternate_windows: dict[str, list[int]] = field(default_factory=dict)
    # approach chosen per airport in the Dispatch Flow (same snapshot format; any role except departure)
    planned_approaches: dict[str, dict] = field(default_factory=dict)
    # Dispatch Flow (operator 2026-11-17): planning on the TAF only - METARs are not used or required
    forecast_only: bool = False
    # runway condition codes entered by the dispatcher (operator 2026-12-14): {ICAO: {runway: "5/5/4"}}
    runway_conditions: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def commander_inexperienced(self) -> Optional[bool]:
        c = self.commander_category.strip().upper()
        if c.startswith("INEXPERIENCED"):
            return True
        if c.startswith("EXPERIENCED"):
            return False
        return None

    @property
    def flight_time_min(self) -> Optional[int]:
        if self.etd and self.eta:
            return int((self.eta - self.etd).total_seconds() // 60)
        return None


@dataclass
class AirportDataInput:
    """Raw operational data supplied for one airport (manual entry or provider)."""

    icao: str
    metar_raw: str = ""
    taf_raw: str = ""
    notam_raw: str = ""
    runways_raw: str = ""  # runway line of the pasted company briefing, e.g. "08/26  11052 15/33  9584" (ft)
    snowtam_raw: str = ""  # SNOWTAMs of the airport (runway condition codes, operator 2026-12-14)
    source: str = "Manual entry (dispatcher)"
    entered_at: datetime = field(default_factory=utcnow)
    is_demo: bool = False


# --------------------------------------------------------------------------- assessment results


@dataclass
class CheckResult:
    category: CheckCategory
    status: Status
    title: str = ""
    reasons: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    rule_refs: list[str] = field(default_factory=list)
    missing_info: list[str] = field(default_factory=list)
    pending_implementation: bool = False

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.category.value


@dataclass
class DataSourceRecord:
    kind: str  # METAR / TAF / NOTAM / AIRPORT DB / AIRCRAFT DB
    source: str
    timestamp: Optional[datetime]
    note: str = ""


@dataclass
class AirportAssessment:
    icao: str
    role: AirportRole
    airport_name: str
    status: Status
    implemented_checks_status: Status
    window_start: Optional[datetime]
    window_end: Optional[datetime]
    checks: list[CheckResult] = field(default_factory=list)
    metar_raw: str = ""
    metar_summary: list[str] = field(default_factory=list)
    taf_raw: str = ""
    taf_summary: list[str] = field(default_factory=list)
    notam_items: list[dict[str, Any]] = field(default_factory=list)
    runway_rows: list[dict[str, Any]] = field(default_factory=list)
    approach_rows: list[dict[str, Any]] = field(default_factory=list)
    data_sources: list[DataSourceRecord] = field(default_factory=list)
    parse_messages: list[str] = field(default_factory=list)
    is_demo_data: bool = False
    flags: dict[str, Any] = field(default_factory=dict)  # facts used by flight-level checks

    def check(self, category: CheckCategory) -> Optional[CheckResult]:
        return next((c for c in self.checks if c.category == category), None)

    @property
    def missing_info(self) -> list[str]:
        out: list[str] = []
        for c in self.checks:
            for m in c.missing_info:
                if m not in out:
                    out.append(m)
        return out


@dataclass
class AppliedRule:
    rule_id: str
    title: str
    source_type: str
    reference: str
    revision: str
    verification_status: str


@dataclass
class FlightAssessment:
    flight: Flight
    status: Status
    implemented_checks_status: Status
    generated_at: datetime
    engine_version: str
    flight_checks: list[CheckResult] = field(default_factory=list)
    airports: list[AirportAssessment] = field(default_factory=list)
    rules_applied: list[AppliedRule] = field(default_factory=list)
    uses_demo_content: bool = True
    disclaimers: list[str] = field(default_factory=list)

    def all_checks(self) -> list[tuple[str, CheckResult]]:
        out = [("FLIGHT", c) for c in self.flight_checks]
        for a in self.airports:
            out.extend((a.icao, c) for c in a.checks)
        return out


# --------------------------------------------------------------------------- serialization


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Enum):
        return obj.value
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return str(obj)


def to_json(obj: Any) -> str:
    data = dataclasses.asdict(obj) if dataclasses.is_dataclass(obj) else obj
    return json.dumps(data, default=_json_default, indent=1)
