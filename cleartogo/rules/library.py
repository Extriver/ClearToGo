"""Built-in rule library.

IMPORTANT
---------
* OM-A rules live in ``oma_rev41.py`` (Phase 2, DRAFT until verified).
* No rule in THIS file is derived from the airline's OM-A.
* DEMO rules replaced by OM-A rules are listed in ``oma_rev41.SUPERSEDES`` and
  are deactivated (SUPERSEDED) automatically.
* DEMO rules contain FICTIONAL demonstration parameters so the engine can be
  exercised. They are NOT operational values.
* PLACEHOLDER rules mark requirements that need the airline's documentation.
  Checks that depend on them return UNKNOWN until they are implemented.
* SYSTEM rules are built-in safety principles of the application itself.

Rule ID convention:  SYS-*  system principle
                     DEMO-* demonstration parameters (replace in Phase 2)
                     PH-*   placeholder awaiting OM-A / regulatory content
"""

from __future__ import annotations

from ..core.enums import RuleSourceType as Src
from ..core.enums import Severity as Sev
from ..core.enums import VerificationStatus as V
from .rule import Rule

DEMO_NOTE = "DEMONSTRATION VALUE ONLY - not taken from the OM-A or any regulation."


def oma_source() -> tuple[list[Rule], dict[str, list[str]], str]:
    """(OM-A rules, rules they supersede, where from): 'built-in' when running from the source code, 'imported'
    from this computer's OM-A rules pack in the installed application (the public installer carries no OM-A
    content, operator 2026-12-04), or 'missing' - then there is no OM-A rule and every result is UNKNOWN."""
    try:
        from .oma_rev41 import SUPERSEDES, oma_rules
        return oma_rules(), SUPERSEDES, "built-in"
    except ImportError:
        pass
    from .oma_pack import installed_pack
    pack = installed_pack()
    if pack is not None:
        return pack.rules, pack.supersedes, "imported"
    return [], {}, "missing"


def oma_fleet() -> list:
    """The operator's fleet types (AircraftType): built into the source copy, else from the imported OM-A rules pack,
    else none. Never in the installer (operator 2026-12-07)."""
    try:
        from .oma_rev41 import oma_aircraft
        return oma_aircraft()
    except ImportError:
        pass
    from .oma_pack import installed_pack
    pack = installed_pack()
    return list(pack.aircraft) if pack is not None else []


def default_rules() -> list[Rule]:
    """All built-in rules: Phase 1 library (with superseded rules deactivated) + OM-A Rev 41 rules."""
    oma, supersedes, _ = oma_source()

    rules = _phase1_rules()
    for r in rules:
        if r.rule_id in supersedes:
            r.verification_status = V.SUPERSEDED
            r.is_active = False
            r.notes = f"Superseded by {', '.join(supersedes[r.rule_id])} (OM-A rules)."
    return rules + oma


def _phase1_rules() -> list[Rule]:
    return [
        # ------------------------------------------------------------- system principles
        Rule("SYS-001", "Missing information is never treated as suitable",
             "If information required by a check is missing, stale, or cannot be parsed, the check "
             "returns UNKNOWN. Absence of data never implies an airport is suitable.",
             Src.SYSTEM, "General", source_document="Application safety principles",
             logic_ref="all checks", severity=Sev.CRITICAL, verification_status=V.SYSTEM),
        Rule("SYS-002", "Uninterpretable NOTAMs require manual review",
             "Any NOTAM that cannot be interpreted reliably, or whose schedule cannot be evaluated, "
             "is flagged for manual review and sets the NOTAM check to CONDITIONAL.",
             Src.SYSTEM, "NOTAM", source_document="Application safety principles",
             logic_ref="NotamCheck", severity=Sev.CRITICAL, verification_status=V.SYSTEM),
        Rule("DEMO-NOTAM-001", "NOTAM categories treated as informational",
             "NOTAM categories listed here are reported as informational (VALID) when interpreted with "
             "confidence; all other active NOTAM categories without a dedicated check are flagged "
             "CONDITIONAL for review. Default: empty list (everything is reviewed).",
             Src.DISPATCHER, "NOTAM", logic_ref="NotamCheck",
             parameters={"informational_categories": []},
             verification_status=V.DEMO, severity=Sev.ADVISORY,
             required_information="Airline policy on which NOTAM types require dispatcher action."),
        Rule("OPR-WX-001", "METAR / TAF validity (operator policy)",
             "Operator policy 2026-11-16: METAR and TAF are used according to their own expiry. TAF: within its "
             "validity period (DDHH/DDHH) only; no separate age limit (an amended TAF must be entered when issued). "
             "METAR: valid 2 h from observation when it contains a TREND (NOSIG / BECMG / TEMPO; ICAO Annex 3 trend "
             "validity); without TREND, valid until the next routine report. A METAR is required when the assessed "
             "time is within 2 h of now.",
             Src.DISPATCHER, "Weather", source_document="Operator decision (dispatcher, 2026-11-16)",
             logic_ref="WeatherCheck / TakeoffMinima",
             parameters={"metar_trend_validity_min": 120, "metar_no_trend_validity_min": 60,
                         "metar_required_within_min": 120},
             verification_status=V.DRAFT, severity=Sev.RESTRICTIVE,
             required_information="Confirm the validity of a METAR without TREND (routine interval 60 min, or 30 min "
                                  "at half-hourly stations)."),
        Rule("OPR-MGR-001", "Duty manager involvement - forecast close to the final minimum",
             "Company procedure 2026-11-24 ('מרכז השליטה - בדיקת מינימות לפי אזורי הפעלה', section 4): after the final "
             "cumulative minimum is calculated, the duty manager must be involved when the forecast ceiling is up to "
             "200 ft above the final minimum, the forecast visibility is up to 1/4 SM above it, or FZFG / FZRA (also "
             "light) is forecast. These thresholds are not an addition to the minimum and do not replace it. "
             "(Runway condition code and TEMPO / PROB items of the procedure: not implemented - operator 2026-11-24.)",
             Src.DISPATCHER, "Weather", source_document="Company procedure (dispatch, 2026-11-24)",
             logic_ref="checks.check_weather (manager_items)",
             parameters={"ceiling_margin_ft": 200, "vis_margin_m": 402, "freezing_codes": ["FZFG", "FZRA"]},
             verification_status=V.DRAFT, severity=Sev.RESTRICTIVE),
        Rule("OPR-WXD-001", "Online TAF / METAR on the Weather tab (decode only)",
             "Operator decision 2026-12-04: on the Weather tab the latest TAFs and METARs of the ICAO codes typed by "
             "the dispatcher may be downloaded from the source below and decoded. Information only: nothing is "
             "passed to a flight (Dispatch Flow uses the TAF box; its 'Generate TAFs' is rule OPR-WXN-001). The "
             "downloaded text keeps a source line with the time of the download. METARs are not downloaded anywhere "
             "else; NOTAMs are never downloaded. A failed download is reported, never replaced by other data.",
             Src.DISPATCHER, "Weather", source_document="Operator decision (dispatcher, 2026-12-04)",
             logic_ref="online.taf_fetch.fetch_metars / ui.pages.weather",
             parameters={"taf_url": "https://aviationweather.gov/api/data/taf",
                         "metar_url": "https://aviationweather.gov/api/data/metar", "timeout_s": 15,
                         "max_airports": 40},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-TMP-001", "Online temperature forecast at the destination (fuel tankering)",
             "Operator decision 2026-12-20: for the fuel tankering check the hourly air-temperature forecast for the "
             "destination position may be downloaded from MET Norway Locationforecast (public, free, commercial use "
             "allowed with attribution: 'Weather data from MET Norway'). The request carries only the latitude / "
             "longitude (4 decimals) and a generic program name. It is a weather-model forecast, not an official "
             "aviation forecast: shown with its source and time, used only for the tankering advice (never for "
             "minima), and the dispatcher may overwrite it. A failed download leaves the landing OAT unknown.",
             Src.DISPATCHER, "Weather", source_document="Operator decision (dispatcher, 2026-12-20)",
             logic_ref="online.temp_fetch / engine.tankering",
             parameters={"source_url": "https://api.met.no/weatherapi/locationforecast/2.0/compact",
                         "timeout_s": 15},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-WXN-001", "Online TAFs - 'Generate TAFs' and EDTO / alternate suggestions",
             "Operator decision 2026-11-29: to suggest replacement EDTO airports (authorised airports whose 120 min "
             "circle covers the EDTO part of the route the failed airport leaves; EDTO part = beyond 60 min of every "
             "authorised airport) and destination alternates (authorised airports within the 120 min distance of "
             "the route, nearest to the destination; fuel and alternate time remain the dispatcher's check), the "
             "latest TAFs may be downloaded from the source below. A suggested airport is added to the flight only "
             "when the dispatcher chooses it; its TAF is then put in the TAF box with its source line. A downloaded "
             "TAF is acceptable for the dispatch (operator, Q45a). 'Generate TAFs' (operator 2026-11-30) downloads the latest "
             "TAF of every flight airport into the TAF box with its source line; the newest TAF of an airport is used. Pressing "
             "Calculate in the Dispatch Flow does the same first (operator 2026-12-20): only TAFs not already in the box are "
             "added; if the download fails the flight is calculated with the TAFs in the box and the status line says the "
             "TAFs were NOT updated; reopening a saved flight does not download. A chosen airport replaces the failed one (EDTO: its step 3 row and WX window; alternate: its place). NOTAMs are not downloaded - without "
             "pasted NOTAMs a suggestion is never better than CONDITIONAL. A failed or partial download gives UNKNOWN "
             "(SYS-001). A replacement EDTO airport is checked in the WX window of the airport it replaces; otherwise "
             "the whole flight (STD-STA).",
             Src.DISPATCHER, "Weather", source_document="Operator decision (dispatcher, 2026-11-29)",
             logic_ref="engine.edto_suggest / online.taf_fetch",
             parameters={"source_url": "https://aviationweather.gov/api/data/taf", "timeout_s": 15, "max_airports": 60,
                         # destination alternates: authorised airports within the 120 min distance of the route
                         # (operator 2026-11-29, Q45c), nearest to the destination first
                         "dest_alt_max": 15,
                         "show_max": 5},  # relevant airports shown per role (all on request)
             verification_status=V.DRAFT, severity=Sev.ADVISORY),
        Rule("OPR-NAT-001", "North Atlantic tracks - downloaded from the FAA (information only)",
             "Operator decision 2026-11-30: the current NAT track messages are downloaded from the FAA NOTAM "
             "Management Service (public page https://nms.aim.faa.gov/nat, data below) to tell whether OTS tracks "
             "in the flight's direction are valid when it crosses 30W. Time at 30W from the flight plan EET/ (a 30W "
             "point, else the oceanic FIR boundary - approximate); without it the whole flight is compared and the "
             "answer is only 'possible'. Information only: never changes a flight status; the oceanic clearance "
             "decides. A failed download gives 'unknown'. The published tracks can also be drawn on the EDTO Map, one "
             "colour per track (operator 2026-12-04).",
             Src.DISPATCHER, "En-route", source_document="Operator decision (dispatcher, 2026-11-30)",
             logic_ref="engine.nat / online.nat_fetch",
             parameters={"source_url": "https://nms.aim.faa.gov/datanat/nat.json", "timeout_s": 15},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-UPD-001", "Application updates - read from the public releases repository",
             "Operator decision 2026-12-04: the installed application asks the public GitHub repository "
             "Extriver/ClearToGo-releases at start, every hour and on 'Check for updates' whether a newer version "
             "is published, and installs it when the dispatcher agrees ('Update to x.y.z'). Only the release list "
             "and the update package are downloaded; no flight, weather or user data is sent. The releases carry no "
             "OM-A content (OM-A rules are imported on each computer). A failed check changes nothing.",
             Src.DISPATCHER, "System", source_document="Operator decision (dispatcher, 2026-12-04)",
             logic_ref="online.app_update / ui.updates",
             parameters={"releases_repo": "https://github.com/Extriver/ClearToGo-releases", "check_every_h": 1},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-LIC-001", "License key list - a key works only while the supplier lists it",
             "Operator decision 2026-12-07: the installed application reads the signed list of valid license keys "
             "(fingerprints only, no names) from the supplier's public repository at start and every hour (no access "
             "code; a changed list is refused by its signature). A revoked, deleted or expired key closes the application and asks for a new key. "
             "Without a connection the last list is used for 7 days, then 'Try again' (the key is never asked for "
             "again because of a missing connection). Only the list is downloaded; no flight, weather or user data is "
             "sent.",
             Src.DISPATCHER, "System", source_document="Operator decision (dispatcher, 2026-12-07)",
             logic_ref="online.keylist / ui.license_dialog",
             parameters={"check_every_h": 1, "offline_days": 7},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-RWY-001", "Runway reference list - OurAirports (where no runways are entered)",
             "Operator decision 2026-12-05: where the airport database has no runways, the runways of the "
             "OurAirports list (public domain; true heading, length, width) are used, marked NOT VERIFIED and never "
             "stored; a wind result based on them is at most CONDITIONAL ('check against the chart'). The list is "
             "bundled with the application; Settings > 'Import runway records' downloads the current list from "
             "OurAirports (plain request, no data sent) or reads a downloaded file, and replaces it for this "
             "computer. A failed or incomplete download changes nothing.",
             Src.DISPATCHER, "Runway", source_document="Operator decision (dispatcher, 2026-12-05)",
             logic_ref="data.geodata.reference_runways / data.runway_ref / online.runway_fetch",
             parameters={"source_url": "https://davidmegginson.github.io/ourairports-data/runways.csv",
                         "timeout_s": 60},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-TKD-001", "Jeppesen Trip Kit - downloaded with the company trip kit link (minima import)",
             "Operator decision 2026-12-04: Approach Minima Database > Import Jeppesen trip kit > 'Download with "
             "trip kit link' downloads the terminal charts (coverage EJEP02) of the airports on the active "
             "authorised-airport lists from tripkit.jeppesen.com into the local trip kit folder; the previous "
             "downloaded trip kit is replaced only when the whole download succeeded. A link Jeppesen refuses is "
             "reported as expired. The link is a credential: kept only in the Windows user settings when the "
             "dispatcher ticks 'Remember', never in the database or the project. Minima read from the charts are "
             "imported only by the dispatcher and are NOT VERIFIED. Chart minima as printed in the approach box "
             "(register Q48, operator 2026-12-04).",
             Src.DISPATCHER, "Aerodromes", source_document="Operator decision (dispatcher, 2026-12-04)",
             logic_ref="online.tripkit_fetch / data.tripkit_import",
             parameters={"coverage": "EJEP02", "batch": 15},
             verification_status=V.DRAFT, severity=Sev.INFO),
        Rule("OPR-NOTAM-002","NOTAMs not relevant for the operator (fuel type, publications / contacts)",
             "Operator decision 2026-11-17: (1) the fleet uses JET A-1 only - fuel NOTAMs that concern only other fuel "
             "types (100LL, AVGAS, MOGAS, UL91) are not relevant; fuel NOTAMs about JET A-1 or fuel in general remain "
             "relevant. (2) Publication amendments about services / contacts and telephone, fax, e-mail or handling "
             "contact changes are not relevant. An amendment that mentions runways, distances, approaches, navaids, "
             "minima, RFF, hours or closures always remains relevant. (3) Taxiway / apron / stand / ramp NOTAMs and "
             "(4) lights that are not landing-minima equipment (runway status lights, guard lights, lead-on / off "
             "lights, windcone, apron / stand lights) are not relevant. ALS / HIRL / REIL / RCL / TDZL / markers / "
             "RVR (OM-A minima penalties) and PAPI / VASI remain relevant. Operator decision 2026-12-25: (5) "
             "helicopter (COPTER) procedures are not relevant; (6) departure procedures (SID, ODP, take-off "
             "minimums) are relevant only at the departure airport; (7) an FAA approach procedure NOTAM (IAP) is "
             "reviewed only when it concerns the approach the minima are built on (same runway and approach type) - "
             "for another approach it is information; (8) obstacle / crane NOTAMs are information unless they state "
             "a runway, declared distance, approach or procedure effect; (9) equipment that the OM-A landing-minima "
             "penalty table does not list (RLLS lead-in lights, inner marker) has no effect on the minima (Q58). "
             "NOTAMs that cannot be interpreted always remain for review (SYS-002).",
             Src.DISPATCHER, "NOTAM", source_document="Operator decisions (dispatcher, 2026-11-17 / 2026-12-25)",
             logic_ref="notam_analysis.operator_not_relevant",
             parameters={"fleet_fuel": "JET A-1", "other_fuel_tokens": ["100LL", "AVGAS", "MOGAS", "UL91", "91UL"],
                         "jet_fuel_tokens": ["JET A-1", "JET A1", "JETA1", "JET-A1", "JET A", "JET FUEL", "JET"],
                         "publication_contact_not_relevant": True, "taxiway_apron_not_relevant": True,
                         "non_minima_lights_not_relevant": True, "copter_procedures_not_relevant": True,
                         "departure_procedures_only_at_departure": True, "iap_only_approach_used": True,
                         "obstacles_info_unless_operational": True, "no_penalty_equipment_no_effect": True},
             verification_status=V.DRAFT, severity=Sev.ADVISORY),
        Rule("OPR-LGT-001", "Airport lighting assumed serviceable unless NOTAM",
             "Operator decision 2026-11-18: all airport / approach lights are taken as present and working unless a "
             "NOTAM reports an outage for a runway. When the approach light facility class of an approach is not "
             "entered, full facilities are assumed for the OM-A lowest non-precision minima (10.1.5.2.3). A NOTAM "
             "outage (ALS, HIRL, REIL) adds the OM-A penalty to that runway's non-precision approaches; "
             "the planning then uses another runway when the weather / wind allow and it is not closed. "
             "Operator decision 2026-11-21 (Q33): the same default applies to the VIS/RVR conversion (OM-A 10.1.5.2.8): "
             "lighting not entered -> 'HI approach + runway lighting' row, unless a NOTAM reports the approach or "
             "runway lights out for that runway, or the lighting class is entered on the chart.",
             Src.DISPATCHER, "Minima", source_document="Operator decisions (dispatcher, 2026-11-18 / 2026-11-21)",
             logic_ref="landing_minima.compute_landing_minima; minima.conversion_factor",
             parameters={"unknown_facility_class": "FULL", "unknown_conversion_class": "HI"},
             verification_status=V.DRAFT, severity=Sev.RESTRICTIVE),
        Rule("SYS-003", "Raw data retention",
             "Original METAR, TAF and NOTAM text and identifiers are retained with every assessment.",
             Src.SYSTEM, "General", source_document="Application safety principles",
             severity=Sev.INFO, verification_status=V.SYSTEM),

        # ------------------------------------------------------------- weather (DEMO)
        Rule("DEMO-WX-001", "Weather report freshness limits",
             "Maximum age of a METAR for use in an assessment, and how far ahead of the assessed period a "
             "METAR is considered representative. A TAF has no separate age limit: it is used within its own "
             "validity period (operator 2026-12-25: 'the TAF shows its validity in the TAF itself'). " + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="WeatherCheck",
             parameters={"metar_max_age_min": 90, "metar_applicable_within_min": 120},
             verification_status=V.DEMO, severity=Sev.RESTRICTIVE,
             required_information="Airline policy on maximum age of a METAR used for dispatch."),
        Rule("DEMO-WX-002", "Arrival weather assessment window",
             "Time window around the ETA in which forecast conditions are evaluated at the destination. "
             + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="time window",
             parameters={"before_eta_min": 60, "after_eta_min": 60},
             verification_status=V.DEMO,
             required_information="OM-A definition of the destination planning period (e.g. ETA +/- X)."),
        Rule("DEMO-WX-003", "Departure weather assessment window",
             "Time window around the ETD in which conditions are evaluated at the departure airport. "
             + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="time window",
             parameters={"before_etd_min": 0, "after_etd_min": 60},
             verification_status=V.DEMO,
             required_information="OM-A departure weather assessment requirements."),
        Rule("DEMO-WX-004", "Alternate weather assessment window",
             "Window for destination alternates. Phase 1 has no alternate ETA calculation, so the "
             "destination window is extended by a fixed amount. " + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="time window",
             parameters={"extra_after_destination_window_min": 60},
             verification_status=V.DEMO,
             required_information="OM-A alternate planning period definition and diversion time basis."),
        Rule("DEMO-WX-005", "Planning minima increments",
             "Increments added to the published approach minima for planning purposes, per airport role. "
             + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="WeatherCheck",
             parameters={
                 "DESTINATION": {"ceiling_add_ft": 0, "visibility_add_m": 0},
                 "DESTINATION ALTERNATE": {"ceiling_add_ft": 200, "visibility_add_m": 1000},
             },
             verification_status=V.DEMO,
             required_information="OM-A planning minima for destination and alternates, by approach type."),
        Rule("DEMO-WX-006", "Take-off minima",
             "Minimum visibility/RVR for take-off. " + DEMO_NOTE,
             Src.DISPATCHER, "Weather", logic_ref="WeatherCheck",
             parameters={"min_visibility_m": 400, "min_ceiling_ft": None},
             verification_status=V.DEMO,
             required_information="OM-A take-off minima (by runway lighting/approach aids) and "
                                  "take-off alternate requirement."),
        Rule("DEMO-WX-007", "Treatment of TEMPO / PROB deteriorations",
             "Policy applied when only temporary (TEMPO) or probable (PROB30/40) conditions fall below "
             "minima. Phase 1 policy: flag as CONDITIONAL for dispatcher review. The approved treatment "
             "must come from the OM-A.",
             Src.DISPATCHER, "Weather", logic_ref="WeatherCheck",
             parameters={"tempo_below_minima": "CONDITIONAL", "prob_below_minima": "CONDITIONAL"},
             verification_status=V.DEMO,
             required_information="OM-A rules for applying TEMPO, BECMG, PROB30/40 groups at destination "
                                  "and alternates."),
        Rule("DEMO-WX-008", "Significant weather flag",
             "Weather phenomena that are flagged for dispatcher review when reported/forecast in the window.",
             Src.DISPATCHER, "Weather", logic_ref="WeatherCheck",
             parameters={"codes": ["TS", "FZ", "GR", "GS", "SQ", "FC", "VA", "SS", "DS", "+SN", "+RA", "PL"]},
             verification_status=V.DEMO, severity=Sev.ADVISORY,
             required_information="Airline list of weather phenomena with operational restrictions."),

        # ------------------------------------------------------------- runway / wind / RFF (DEMO)
        Rule("DEMO-RWY-001", "Runway length/width vs aircraft type",
             "Runway LDA (arrival) / TORA (departure) and width must be at least the aircraft-type "
             "minimum held in the aircraft database. This is NOT a performance calculation. " + DEMO_NOTE,
             Src.AIRCRAFT, "Runway", logic_ref="RunwayCheck",
             verification_status=V.DEMO,
             required_information="Approved performance method / minimum runway requirements per type."),
        Rule("DEMO-WIND-001", "Crosswind and tailwind limits",
             "Wind components on each available runway must not exceed the aircraft-type limits in the "
             "aircraft database. Gusts are included. Runway-condition dependent limits not implemented. "
             + DEMO_NOTE,
             Src.AIRCRAFT, "Wind", logic_ref="WindCheck",
             parameters={"include_gusts": True},
             verification_status=V.DEMO,
             required_information="AFM/OM-B crosswind and tailwind limits by runway condition (RWYCC)."),
        Rule("DEMO-RFF-001", "Rescue & firefighting category",
             "Airport RFF category (including NOTAM reductions) compared with the aircraft-type required "
             "category. Outcome when below requirement is configurable per role. " + DEMO_NOTE,
             Src.AIRCRAFT, "RFF", logic_ref="RffCheck",
             parameters={"primary_below_required": "INVALID", "alternate_below_required": "CONDITIONAL"},
             verification_status=V.DEMO,
             required_information="OM-A RFF requirements for departure, destination, alternates and "
                                  "EDTO alternates, including any permitted remission."),
        Rule("DEMO-HRS-001", "Airport operating hours",
             "The planned period must fall within the airport operating hours from the airport database "
             "and must not be affected by an aerodrome-hours NOTAM.",
             Src.AIRPORT, "Availability", logic_ref="AvailabilityCheck",
             verification_status=V.DEMO,
             required_information="Verified airport operating hours source (AIP) and buffer policy."),

        # ------------------------------------------------------------- placeholders (OM-A required)
        Rule("PH-OMA-GEN-001", "OM-A requirements not yet implemented",
             "OM-A sections relevant to dispatch that are not yet implemented as rules: EDTO route "
             "geometry / ETP / CP and critical fuel computation (checked as dispatcher checklist only), "
             "en-route alternates / 60-minute rule, USA/Canada take-off minima tables, failed ground equipment "
             "effects, LVP / approach ban, conflict-zone procedures.",
             Src.OMA, "OM-A", logic_ref="check_oma", verification_status=V.PLACEHOLDER,
             severity=Sev.CRITICAL,
             required_information="Operator review of the implemented OM-A DRAFT rules; next OM-A "
                                  "sections to implement in priority order."),
        Rule("PH-OMA-ALT-001", "Alternate aerodrome requirements",
             "When a destination alternate is required, how many, and selection criteria.",
             Src.OMA, "Alternates", logic_ref="AlternateRequirementCheck",
             verification_status=V.PLACEHOLDER, severity=Sev.CRITICAL,
             required_information="OM-A alternate selection policy (destination, take-off, en-route, "
                                  "isolated aerodrome procedures)."),
        Rule("PH-OMA-CMD-001", "Commander experience restrictions",
             "Additional restrictions for commanders by experience category (e.g. higher minima, "
             "airport restrictions). Categories and restrictions must come from the OM-A.",
             Src.OMA, "Crew", logic_ref="CommanderCheck", verification_status=V.PLACEHOLDER,
             severity=Sev.CRITICAL,
             required_information="OM-A definition of commander experience categories and the "
                                  "associated operational restrictions; airport category list (A/B/C)."),
        Rule("PH-OMA-EDTO-001", "EDTO requirements",
             "EDTO diversion times, en-route alternate suitability, weather/facility requirements.",
             Src.OMA, "EDTO", logic_ref="EdtoCheck", verification_status=V.PLACEHOLDER,
             severity=Sev.CRITICAL,
             required_information="EDTO approval (max diversion time per type), OM-A EDTO chapter, EDTO "
                                  "alternate planning minima, critical fuel policy."),
        Rule("PH-REG-001", "Applicable regulatory framework",
             "Determination of the applicable regulatory requirements (operator AOC, State of the "
             "aerodrome, airspace). Must not be based on geography alone.",
             Src.REGULATORY, "Regulatory", logic_ref="RegulatoryCheck",
             verification_status=V.PLACEHOLDER, severity=Sev.CRITICAL,
             required_information="Required: the operator's AOC and State of the operator, foreign operator "
                                  "authorisations (FAA Part 129 OpSpecs, TCCA FOC, EASA TCO) and State-specific "
                                  "requirements to be applied."),
    ]
