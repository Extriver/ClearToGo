"""ClearToGo rules builder: turns an airline's OM-A into the ClearToGo OM-A rules file (operator 2026-12-11).

The dispatcher reads the airline's OM-A (shown next to the form) and types each value; nothing is read from the PDF
automatically and nothing leaves this computer. The template below says which rules ClearToGo's engine reads and the
shape of their values - it carries no airline's values and no text of any airline's manual. A project (one airline)
is saved in ``%USERPROFILE%\\ClearToGo-Setup-Builder\\projects``; it holds that airline's OM-A values: company
confidential, never on GitHub.

Export = the ClearToGo pack format (``cleartogo/oma-rules`` version 1, see ClearToGo ``rules/oma_pack.py``): plain
JSON, every rule DRAFT (the airline verifies each one in ClearToGo > Operational Rules)."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

PACK_FORMAT, PACK_VERSION = "cleartogo/oma-rules", 1
PROJECTS = Path.home() / "ClearToGo-Setup-Builder" / "projects"
# format names below date from the License Manager tab (moved out 2026-12-11): kept so older files still open

# ---------------------------------------------------------------- value template (shapes only, no values)
# Leaf: {"t": kind, ...}. kinds: int, float, bool, text, choice (with "choices"), texts (list of text),
# ints (fixed-length list of numbers with "labels"), rows (list of text rows with "cols").
# Containers: a dict of key -> spec. "{FAM}" = one entry per aircraft family of the airline, "{REG}" = one per
# registration of the rule's family, "{RWYCC}" = runway condition codes 6..0.


# a value ClearToGo records and shows but does not calculate with (complex-airline test 2026-12-11)
REF_ONLY = "For reference: ClearToGo records it but does not calculate with it."


def I(u: str = "", note: str = "") -> dict:  # noqa: E743 - short names keep the template readable
    return {"t": "int", "u": u, "note": note}


def F(u: str = "", note: str = "") -> dict:
    return {"t": "float", "u": u, "note": note}


def B(note: str = "") -> dict:
    return {"t": "bool", "note": note}


def T(note: str = "") -> dict:
    return {"t": "text", "note": note}


def C(*choices: str, note: str = "") -> dict:
    return {"t": "choice", "choices": list(choices), "note": note}


def TS(note: str = "", choices: Optional[list[str]] = None) -> dict:
    return {"t": "texts", "note": note, "choices": choices or []}


def NS(*labels: str, u: str = "") -> dict:
    return {"t": "ints", "labels": list(labels), "u": u}


TAF_POLICY = ("APPLICABLE", "MAY_DISREGARD", "MAY_DISREGARD_NOTE1", "NOT_APPLICABLE")
TAF_NOTE = ("APPLICABLE = the TEMPO conditions must be at or above the minima; MAY_DISREGARD = may be disregarded "
            "(shown as a condition to check); MAY_DISREGARD_NOTE1 = as before, with the table's note on persistent "
            "phenomena; NOT_APPLICABLE = need not be taken into account.")
ROLES = ["DESTINATION", "DESTINATION_ALTERNATE", "TAKEOFF_ALTERNATE", "ENROUTE_ALTERNATE", "EDTO_ALTERNATE"]
LIGHT = ("FULL", "INTERMEDIATE", "BASIC")


def _taf_row() -> dict:
    return {"tempo_transient": C(*TAF_POLICY, note="TEMPO with transient / showery weather"),
            "tempo_persistent": C(*TAF_POLICY, note="TEMPO with persistent weather (mist, fog, haze, rain...)"),
            "prob_tempo": C(*TAF_POLICY, note="PROB30/40 TEMPO"),
            "gusts": B("Gusts in TEMPO / PROB groups are taken into account")}


def _npa_class() -> dict:
    return {k: NS("MDH ft", "VIS m", "RVR m") for k in LIGHT}


def _cc(unit: str = "kt") -> dict:
    return {"{RWYCC}": I(unit, "empty = not permitted / not given")}


# Each rule: id, title, category, source (OM-A / DISPATCHER / AIRCRAFT), severity, where to look (search words), what
# to find (guide), value template. Titles and guides are ClearToGo's own wording.
TEMPLATE: list[dict] = [
    dict(id="OMA-2.3.3-01", title="Approved list of airplanes (registrations per aircraft family)", cat="Fleet",
         sev="INFO", doc="Operations Specifications", find=["list of airplanes", "registration", "operations specifications"],
         guide="Filled from step 2 (Fleet): the registrations of each family. Only enter the OM-A section and page.",
         auto="registrations", spec={"{FAM}": TS("registrations")}),
    dict(id="OMA-2.3.1-01", title="Operations Specifications - approvals per aircraft family", cat="Fleet",
         sev="CRITICAL", doc="Operations Specifications", find=["operations specifications", "low visibility", "EDTO", "ETOPS", "CAT II"],
         guide="From the Ops Specs (often a scanned page): per family, low-visibility approvals (CAT II / CAT IIIA RVR "
               "and DH), lowest take-off RVR, EDTO approval (registrations, threshold time, maximum diversion time) "
               "and the areas of operation.",
         spec={"{FAM}": {"lvo_approach": B("Low-visibility approaches (CAT II/III) approved"),
                         "cat2": {"rvr_m": I("m"), "dh_ft": I("ft")}, "cat3a": {"rvr_m": I("m"), "dh_ft": I("ft")},
                         "lvto_rvr_m": I("m", "lowest approved take-off RVR"),
                         "edto_registrations": TS("EDTO-approved registrations"),
                         "edto_threshold_min": I("min"), "edto_max_diversion_min": I("min"),
                         "areas": TS("areas of operation, e.g. EUR, NAT. " + REF_ONLY)}}),
    dict(id="OMA-2.3.7-01", title="Aerodrome authorisations and limitations", cat="Airports", sev="CRITICAL",
         find=["authorized airports", "authorised aerodromes", "aerodrome categor"],
         guide="How the per-type authorised airports lists may be used, and the airline's home country (used for "
               "provisions the OM-A gives only for the home country).",
         spec={"list_authorized_uses": TS("uses of an airport on a type list", ["DESTINATION", "ALTERNATE",
                                                                                 "REFUELING"]),
               "home_countries": TS("home country name and 2-letter code, e.g. FRANCE, FR")}),
    dict(id="OMA-10.1.4.2-01", title="Aircraft RFFS category", cat="RFF", sev="RESTRICTIVE",
         find=["RFFS", "rescue and fire", "fire fighting category"],
         guide="The aerodrome rescue and fire-fighting category required for each aircraft family.",
         spec={"{FAM}": I("category")}),
    dict(id="OMA-10.1.4.2.1-01", title="Minimum acceptable aerodrome RFFS category", cat="RFF", sev="CRITICAL",
         find=["RFFS", "below the required", "temporary downgrade"],
         guide="How many categories below the aircraft's category are accepted for departure/destination, for a "
               "temporary downgrade (and for how long), and for alternates; and the absolute minimum category.",
         spec={"dep_dest_categories_below": I("categories"), "temporary_downgrade_categories_below": I("categories"),
               "temporary_downgrade_max_hours": I("h"), "alternate_categories_below": I("categories"),
               "absolute_minimum_category": I("category")}),
    dict(id="OPR-RFF-001", title="RFF in Dispatch Flow - operator's minimum category per family (optional)",
         cat="RFF", sev="RESTRICTIVE", src="DISPATCHER", find=["RFFS"],
         guide="Optional airline decision, stricter than the OM-A: in Dispatch Flow an airport below this RFF "
               "category is NOT SUITABLE for that family. Leave empty for no extra check.",
         spec={"flow_red_below": {"{FAM}": I("category", "empty = no extra check")}}),
    dict(id="OMA-10.1.4.3-01", title="Aerodrome categorisation for flight crew competence", cat="Crew",
         sev="RESTRICTIVE", find=["category A", "category B", "category C aerodrome"],
         guide="Confirm the OM-A defines aerodrome categories A/B/C (entered per airport in ClearToGo). No values.",
         spec={}),
    dict(id="OMA-6.1.4-01", title="Definition of inexperienced captain", cat="Crew", sev="INFO",
         find=["inexperienced", "commander experience"],
         guide="Confirm the OM-A defines an inexperienced captain (the dispatcher chooses it per flight). No values.",
         spec={}),
    dict(id="OMA-10.1.5.2.10-01", title="Airport operating minima for inexperienced captains", cat="Crew",
         sev="CRITICAL", find=["inexperienced", "increased by"],
         guide="What is added to the minima for an inexperienced captain (height and visibility, with floors), at the "
               "destination and alternates, to which roles it applies first, the crosswind limit, and whether "
               "CAT II/III and VIS-to-RVR conversion are allowed.",
         spec={"dest_height_add_ft": I("ft"), "dest_height_floor_ft": I("ft"), "dest_vis_add_m": I("m"),
               "dest_vis_floor_m": I("m"), "alt_height_floor_ft": I("ft"), "alt_vis_floor_m": I("m"),
               "captain_first_roles": TS("roles where the captain's minima apply first", ROLES),
               "max_crosswind_kt": I("kt"), "cat23_allowed": B("CAT II/III allowed"),
               "vis_rvr_conversion_allowed": B("VIS to RVR conversion allowed")}),
    dict(id="OMA-10.1.5.2.1-01", title="Circling approach minima", cat="Weather", sev="RESTRICTIVE",
         find=["circling"],
         guide="The airline's circling policy: lowest MDH, the ceiling added, and the minimum visibility.",
         spec={"min_mdh_ft": I("ft"), "ceiling_add_ft": I("ft"), "visibility_m": I("m")}),
    dict(id="OMA-10.1.5.2.3-01", title="Non-precision landing minima - lowest values and equipment penalties",
         cat="Weather", sev="CRITICAL", find=["non-precision", "lowest MDH", "NDB"],
         guide="The lowest MDH per navaid, the minimum MDH / VIS / RVR per aircraft category and approach-light class "
               "(FULL, INTERMEDIATE, BASIC), NDB and LOC-with-FAF limits, and the penalties for inoperative "
               "equipment (metres added).",
         spec={"lowest_mdh_by_navaid": {k: I("ft") for k in ("LLZ", "VOR", "VOR/DME", "NDB")},
               "class_minima": {"C": _npa_class(), "D": _npa_class()},
               "ndb_min_vis_m": I("m"), "loc_faf_mm_min_vis_m": I("m"),
               "penalties": {"ALS": {k: I("m") for k in ("NDB", "LLZ", "VOR", "VOR/DME", "LDA")},
                             "HIRL_REIL": {k: I("m") for k in ("LLZ", "VOR", "VOR/DME", "LDA")}}}),
    dict(id="OMA-10.1.5.2.8-01", title="Visibility / RVR conversion", cat="Weather", sev="RESTRICTIVE",
         find=["conversion", "met visibility to RVR", "CMV"],
         guide="The factors for converting reported visibility to RVR by lighting (high-intensity, other, none) by "
               "day and night, and when conversion may not be used.",
         spec={"factors": {k: {"day": F(), "night": F()} for k in ("HI", "OTHER", "NONE")},
               "planning_period": C("day", "night", note="factor used for planning"),
               "not_for_categories": TS("approach types where conversion is not used", ["CAT II", "CAT III"]),
               "apply_to_forecast_visibility": B("Conversion applies to forecast visibility"),
               "unknown_lighting_class": C("HI", "OTHER", "NONE", note="class assumed when lighting is unknown")}),
    dict(id="OMA-10.1.5.4-01", title="Planning period at destination and alternates", cat="Weather",
         sev="CRITICAL", find=["estimated time of arrival", "one hour before", "planning minima"],
         guide="The period around the ETA the forecast must cover, at the destination and at alternates.",
         spec={"destination_before_min": I("min"), "destination_after_min": I("min"),
               "alternate_before_min": I("min"), "alternate_after_min": I("min")}),
    dict(id="OMA-10.1.5.4-02", title="Destination aerodrome planning minima", cat="Weather", sev="RESTRICTIVE",
         find=["planning minima", "destination aerodrome"],
         guide="Confirm the OM-A gives destination planning minima equal to the landing minima. No values.",
         spec={}),
    dict(id="OMA-10.1.5.4-03", title="Destination alternate planning minima", cat="Weather", sev="CRITICAL",
         find=["alternate", "planning minima", "type of approach"],
         guide="What is added to the non-precision minima for a destination alternate (ceiling and visibility).",
         spec={"npa_ceiling_add_ft": I("ft"), "npa_vis_add_m": I("m")}),
    dict(id="OMA-10.1.5.4-04", title="Alternate weather minima - USA provisions (if any)", cat="Weather",
         sev="RESTRICTIVE", find=["USA", "United States", "navigation facilit"],
         guide="Only if the OM-A has USA-only alternate minima: increments for one and two navigation facilities, "
               "and the CAT II / III alternate minima. Otherwise tick 'not in this OM-A'.",
         spec={"one_facility": {"ceiling_add_ft": I("ft"), "vis_add_m": I("m")},
               "two_facilities": {"ceiling_add_ft": I("ft"), "vis_add_m": I("m")},
               "cat2": {"ceiling_ft": I("ft"), "vis_m": I("m"), "rvr_m": I("m")},
               "cat3": {"ceiling_ft": I("ft"), "vis_m": I("m"), "rvr_m": I("m")}}),
    dict(id="OMA-10.1.5.4-05", title="Alternate weather minima - Canada provisions (if any)", cat="Weather",
         sev="RESTRICTIVE", find=["Canada", "Canadian"],
         guide="Only if the OM-A has Canada-only alternate minima: base and additions for two precision, one "
               "precision and non-precision-only aerodromes. Otherwise tick 'not in this OM-A'.",
         spec={k: {"base_ceiling_ft": I("ft"), "base_vis_m": I("m"), "add_ft": I("ft"), "add_m": I("m")}
               for k in ("two_precision", "one_precision", "npa_only")}),
    dict(id="OPR-USCAN-001", title="USA / Canada airports - airline's differences sheet (optional)",
         cat="Weather", sev="CRITICAL", src="DISPATCHER", find=["USA", "Canada", "differences"],
         guide="Optional airline decision: values used for EVERY airport in the USA or Canada instead of the OM-A "
               "values (approach category by Vref, take-off minimum, CAT I/II/III lowest values, CAT II/III "
               "crosswind, alternate increments, gusts, RFF reductions, inexperienced captain visibility). Leave a "
               "value empty to keep the OM-A calculation for it; leave the rule out if the airline has no such "
               "sheet.",
         spec={reg: {"cat_c_max_vref_kt": I("kt", "CAT C up to this Vref, CAT D above"),
                     "takeoff_min_rvr_ft": I("ft"),
                     "lvto_inexperienced_captain": B("false = no LVO take-off for an inexperienced captain"),
                     "cat1": {"vis_sm": F("SM"), "rvr_ft": I("ft")},
                     "cat2_rvr_ft": I("ft"), "cat3_rvr_ft": I("ft"),
                     "cat23_max_crosswind_kt": I("kt"),
                     "alternate": ({"two_navaids": {"add_ft": I("ft"), "add_sm": F("SM")},
                                    "one_navaid": {"add_ft": I("ft"), "add_sm": F("SM")},
                                    "cat3": {"add_ft": I("ft"), "add_sm": F("SM")},
                                    "cat2": {"add_ft": I("ft"), "add_sm": F("SM")}} if reg == "USA" else
                                   {k: {"add_ft": I("ft"), "add_sm": F("SM"), "min_ft": I("ft"), "min_sm": F("SM")}
                                    for k in ("two_precision", "one_precision", "npa_only")}),
                     "gusts_always": B("wind including gusts in every role"),
                     "rff_no_reductions": B("no RFFS category below the aircraft category"),
                     "inexperienced_vis": {"add_sm": F("SM"), "min_sm": F("SM"), "add_rvr_ft": I("ft"),
                                           "min_rvr_ft": I("ft")},
                     "notes": TS("reminders shown on these airports (information)")}
               for reg in ("USA", "CANADA")}),
    dict(id="OMA-10.1.5.4-06", title="Destination alternate requirement / dispatch without alternate",
         cat="Alternates", sev="CRITICAL", find=["without a destination alternate", "no alternate", "isolated"],
         guide="When a flight may be planned without a destination alternate: maximum flight time, ceiling and "
               "visibility conditions, the weather window, and extra fuel for an isolated destination.",
         spec={"max_flight_time_min": I("min"), "ceiling_above_lowest_minimum_ft": I("ft"),
               "ceiling_above_elevation_ft": I("ft"), "vis_min_m": I("m"), "vis_above_lowest_m": I("m"),
               "window_before_min": I("min"), "window_after_min": I("min"), "isolated_extra_fuel_h": F(
                   "h", REF_ONLY + " ClearToGo checks the isolated destination reserve of the Fuel sheet")}),
    dict(id="OMA-10.1.5.4.1-01", title="Dispatch to a destination considered as closed", cat="Alternates",
         sev="CRITICAL", find=["closed", "two destination alternates"],
         guide="How many destination alternates are required when the destination is below minima / closed.",
         spec={"alternates_required_when_closed": I("alternates")}),
    dict(id="OMA-10.1.5.1.1-01", title="Take-off alternate requirement", cat="Take-off", sev="CRITICAL",
         find=["take-off alternate", "one engine inoperative"],
         guide="Maximum distance of the take-off alternate (flight time with one engine inoperative) and the "
               "weather window around the expected arrival there.",
         spec={"max_oei_time_min": I("min"), "window_before_min": I("min"), "window_after_min": I("min")}),
    dict(id="OMA-10.1.5.1.3-01", title="Take-off minima", cat="Take-off", sev="RESTRICTIVE",
         find=["take-off minima", "low visibility take-off", "LVTO"],
         guide="The lowest take-off RVR, the RVR below which low-visibility procedures are required, and the minimum "
               "without a low-visibility take-off approval.",
         spec={"minimum_rvr_m": I("m"), "lvp_below_m": I("m"), "no_lvto_approval_minimum_m": I("m")}),
    dict(id="OMA-10.1.7-01", title="Aerodrome below minimum - planning definition", cat="Weather",
         sev="RESTRICTIVE", find=["below minima", "interpretation of meteorological"],
         guide="Confirm the OM-A defines when an aerodrome is below planning minima. No values.", spec={}),
    dict(id="OMA-10.1.7.4-01", title="Application of TAF and TREND to pre-flight planning", cat="Weather",
         sev="CRITICAL", find=["TEMPO", "PROB", "TREND", "application of TAF"],
         guide="The table of how TEMPO and PROB groups are applied at the destination, alternates and EDTO "
               "alternates, and which weather codes count as transient (e.g. SH, TS). " + TAF_NOTE,
         spec={"DESTINATION": _taf_row(), "ALTERNATE": _taf_row(), "EDTO_ALTERNATE": _taf_row(),
               "transient_codes": TS("weather codes treated as transient, e.g. SH, TS")}),
    dict(id="OMA-10.3.18.1.8-01", title="Wind policy", cat="Wind", sev="RESTRICTIVE", find=["wind", "maximum wind"],
         guide="The maximum wind speed (including gusts) for operations.", spec={"max_windspeed_kt": I("kt")}),
    dict(id="OMA-10.3.18.3.4.4-01", title="Maximum crosswind by runway condition (gust included)", cat="Wind",
         sev="CRITICAL", find=["crosswind", "runway condition", "RWYCC"],
         guide="Per family, the captain's maximum crosswind for take-off and landing for each runway condition code "
               "(6 to 0; leave empty where not permitted), and the runway size the table assumes. If the table has a "
               "first officer column, enter it under 'fo' (advice only: the F/O may not be pilot flying above it). "
               "Also any maximum crosswind for an inexperienced captain, and the gust value above which the F/O "
               "shall not be pilot flying (leave empty if the OM-A gives none).",
         spec={"{FAM}": {"takeoff": _cc(), "landing": _cc()}, "table_min_width_m": I(
             "m", REF_ONLY + " ClearToGo uses 'A runway is narrow below' / 'A runway is short below'"),
               "table_min_length_m": I("m", REF_ONLY),
               "fo": {"{FAM}": {"takeoff": _cc(), "landing": _cc()}},
               "inexperienced_captain_max_kt": I("kt", "empty = not given in this table"),
               "fo_pf_max_gust_kt": I("kt", "empty = not given in the OM-A"),
               "surface_conditions": {"t": "rows", "cols": [
                   "condition (SNOWTAM words, e.g. STANDING WATER)", "depth above mm", "depth up to mm",
                   "OAT above C", "OAT at or below C", "RWYCC"]}}),
    dict(id="OMA-10.3.18.3.4.4-02", title="Tailwind limitation", cat="Wind", sev="CRITICAL",
         find=["tailwind"],
         guide="The tailwind limit per family (empty if the OM-A refers to another manual), the reduction on short "
               "runways, and the CAT II/III wind limits (including a USA value if any).",
         spec={"{FAM}": I("kt", "empty = not given in the OM-A"), "short_runway_m": I("m"),
               "short_runway_reduction_kt": I("kt"), "cat23_max_tailwind_kt": I("kt"),
               "cat23_max_crosswind_kt": I("kt"), "cat23_max_crosswind_us_kt": I("kt")}),
    dict(id="OMA-10.3.18.3.4.5-01", title="Operation on short and narrow runways", cat="Wind", sev="RESTRICTIVE",
         find=["narrow runway", "runway width"],
         guide="When a runway counts as narrow, the minimum width, the crosswind limits for trained and untrained "
               "crews, and the minimum width per family.",
         spec={"narrow_below_m": I("m"), "narrow_min_m": I("m"), "trained_dry_kt": I("kt"),
               "trained_wet_kt": I("kt"), "untrained_kt": I("kt"), "min_width_m": {"{FAM}": I("m")}}),
    dict(id="FCOM-{FAM}-LIM-01", title="{FAM} airport operations and wind limitations (FCOM)", cat="Wind",
         sev="CRITICAL", src="AIRCRAFT", doc="FCOM {FAM}", find=["tailwind", "autoland", "demonstrated crosswind"],
         guide="From the aircraft's FCOM (limitations), per registration where they differ: MSN, take-off and "
               "landing tailwind limits, demonstrated crosswind, runway width, autoland wind limits, the engine "
               "take-off crosswind envelope (if any) and the 60-minute one-engine distance used for EDTO.",
         spec={"msn": {"{REG}": T()}, "takeoff_tailwind_kt": {"{REG}": I("kt")},
               "landing_tailwind_kt": {"{REG}": I("kt")}, "max_demonstrated_crosswind_kt": I("kt", REF_ONLY),
               "max_demonstrated_crosswind_landing_kt": I("kt", REF_ONLY),
               "nominal_width_m": I("m", REF_ONLY), "min_width_m": I("m", REF_ONLY + " ClearToGo uses the narrow-runway "
                                                                     "minimum width of the Wind sheet"),
               "autoland": {"headwind_kt": I("kt"), "tailwind_kt": I("kt"), "crosswind_kt": I("kt"),
                            "crosswind_auto_rollout_kt": {"{REG}": I("kt", "only where it differs")}},
               "takeoff_engine_envelope": {"crosswind_no_tailwind_kt": I("kt"),
                                           "crosswind_at_max_tailwind_kt": I("kt"), "max_tailwind_kt": I("kt")},
               "edto_distance_60_nm": I("NM")}),
    dict(id="OMA-10.5.1-01", title="EDTO applicability and adequate airport", cat="EDTO", sev="CRITICAL",
         find=["EDTO", "ETOPS", "adequate aerodrome", "threshold time"],
         guide="The EDTO threshold time and the minimum RFF category of an adequate EDTO airport.",
         spec={"threshold_min": I("min"), "adequate_min_rff": I("category")}),
    dict(id="OMA-10.5.1.7-01", title="EDTO en-route alternate: weather minima and period of validity", cat="EDTO",
         sev="CRITICAL", find=["EDTO", "en-route alternate", "planning minima"],
         guide="What is added to the minima of an EDTO alternate (precision; non-precision and circling), and the "
               "period of validity around the earliest / latest use.",
         spec={"precision": {"ceiling_add_ft": I("ft"), "vis_add_m": I("m")},
               "npa_circling": {"ceiling_add_ft": I("ft"), "vis_add_m": I("m")},
               "validity_before_min": I("min", REF_ONLY + " The dispatcher enters each EDTO alternate's weather period"),
               "validity_after_min": I("min", REF_ONLY + " The dispatcher enters each EDTO alternate's weather period")}),
    dict(id="OMA-10.5.1.7.5-01", title="EDTO dispatch fuel - critical fuel scenario", cat="EDTO",
         sev="RESTRICTIVE", find=["critical fuel", "icing"],
         guide="The critical fuel scenario: holding time and height, wind error and deterioration allowances, and "
               "the icing allowances per family.",
         spec={"holding_min": I("min"), "holding_ft": I("ft"), "wind_error_pct": I("%"),
               "deterioration_pct": I("%"), "icing_oei_pct": {"{FAM}": F("%")},
               "icing_two_eng_pct": {"{FAM}": F("%")}}),
    dict(id="OMA-10.5.2-01", title="EDTO policies - diversion speed, reference weight, distances", cat="EDTO",
         sev="RESTRICTIVE", find=["diversion speed", "maximum diversion distance", "reference weight"],
         guide="Per family: the one-engine diversion speed, the reference weight, and the maximum diversion distance "
               "for 120 and 180 minutes (empty where not given).",
         spec={"diversion_speed_kt": {"{FAM}": I("kt")}, "reference_weight_kg": {"{FAM}": I("kg")},
               "max_diversion_distance_nm": {"{FAM}": {"120": I("NM"), "180": I("NM")}}}),
    dict(id="OPR-EDTO180-001", title="EDTO 180 minutes per registration (airline statement, optional)",
         cat="EDTO", sev="CRITICAL", src="DISPATCHER", find=["180"],
         guide="Only if the airline holds a 180-minute EDTO approval not yet in the OM-A: the registrations, the "
               "maximum diversion time, and the 180-minute distance per family where the OM-A does not give it.",
         spec={"registrations": TS("registrations approved for 180 min"), "max_diversion_min": I("min"),
               "max_diversion_distance_nm": {"{FAM}": I("NM")}}),
    dict(id="OMA-10.1.8.2-01", title="Fuel policy - standard procedure", cat="Fuel", sev="CRITICAL",
         find=["contingency fuel", "final reserve"],
         guide="Contingency fuel (percentage and minimum holding time), final reserve, the holding time when no "
               "alternate is required, and additional fuel holding time.",
         spec={"contingency_pct": I("%"), "contingency_min_hold_min": I("min"), "final_reserve_hold_min": I("min"),
               "no_alternate_hold_min": I("min"), "additional_hold_min": I(
                   "min", REF_ONLY + " ClearToGo takes the additional fuel from the OFP")}),
    dict(id="OMA-10.1.8.2-02", title="Economical fuel tankering", cat="Fuel", sev="RESTRICTIVE",
         find=["tankering"],
         guide="Extra burn per hour, landing weight margin and minimum refuel per family, the destination "
               "temperatures below which tankering is not recommended / not permitted, the weather codes that count "
               "as visible moisture (warned at the destination) and the other tankering conditions to confirm.",
         spec={"burn_pct_per_hour": {"{FAM}": F("%")}, "landing_weight_margin_kg": {"{FAM}": I("kg")},
               "oat_not_recommended_c": I("°C"), "oat_not_permitted_c": I("°C"), "min_refuel_t": {"{FAM}": F("t")},
               "visible_moisture_codes": TS("weather codes warned as visible moisture, e.g. RA, SN, DZ, BR, FG"),
               "other_conditions": TS("other tankering conditions, shown as items to confirm")}),
    dict(id="OMA-10.1.8.3-01", title="Pre-determined point procedure and isolated destination", cat="Fuel",
         sev="CRITICAL", find=["isolated", "pre-determined point", "PDP"],
         guide="Reserve required for an isolated destination and the weather window there.",
         spec={"isolated_reserve_h": F("h"), "isolated_wx_before_min": I("min"), "isolated_wx_after_min": I("min")}),
    dict(id="OPR-APL-001", title="Authorised airports lists - corrections applied at import (optional)",
         cat="Airports", sev="ADVISORY", src="DISPATCHER", find=["authorized airports"],
         guide="Optional: rows of the airline's authorised-airports PDFs that are wrong in the source document, "
               "corrected when the list is imported in ClearToGo. One row per line.",
         spec={"corrections": {"{FAM}": {"t": "rows", "cols": ["source ICAO", "source IATA", "ICAO", "IATA",
                                                               "reason"]}},
               "remove_duplicates": {"{FAM}": TS("ICAO codes listed twice by mistake - the first row is kept")},
               "notes": {"{FAM}": {"t": "rows", "cols": ["ICAO", "note"]}},
               "no_iata": {"{FAM}": TS("ICAO codes of airports that have no IATA code")},
               "remove": {"{FAM}": TS("ICAO codes of rows to take off the list")}}),
]

# DEMO / placeholder rules of ClearToGo replaced by these rules (same as ClearToGo's own rules file)
SUPERSEDES = {
    "DEMO-RFF-001": ["OMA-10.1.4.2-01", "OMA-10.1.4.2.1-01"], "DEMO-WX-002": ["OMA-10.1.5.4-01"],
    "DEMO-WX-004": ["OMA-10.1.5.4-01"],
    "DEMO-WX-005": ["OMA-10.1.5.4-02", "OMA-10.1.5.4-03", "OMA-10.1.5.4-04", "OMA-10.1.5.4-05"],
    "DEMO-WX-006": ["OMA-10.1.5.1.3-01"], "DEMO-WX-003": ["OMA-10.1.5.1.3-01"], "DEMO-WX-001": ["OPR-WX-001"],
    "DEMO-WX-007": ["OMA-10.1.7.4-01"], "DEMO-WIND-001": ["OMA-10.3.18.3.4.4-01"],
    "PH-OMA-ALT-001": ["OMA-10.1.5.4-06", "OMA-10.1.5.4.1-01"],
    "PH-OMA-CMD-001": ["OMA-10.1.5.2.10-01", "OMA-10.1.4.3-01"],
    "PH-OMA-EDTO-001": ["OMA-2.3.1-01", "OMA-10.5.1-01", "OMA-10.5.1.7-01", "OMA-10.5.1.7.5-01", "OMA-10.5.2-01"],
}
# rules an airline may leave out of its file. Never an OM-A rule ClearToGo requires (airport_engine.
# REQUIRED_OMA_RULES): a missing one makes every result UNKNOWN - for those, tick 'not in this OM-A' instead.
OPTIONAL = {"OPR-RFF-001", "OPR-EDTO180-001", "OPR-APL-001", "OPR-USCAN-001"}
AC_FIELDS = ("code", "name", "engine_count", "approach_category", "min_runway_width_m", "min_runway_length_m")
RWYCC = ["6", "5", "4", "3", "2", "1", "0"]


# ---------------------------------------------------------------- project

def new_project(airline: str) -> dict:
    return {"format": "licmgr/ctg-rules-project", "version": 1, "airline": airline.strip(), "oma_pdf": "",
            "oma_title": "", "revision": "", "fleet": [], "rules": {}, "reminders": []}


def families(project: dict) -> list[str]:
    return [f["family"] for f in project.get("fleet", []) if f.get("family")]


def registrations(project: dict, family: Optional[str] = None) -> list[str]:
    out = []
    for f in project.get("fleet", []):
        if family is None or f.get("family") == family:
            out += [r for r in f.get("registrations", []) if r]
    return out


def rule_ids(project: dict) -> list[str]:
    """Every rule of the project, in template order (FCOM rules once per family)."""
    out = []
    for t in TEMPLATE:
        if "{FAM}" in t["id"]:
            out += [t["id"].replace("{FAM}", f) for f in families(project)]
        else:
            out.append(t["id"])
    return out


def template_for(rule_id: str) -> tuple[dict, Optional[str]]:
    """(template entry, family) of a rule ID."""
    for t in TEMPLATE:
        if "{FAM}" in t["id"]:
            m = re.fullmatch(re.escape(t["id"]).replace(re.escape("{FAM}"), "(.+)"), rule_id)
            if m:
                return t, m.group(1)
        elif t["id"] == rule_id:
            return t, None
    raise KeyError(rule_id)


def title_of(rule_id: str) -> str:
    t, fam = template_for(rule_id)
    return t["title"].replace("{FAM}", fam or "")


def is_leaf(spec: Any) -> bool:
    return isinstance(spec, dict) and "t" in spec


def expand(spec: Any, project: dict, family: Optional[str]) -> Any:
    """The template with {FAM} / {REG} / {RWYCC} replaced by the project's keys."""
    if is_leaf(spec):
        return spec
    out = {}
    for k, v in spec.items():
        if k == "{FAM}":
            for f in families(project):
                out[f] = expand(v, project, f)
        elif k == "{REG}":
            for r in registrations(project, family):
                out[r] = expand(v, project, family)
        elif k == "{RWYCC}":
            for c in RWYCC:
                out[c] = expand(v, project, family)
        else:
            out[k] = expand(v, project, family)
    return out


def leaves(spec: Any, path: tuple = ()) -> list[tuple[tuple, dict]]:
    if is_leaf(spec):
        return [(path, spec)]
    out = []
    for k, v in spec.items():
        out += leaves(v, path + (k,))
    return out


def get_path(tree: Any, path: tuple) -> Any:
    for k in path:
        if not isinstance(tree, dict) or k not in tree:
            return None
        tree = tree[k]
    return tree


def set_path(tree: dict, path: tuple, value: Any) -> None:
    for k in path[:-1]:
        tree = tree.setdefault(k, {})
    tree[path[-1]] = value


def entry(project: dict, rule_id: str) -> dict:
    return project["rules"].setdefault(rule_id, {"values": {}, "section": "", "page": "", "revision": "",
                                                  "note": "", "not_in_oma": False, "checked": False})


def is_empty(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def rule_status(project: dict, rule_id: str) -> str:
    """empty / partial / filled / checked (ticked by the dispatcher as checked against the OM-A)."""
    e = project["rules"].get(rule_id)
    if not e:
        return "empty"
    if e.get("checked"):
        return "checked"
    t, fam = template_for(rule_id)
    spec = expand(t["spec"], project, fam)
    vals = [get_path(e.get("values", {}), p) for p, _ in leaves(spec)]
    if e.get("not_in_oma") or (vals and all(not is_empty(v) for v in vals)):
        return "filled"
    return "partial" if any(not is_empty(v) for v in vals) or e.get("page") else "empty"


def problems(project: dict, rule_id: Optional[str] = None) -> list[str]:
    """What stops the export (empty = ready). A value left empty is allowed: ClearToGo treats it as missing
    (UNKNOWN). Not allowed: unchecked rules, a checked rule without OM-A page, wrong value kinds."""
    out = []
    if rule_id is None:
        if not project.get("airline", "").strip():
            out.append("Step 1: the airline name is missing.")
        if not families(project):
            out.append("Step 2: enter at least one aircraft family.")
        for f in project.get("fleet", []):
            if f.get("family") and not f.get("code"):
                out.append(f"Step 2: aircraft type code missing for family {f['family']}.")
            if f.get("family") and not f.get("registrations"):
                out.append(f"Step 2: no registrations for family {f['family']}.")
        if len(set(families(project))) != len(families(project)):
            out.append("Step 2: a family is listed twice.")
        out += reminder_problems(project)
    for rid in ([rule_id] if rule_id else rule_ids(project)):
        e = project["rules"].get(rid) or {}
        t, fam = template_for(rid)
        name = f"{rid} ({title_of(rid)})"
        if not e.get("checked") and rid not in OPTIONAL:
            out.append(f"{name}: not yet marked as checked against the OM-A.")
        if e.get("checked") and not e.get("not_in_oma") and not str(e.get("page", "")).strip() and t["spec"]:
            out.append(f"{name}: OM-A page missing.")
        for path, spec in leaves(expand(t["spec"], project, fam)):
            v = get_path(e.get("values", {}), path)
            if is_empty(v):
                continue
            bad = _kind_problem(v, spec)
            if bad:
                out.append(f"{name}: {' > '.join(path)} {bad}")
    return out


def _kind_problem(v: Any, spec: dict) -> str:
    k = spec["t"]
    if k == "int" and (isinstance(v, bool) or not isinstance(v, int)):
        return "must be a whole number"
    if k == "float" and (isinstance(v, bool) or not isinstance(v, (int, float))):
        return "must be a number"
    if k == "bool" and not isinstance(v, bool):
        return "must be yes or no"
    if k == "choice" and v not in spec["choices"]:
        return f"must be one of {', '.join(spec['choices'])}"
    if k == "texts" and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
        return "must be a list of text"
    if k == "ints" and not (isinstance(v, list) and len(v) == len(spec["labels"])
                            and all(isinstance(x, int) and not isinstance(x, bool) for x in v)):
        return f"must be {len(spec['labels'])} whole numbers ({', '.join(spec['labels'])})"
    if k == "rows" and not (isinstance(v, list) and all(isinstance(r, list) and len(r) == len(spec["cols"])
                                                        for r in v)):
        return f"each row must have {len(spec['cols'])} parts ({', '.join(spec['cols'])})"
    return ""


def parse_value(text: str, spec: dict) -> Any:
    """Typed text -> value (None when empty). Raises ValueError with a readable message."""
    s = (text or "").strip()
    if not s:
        return None
    k = spec["t"]
    if k == "int":
        if not re.fullmatch(r"-?\d+", s):
            raise ValueError(f"'{s}' is not a whole number")
        return int(s)
    if k == "float":
        try:
            return float(s.replace(",", "."))
        except ValueError:
            raise ValueError(f"'{s}' is not a number") from None
    if k == "texts":
        return [x.strip().upper() for x in re.split(r"[,;]", s) if x.strip()]
    if k == "ints":
        parts = [x for x in re.split(r"[\s,;/]+", s) if x]
        if len(parts) != len(spec["labels"]) or not all(re.fullmatch(r"-?\d+", x) for x in parts):
            raise ValueError(f"enter {len(spec['labels'])} whole numbers: {', '.join(spec['labels'])}")
        return [int(x) for x in parts]
    if k == "rows":
        rows = []
        for line in s.splitlines():
            if line.strip():
                parts = [x.strip() for x in line.split(";")]
                if len(parts) != len(spec["cols"]):
                    raise ValueError(f"each line needs {len(spec['cols'])} parts separated by ';': "
                                     f"{'; '.join(spec['cols'])}")
                rows.append(parts)
        return rows
    return s


def format_value(v: Any, spec: dict) -> str:
    if is_empty(v):
        return ""
    k = spec["t"]
    if k == "texts":
        return ", ".join(v)
    if k == "ints":
        return " / ".join(str(x) for x in v)
    if k == "rows":
        return "\n".join("; ".join(r) for r in v)
    if k == "float" and isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


# ---------------------------------------------------------------- save / load

def slug(airline: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", airline).strip("-").lower() or "airline"


def project_path(airline: str, folder: Optional[Path] = None) -> Path:
    return (folder or PROJECTS) / f"{slug(airline)}.json"


def save(project: dict, folder: Optional[Path] = None) -> Path:
    path = project_path(project["airline"], folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(project, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != "licmgr/ctg-rules-project":
        raise ValueError("This file is not a ClearToGo rules project.")
    return data


def list_projects(folder: Optional[Path] = None) -> list[tuple[str, Path]]:
    out = []
    for p in sorted((folder or PROJECTS).glob("*.json")):
        try:
            out.append((load(p)["airline"], p))
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            continue
    return out


# ---------------------------------------------------------------- ClearToGo rules file

def _clean(values: Any, spec: Any) -> Any:
    """Only the template's keys, with None for empty values (ClearToGo: missing -> UNKNOWN)."""
    if is_leaf(spec):
        if is_empty(values):
            return [] if spec["t"] in ("texts", "rows") else None
        return values
    out = {}
    for k, s in spec.items():
        v = values.get(k) if isinstance(values, dict) else None
        out[k] = _clean(v, s)
    return out


def export_pack(project: dict, now: Optional[datetime] = None) -> dict:
    """The ClearToGo OM-A rules file of the project. Call ``problems`` first."""
    now = now or datetime.now(timezone.utc)
    airline = project["airline"].strip()
    doc = project.get("oma_title", "").strip() or f"{airline} OM-A"
    rules = []
    for rid in rule_ids(project):
        t, fam = template_for(rid)
        e = project["rules"].get(rid) or {}
        if rid in OPTIONAL and not e.get("checked"):
            continue  # optional rule not used by this airline
        spec = expand(t["spec"], project, fam)
        params = _clean(e.get("values", {}), spec)
        if t.get("auto") == "registrations":
            params = {f: registrations(project, f) for f in families(project)}
        page = str(e.get("page", "")).strip()
        ref = (f"PDF p.{page}" if page[:1].isdigit() else f"Source: {page}") if page else ""
        notes = "; ".join(x for x in (ref, e.get("note", "").strip(),
                                      f"Entered with ClearToGo Setup Builder {now:%Y-%m-%d}") if x)
        src = t.get("src", "OM-A")
        rules.append({
            "rule_id": rid, "title": title_of(rid), "description": t["guide"].replace("{FAM}", fam or ""),
            "source_type": src, "category": t["cat"],
            "source_document": doc if src == "OM-A" else (f"{fam} FCOM" if src == "AIRCRAFT" else
                                                           f"{airline} operator decision"),
            "chapter": "", "section": str(e.get("section", "")).strip(),
            "revision": str(e.get("revision", "")).strip() or project.get("revision", "").strip(),
            "aircraft_types": [fam] if fam else ["ALL"], "jurisdictions": ["ALL"], "conditions": "",
            "logic_ref": "", "parameters": params, "severity": t["sev"], "effective_date": None,
            "verification_status": "DRAFT",
            "required_information": ("Not defined in this OM-A: the checks that use it are UNKNOWN."
                                     if e.get("not_in_oma") else ""),
            "is_active": True, "notes": notes})
    rules += reminder_rules(project, doc, project.get("revision", "").strip(),
                            f"Entered with ClearToGo Setup Builder {now:%Y-%m-%d}")
    aircraft = []
    for f in project.get("fleet", []):
        if not f.get("family"):
            continue
        aircraft.append({"code": f.get("code", "").strip().upper() or f["family"], "name": f.get("name", "").strip()
                         or f["family"], "engine_count": f.get("engine_count") or None,
                         "max_crosswind_kt": None, "max_tailwind_kt": None,
                         "min_runway_length_m": f.get("min_runway_length_m") or None,
                         "min_runway_width_m": f.get("min_runway_width_m") or None, "required_rff_category": None,
                         "data_source": f"OM-A: 2.3.1 fleet ({doc})", "approach_category":
                             (f.get("approach_category") or "").strip().upper(), "oma_family": f["family"]})
    revs = sorted({r["revision"] for r in rules if r["rule_id"].startswith("OMA-") and r["revision"]})
    return {"format": PACK_FORMAT, "format_version": PACK_VERSION,
            "exported_at": now.replace(tzinfo=None).isoformat(timespec="seconds"), "revision": "/".join(revs),
            "notice": f"{airline} OM-A content - company proprietary. Keep on the airline's computers only; "
                      "never publish.",
            "supersedes": deepcopy(SUPERSEDES), "rules": rules, "aircraft": aircraft}


def write_pack(project: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(export_pack(project), indent=1, ensure_ascii=False), encoding="utf-8")


def project_from_pack(data: dict, airline: str) -> dict:
    """A project filled from an existing ClearToGo rules file (e.g. to update it for a new OM-A revision). Titles
    and descriptions of the file are not kept: the export uses the template's own wording.
    A damaged or edited file raises ValueError (security test 2026-12-11: it raised AttributeError / TypeError,
    which the window did not report)."""
    try:
        return _project_from_pack(data, airline)
    except (AttributeError, TypeError, KeyError, IndexError, RecursionError) as exc:
        raise ValueError(f"This rules file is damaged or was edited by hand ({type(exc).__name__}: {exc}).") from None


def _project_from_pack(data: dict, airline: str) -> dict:
    if not isinstance(data, dict) or data.get("format") not in (PACK_FORMAT, "dispatch-assistant/oma-rules"):
        raise ValueError("This file is not a ClearToGo OM-A rules file.")
    p = new_project(airline)
    rules = {r.get("rule_id"): r for r in data.get("rules", []) if isinstance(r, dict)}
    fleet_regs = (rules.get("OMA-2.3.3-01") or {}).get("parameters") or {}
    for a in data.get("aircraft", []) or []:
        fam = a.get("oma_family") or a.get("code")
        p["fleet"].append({"family": fam, "code": a.get("code", ""), "name": a.get("name", ""),
                           "engine_count": a.get("engine_count"), "approach_category": a.get("approach_category", ""),
                           "min_runway_width_m": a.get("min_runway_width_m"),
                           "min_runway_length_m": a.get("min_runway_length_m"),
                           "registrations": list(fleet_regs.get(fam, []))})
    p["revision"] = str(data.get("revision") or "")
    for rid in sorted(k for k in rules if str(k).startswith(REMINDER_PREFIX)):
        r, prm = rules[rid], rules[rid].get("parameters") or {}
        page = re.search(r"PDF p\.?\s*(\d+)", r.get("notes", "") or "")
        p.setdefault("reminders", []).append({
            "text": prm.get("text") or r.get("description", ""),
            "ref": ", ".join(x for x in (r.get("section", ""), f"p.{page.group(1)}" if page else "") if x),
            **{k: list(prm.get(k) or []) for k in ("airports", "countries", "roles", "aircraft")},
            "edto_only": bool(prm.get("edto_only"))})
    for rid in rule_ids(p):
        r = rules.get(rid)
        if not r:
            continue
        t, fam = template_for(rid)
        page = (re.search(r"PDF p\.?\s*([\d\-–, ]+)", r.get("notes", "") or "")
                or re.search(r"Source: ([^;]+)", r.get("notes", "") or ""))
        e = entry(p, rid)
        pg = page.group(1).strip(" ,") if page else ""
        doc = (t.get("doc") or "").replace("{FAM}", fam or "")
        if pg[:1].isdigit() and doc.startswith("FCOM"):
            pg = f"{doc} p.{pg}"  # an FCOM rule's page is a page of the FCOM, not of the OM-A
        e.update(values=_clean(r.get("parameters") or {}, expand(t["spec"], p, fam)),
                 section=r.get("section", ""), revision=r.get("revision", ""),
                 page=pg, checked=False,
                 not_in_oma=bool(r.get("required_information", "").startswith("Not defined")))
    return p


def page_ref(text: str) -> tuple[str, Optional[int]]:
    """'12' -> ('OM-A', 12); 'FCOM XY10 p.40' -> ('FCOM XY10', 40); nothing usable -> ('OM-A', None)."""
    t = (text or "").strip()
    m = re.match(r"^(\d+)", t)
    if m:
        return "OM-A", int(m.group(1))
    m = re.match(r"^(.*?)\s+p\.?\s*(\d+)", t)
    return (m.group(1).strip(), int(m.group(2))) if m else ("OM-A", None)


def progress(project: dict) -> tuple[int, int]:
    ids = [r for r in rule_ids(project) if r not in OPTIONAL]
    return sum(1 for r in ids if rule_status(project, r) == "checked"), len(ids)


def today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- readable field names and where to look
# ClearToGo's own wording (no airline's text). Used by the rules tab and by the airline data sheet.

LABELS = {
    "120": "120 minutes", "180": "180 minutes", "ALS": "Approach lights out", "ALTERNATE": "Alternate",
    "BASIC": "Basic approach lights", "C": "Aircraft category C", "D": "Aircraft category D",
    "DESTINATION": "Destination", "EDTO_ALTERNATE": "EDTO en-route alternate", "FULL": "Full approach lights",
    "HI": "High-intensity lights", "HIRL_REIL": "Runway edge / end-identifier lights out", "INTERMEDIATE":
    "Intermediate approach lights", "LDA": "LDA", "LIGHTS": "Other lights out", "LLZ": "Localizer (LLZ)",
    "NDB": "NDB", "NONE": "No lights", "OM_MM": "Outer / middle marker out", "OTHER": "Other lights",
    "RVR_NA": "RVR not available", "VOR": "VOR", "VOR/DME": "VOR/DME",
    "absolute_minimum_category": "Absolute minimum RFF category", "add_ft": "Height added", "add_m":
    "Visibility added", "additional_hold_min": "Additional fuel - holding time", "adequate_min_rff":
    "Minimum RFF category of an adequate EDTO airport", "alt_height_floor_ft": "Alternates: lowest height",
    "alt_vis_floor_m": "Alternates: lowest visibility", "alternate_after_min": "Alternates: period after ETA",
    "alternate_before_min": "Alternates: period before ETA", "alternate_categories_below":
    "Alternates: categories below the aircraft's", "alternates_required_when_closed":
    "Destination alternates required", "apply_to_forecast_visibility": "Conversion applies to forecast visibility",
    "areas": "Areas of operation", "autoland": "Autoland", "base_ceiling_ft": "Base ceiling", "base_vis_m":
    "Base visibility", "burn_pct_per_hour": "Extra burn per hour carried", "captain_first_roles":
    "Roles where the captain's minima apply first", "cat2": "CAT II", "cat23_allowed": "CAT II / III allowed",
    "cat23_max_crosswind_kt": "CAT II / III maximum crosswind", "cat23_max_crosswind_us_kt":
    "CAT II / III maximum crosswind (USA)", "cat23_max_tailwind_kt": "CAT II / III maximum tailwind", "cat3": "CAT III",
    "cat3a": "CAT IIIA", "ceiling_above_elevation_ft": "Ceiling above aerodrome elevation",
    "ceiling_above_lowest_minimum_ft": "Ceiling above the lowest minimum", "ceiling_add_ft": "Ceiling added",
    "ceiling_ft": "Ceiling", "class_minima": "Minima by light class", "contingency_min_hold_min":
    "Contingency: minimum (holding time)", "contingency_pct": "Contingency fuel", "corrections": "Corrections", "remove_duplicates": "Duplicates to remove",
    "no_iata": "Airports with no IATA code", "remove": "Rows to remove",
    "crosswind_at_max_tailwind_kt": "Crosswind at maximum tailwind", "crosswind_auto_rollout_kt":
    "Crosswind with automatic roll-out", "crosswind_kt": "Crosswind", "crosswind_no_tailwind_kt":
    "Crosswind without tailwind", "day": "Day", "dep_dest_categories_below":
    "Departure / destination: categories below the aircraft's", "dest_height_add_ft": "Destination: height added",
    "dest_height_floor_ft": "Destination: lowest height", "dest_vis_add_m": "Destination: visibility added",
    "dest_vis_floor_m": "Destination: lowest visibility", "destination_after_min": "Destination: period after ETA",
    "destination_before_min": "Destination: period before ETA", "deterioration_pct": "Fuel deterioration allowance",
    "dh_ft": "Decision height", "dh_min_ft": "Lowest decision height", "diversion_speed_kt":
    "One-engine diversion speed", "edto_distance_60_nm": "60-minute one-engine distance", "edto_max_diversion_min":
    "EDTO maximum diversion time", "edto_registrations": "EDTO-approved registrations", "edto_threshold_min":
    "EDTO threshold time", "factors": "Conversion factors", "final_reserve_hold_min": "Final reserve (holding time)",
    "flow_red_below": "Not suitable below", "ft": "Height added", "gusts": "Gusts taken into account", "headwind_kt":
    "Headwind", "holding_ft": "Holding height", "holding_min": "Holding time", "home_countries": "Home country",
    "icing_oei_pct": "Icing allowance, one engine", "icing_two_eng_pct": "Icing allowance, two engines",
    "isolated_extra_fuel_h": "Isolated destination: extra fuel", "isolated_reserve_h": "Isolated destination reserve",
    "isolated_wx_after_min": "Isolated destination: weather period after", "isolated_wx_before_min":
    "Isolated destination: weather period before", "landing": "Landing", "landing_tailwind_kt": "Landing tailwind",
    "landing_weight_margin_kg": "Landing weight margin", "list_authorized_uses": "Uses of a listed airport",
    "loc_faf_mm_min_vis_m": "LOC with FAF: minimum visibility", "lowest_mdh_by_navaid": "Lowest MDH by navaid",
    "lvo_approach": "Low-visibility approaches approved", "lvp_below_m": "Low-visibility procedures below",
    "lvto_rvr_m": "Lowest approved take-off RVR", "m": "Visibility added", "max_crosswind_kt": "Maximum crosswind",
    "max_demonstrated_crosswind_kt": "Maximum demonstrated crosswind (take-off)",
    "max_demonstrated_crosswind_landing_kt": "Maximum demonstrated crosswind (landing)",
    "max_diversion_distance_nm": "Maximum diversion distance", "max_diversion_min": "Maximum diversion time",
    "max_flight_time_min": "Maximum flight time", "max_oei_time_min": "Maximum distance (one-engine flight time)",
    "max_tailwind_kt": "Maximum tailwind", "max_windspeed_kt": "Maximum wind speed (gusts included)", "min_mdh_ft":
    "Lowest MDH", "min_refuel_t": "Minimum refuel", "min_width_m": "Minimum runway width", "minimum_rvr_m":
    "Lowest take-off RVR", "msn": "MSN", "narrow_below_m": "A runway is narrow below", "narrow_min_m":
    "Narrowest runway allowed", "ndb_min_vis_m": "NDB: minimum visibility", "night": "Night",
    "no_alternate_hold_min": "No alternate required: holding time", "no_lvto_approval_minimum_m":
    "Minimum without low-visibility take-off approval", "nominal_width_m": "Nominal runway width",
    "not_for_categories": "Not used for", "note4_apply": "Increase per 50 ft of DH applied", "npa_ceiling_add_ft":
    "Non-precision: ceiling added", "npa_circling": "Non-precision and circling", "npa_only":
    "Non-precision approaches only", "npa_vis_add_m": "Non-precision: visibility added", "oat_not_permitted_c":
    "Not permitted below this destination OAT (ice accretion)", "oat_not_recommended_c":
    "Not recommended below this destination OAT (ice accretion)", "one_facility":
    "One navigation facility", "one_precision": "One precision approach", "penalties": "Inoperative equipment",
    "per_50ft": "Increase per 50 ft of DH", "planning_period": "Factor used for planning", "precision":
    "Precision approach", "prob_tempo": "PROB30/40 TEMPO", "reference_weight_kg": "Reference weight",
    "registrations": "Registrations", "rvr_m": "RVR", "short_runway_m": "A runway is short below",
    "short_runway_reduction_kt": "Tailwind reduction on a short runway", "table_categories":
    "Aircraft categories in the table", "table_min_length_m": "Runway length the table assumes",
    "table_min_width_m": "Runway width the table assumes", "tailwind_kt": "Tailwind", "takeoff": "Take-off",
    "takeoff_engine_envelope": "Engine take-off crosswind envelope", "takeoff_tailwind_kt": "Take-off tailwind",
    "tempo_persistent": "TEMPO, persistent weather", "tempo_transient": "TEMPO, transient / showery weather",
    "temporary_downgrade_categories_below": "Temporary downgrade: categories below",
    "temporary_downgrade_max_hours": "Temporary downgrade: maximum duration", "threshold_min": "EDTO threshold time",
    "trained_dry_kt": "Crosswind, trained crew, dry runway", "trained_wet_kt": "Crosswind, trained crew, wet runway",
    "transient_codes": "Weather codes treated as transient", "two_facilities": "Two navigation facilities",
    "two_precision": "Two precision approaches", "unknown_lighting_class": "Light class when unknown",
    "untrained_kt": "Crosswind, untrained crew", "up_to": "Penalties applied up to", "validity_after_min":
    "Period after latest use", "validity_before_min": "Period before earliest use", "vis_above_lowest_m":
    "Visibility above the lowest minimum", "vis_add_m": "Visibility added", "vis_m": "Visibility", "vis_min_m":
    "Minimum visibility", "vis_rvr_conversion_allowed": "Visibility-to-RVR conversion allowed", "visibility_m":
    "Minimum visibility", "wind_error_pct": "Wind error allowance", "window_after_min": "Weather period after",
    "window_before_min": "Weather period before",
}
for _c in RWYCC:
    LABELS.setdefault(_c, f"Runway condition code {_c}")

# Where the value usually is. EASA-format OM-As (AMC3 ORO.MLR.100) put operating procedures in chapter 8; other
# layouts differ - search the words of the rule. Ops Specs and FCOM are separate documents.
WHERE = {
    "OMA-2.3.3-01": "The Operations Specifications or the OM-A list of aircraft (often in chapter 2 'Operational "
                    "control and supervision' or an appendix).",
    "OMA-2.3.1-01": "The Operations Specifications (the authority's approval document, often scanned).",
    "OMA-2.3.7-01": "The OM-A part on aerodrome authorisation / adequacy of aerodromes (EASA layout: 8.1.2).",
    "OMA-10.1.4.2-01": "Aerodrome rescue and fire-fighting (RFFS) policy, near aerodrome adequacy (EASA: 8.1.2).",
    "OMA-10.1.4.2.1-01": "The RFFS policy table (category required / accepted downgrades).",
    "OPR-RFF-001": "Airline decision - not from the OM-A. Ask the airline.",
    "OPR-USCAN-001": "Airline document (e.g. a 'differences Europe - USA - Canada' sheet) - not from the OM-A. Ask "
                     "the airline.",
    "OMA-10.1.4.3-01": "Aerodrome categorisation for crew qualification (EASA: chapter 5 or 8.1.2).",
    "OMA-6.1.4-01": "Crew qualification / commander experience (EASA: chapter 5).",
    "OMA-10.1.5.2.10-01": "Aerodrome operating minima, increments for inexperienced commanders (EASA: 8.1.3).",
    "OMA-10.1.5.2.1-01": "Aerodrome operating minima - circling (EASA: 8.1.3).",
    "OMA-10.1.5.2.3-01": "Aerodrome operating minima - non-precision approaches and equipment tables (EASA: 8.1.3).",
    "OMA-10.1.5.2.8-01": "Conversion of reported meteorological visibility to RVR / CMV (EASA: 8.1.3).",
    "OMA-10.1.5.4-01": "Planning minima / period of validity around the ETA (EASA: 8.1.3 or 8.1.6).",
    "OMA-10.1.5.4-02": "Planning minima for the destination (EASA: 8.1.3).",
    "OMA-10.1.5.4-03": "Planning minima for a destination alternate - the table by type of approach (EASA: 8.1.3).",
    "OMA-10.1.5.4-04": "Alternate minima - any USA-only provisions (FAA-style rules). Often absent.",
    "OMA-10.1.5.4-05": "Alternate minima - any Canada-only provisions. Often absent.",
    "OMA-10.1.5.4-06": "Selection of alternates / planning without a destination alternate (EASA: 8.1.2, fuel 8.1.7).",
    "OMA-10.1.5.4.1-01": "Selection of alternates - destination below minima (EASA: 8.1.2).",
    "OMA-10.1.5.1.1-01": "Take-off alternate (EASA: 8.1.2).",
    "OMA-10.1.5.1.3-01": "Take-off minima (EASA: 8.1.3; low visibility in 8.4).",
    "OMA-10.1.7-01": "Interpretation of meteorological information (EASA: 8.1.6).",
    "OMA-10.1.7.4-01": "Interpretation of meteorological information - the TAF / TREND application table "
                       "(EASA: 8.1.6). Often printed as a picture.",
    "OMA-10.3.18.1.8-01": "Wind limitations / adverse weather (EASA: 8.3).",
    "OMA-10.3.18.3.4.4-01": "Crosswind limitations by runway condition (RWYCC table, EASA: 8.3). Often a picture.",
    "OMA-10.3.18.3.4.4-02": "Tailwind limitations (EASA: 8.3); if the OM-A refers to OM Part B, read it there.",
    "OMA-10.3.18.3.4.5-01": "Narrow runway operations (EASA: 8.3).",
    "FCOM-{FAM}-LIM-01": "The FCOM of the type, chapter 'Limitations' (wind, runway, autoland).",
    "OMA-10.5.1-01": "EDTO / ETOPS (EASA layout: 8.5).",
    "OMA-10.5.1.7-01": "EDTO en-route alternate planning minima and period of validity (EASA: 8.5).",
    "OMA-10.5.1.7.5-01": "EDTO critical fuel scenario (EASA: 8.5, fuel 8.1.7).",
    "OMA-10.5.2-01": "EDTO policies per type: diversion speed, reference weight, distances (EASA: 8.5).",
    "OPR-EDTO180-001": "Airline decision / new approval not yet in the OM-A. Ask the airline.",
    "OMA-10.1.8.2-01": "Fuel policy (EASA: 8.1.7).",
    "OMA-10.1.8.2-02": "Fuel policy - tankering (EASA: 8.1.7).",
    "OMA-10.1.8.3-01": "Fuel policy - isolated aerodrome / pre-determined point (EASA: 8.1.7).",
    "OPR-APL-001": "The airline's authorised-airports lists - only rows that are wrong in their own document.",
}


def label(key: str) -> str:
    return LABELS.get(key) or str(key).replace("_", " ").capitalize()


def field_label(path: tuple) -> str:
    return "  ›  ".join(label(k) for k in path)


def where(rule_id: str) -> str:
    t, _fam = template_for(rule_id)
    return WHERE.get(t["id"], "")


def kind_hint(spec: dict) -> str:
    """What may be typed, in words (form placeholders and the data sheet)."""
    k = spec["t"]
    if k == "int":
        return "whole number"
    if k == "float":
        return "number"
    if k == "bool":
        return "Yes / No"
    if k == "choice":
        return "one of: " + ", ".join(spec["choices"])
    if k == "texts":
        return "list, separated by commas" + (f" ({', '.join(spec['choices'])})" if spec.get("choices") else "")
    if k == "ints":
        return f"{len(spec['labels'])} whole numbers: " + " / ".join(spec["labels"])
    if k == "rows":
        return "one line each: " + "; ".join(spec["cols"])
    return "text"


# ---------------------------------------------------------------- example airline (shown while entering)

SETTINGS = "_settings.json"  # in the projects folder; not a project (list_projects skips it)


def settings(folder: Optional[Path] = None) -> dict:
    try:
        data = json.loads(((folder or PROJECTS) / SETTINGS).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict, folder: Optional[Path] = None) -> None:
    path = (folder or PROJECTS) / SETTINGS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def example_project(folder: Optional[Path] = None, exclude: str = "") -> Optional[dict]:
    """The project chosen as the worked example (its values are only shown on this computer - never exported)."""
    name = settings(folder).get("example", "")
    if not name or slug(name) == slug(exclude or "\0"):
        return None
    path = project_path(name, folder)
    try:
        return load(path) if path.exists() else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def example_for(example: dict, rule_id: str) -> Optional[dict]:
    """{section, page, revision, not_in_oma, lines: [(field, value)]} of the example's matching rule. FCOM rules
    match by template (the example's first family) when the family names differ."""
    t, fam = template_for(rule_id)
    rid = rule_id
    if fam is not None and rule_id not in example.get("rules", {}):
        fams = families(example)
        if not fams:
            return None
        rid = t["id"].replace("{FAM}", fams[0])
    e = example.get("rules", {}).get(rid)
    if not e:
        return None
    _t, efam = template_for(rid)
    spec = expand(t["spec"], example, efam)
    lines = []
    if t.get("auto") == "registrations":
        lines = [(f, ", ".join(registrations(example, f))) for f in families(example)]
    else:
        for path, leaf in leaves(spec):
            v = get_path(e.get("values", {}), path)
            if not is_empty(v):
                lines.append((field_label(path), format_value(v, leaf) + (f" {leaf.get('u')}" if leaf.get("u")
                                                                           and leaf["t"] in ("int", "float") else "")))
    return {"rule_id": rid, "section": e.get("section", ""), "page": str(e.get("page", "")),
            "revision": e.get("revision", "") or example.get("revision", ""),
            "not_in_oma": bool(e.get("not_in_oma")), "note": e.get("note", ""), "lines": lines}



# ---------------------------------------------------------------- delete / clean

def delete_project(airline: str, folder: Optional[Path] = None) -> Path:
    """Move the airline's project to ``deleted\\`` (not listed any more; the file can still be restored by hand).
    If it was the example airline, there is no example any more."""
    folder = folder or PROJECTS
    src = project_path(airline, folder)
    if not src.exists():
        raise FileNotFoundError(f"No project for {airline}.")
    dest = folder / "deleted" / f"{slug(airline)}-{datetime.now():%Y%m%d-%H%M%S}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.replace(dest)
    data = settings(folder)
    if slug(data.get("example", "") or "\0") == slug(airline):
        data["example"] = ""
        save_settings(data, folder)
    return dest


def clean_setup(project: dict) -> None:
    """Step 1 back to empty (the airline name stays)."""
    project.update(oma_pdf="", oma_title="", revision="", documents=[])


def clean_fleet(project: dict) -> None:
    project["fleet"] = []


def clean_reminders(project: dict) -> None:
    project["reminders"] = []


def clean_rule(project: dict, rule_id: str) -> None:
    project["rules"].pop(rule_id, None)


# ---------------------------------------------------------------- reminders (operator 2026-12-11)
# OM-A requirements ClearToGo cannot compute ('Airport XXXX: daylight operations only'): shown on every matching
# flight as an item the dispatcher must tick (ClearToGo engine/reminders.py). Rule IDs OMA-REM-001, -002 ...

REMINDER_PREFIX = "OMA-REM-"
ROLE_WORDS = {"DEPARTURE": "DEPARTURE", "DEP": "DEPARTURE", "DESTINATION": "DESTINATION", "DEST": "DESTINATION",
              "DESTINATION ALTERNATE": "DESTINATION_ALTERNATE", "ALTERNATE": "DESTINATION_ALTERNATE",
              "ALTN": "DESTINATION_ALTERNATE", "TAKE-OFF ALTERNATE": "TAKEOFF_ALTERNATE",
              "TAKEOFF ALTERNATE": "TAKEOFF_ALTERNATE", "T/O ALTN": "TAKEOFF_ALTERNATE",
              "EN-ROUTE ALTERNATE": "ENROUTE_ALTERNATE", "ENROUTE ALTERNATE": "ENROUTE_ALTERNATE",
              "EDTO ALTERNATE": "EDTO_ALTERNATE", "EDTO": "EDTO_ALTERNATE"}
ROLE_NAMES = {"DEPARTURE": "Departure", "DESTINATION": "Destination", "DESTINATION_ALTERNATE": "Destination alternate",
              "TAKEOFF_ALTERNATE": "Take-off alternate", "ENROUTE_ALTERNATE": "En-route alternate",
              "EDTO_ALTERNATE": "EDTO alternate"}
REMINDER_FIELDS = ("text", "ref", "airports", "countries", "roles", "aircraft", "edto_only")


def _words(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,;\n]", text or "") if x.strip()]


def parse_reminder(cells: dict) -> tuple[dict, list[str]]:
    """Typed cells (text, ref, airports, countries, roles, aircraft, edto_only) -> (reminder, problems)."""
    probs = []
    rem = {"text": " ".join(str(cells.get("text") or "").split()), "ref": str(cells.get("ref") or "").strip(),
           "airports": [x.upper() for x in _words(cells.get("airports", ""))],
           "countries": [x.upper() for x in _words(cells.get("countries", ""))],
           "aircraft": [x.upper() for x in _words(cells.get("aircraft", ""))], "roles": [],
           "edto_only": False}
    for w in _words(cells.get("roles", "")):
        key = ROLE_WORDS.get(w.upper().replace("_", " "))
        if key is None and w.upper() in ROLE_NAMES:
            key = w.upper()
        if key is None:
            probs.append(f"'{w}' is not an airport role ({', '.join(ROLE_NAMES.values())})")
        elif key not in rem["roles"]:
            rem["roles"].append(key)
    bad = [a for a in rem["airports"] if not re.fullmatch(r"[A-Z0-9]{4}", a)]
    if bad:
        probs.append(f"not a 4-letter ICAO code: {', '.join(bad)}")
    e = str(cells.get("edto_only") or "").strip().lower()
    if e in ("yes", "y", "true", "1", "x"):
        rem["edto_only"] = True
    elif e not in ("", "no", "n", "false", "0"):
        probs.append(f"'EDTO flights only' must be Yes or No, not '{cells.get('edto_only')}'")
    if not rem["text"] and any(rem[k] for k in ("airports", "countries", "roles", "aircraft")):
        probs.append("the requirement text is empty")
    return rem, probs


def reminder_cells(rem: dict) -> dict:
    """A reminder as typed text (for the form and the data sheet)."""
    return {"text": rem.get("text", ""), "ref": rem.get("ref", ""), "airports": ", ".join(rem.get("airports", [])),
            "countries": ", ".join(rem.get("countries", [])),
            "roles": ", ".join(ROLE_NAMES.get(r, r) for r in rem.get("roles", [])),
            "aircraft": ", ".join(rem.get("aircraft", [])), "edto_only": "Yes" if rem.get("edto_only") else ""}


def reminder_scope(rem: dict) -> str:
    """'Shown: destination alternate at LXXX, XY10 only' - in words, for the form."""
    parts = []
    if not (rem.get("airports") or rem.get("countries") or rem.get("roles")):
        parts.append("once per flight")
    else:
        where = (" / ".join(ROLE_NAMES.get(r, r).lower() for r in rem["roles"]) if rem.get("roles")
                 else "every airport of the flight")
        if rem.get("airports"):
            where += " at " + ", ".join(rem["airports"])
        if rem.get("countries"):
            where += " in " + ", ".join(rem["countries"])
        parts.append(where)
    if rem.get("aircraft"):
        parts.append(", ".join(rem["aircraft"]) + " only")
    if rem.get("edto_only"):
        parts.append("EDTO flights only")
    return "Shown: " + ", ".join(parts)


def reminder_problems(project: dict) -> list[str]:
    out = []
    fams = set(families(project))
    for i, rem in enumerate(project.get("reminders", []), start=1):
        _r, probs = parse_reminder(reminder_cells(rem))
        out += [f"Reminder {i}: {p}" for p in probs]
        if rem.get("text") and not rem.get("ref"):
            out.append(f"Reminder {i}: the OM-A section is missing.")
        unknown = [a for a in rem.get("aircraft", []) if fams and a not in fams]
        if unknown:
            out.append(f"Reminder {i}: aircraft type {', '.join(unknown)} is not in step 2.")
    return out


def reminder_rules(project: dict, doc: str, revision: str, stamp: str) -> list[dict]:
    rules = []
    for i, rem in enumerate((r for r in project.get("reminders", []) if r.get("text")), start=1):
        sec, page = rem.get("ref", ""), ""
        m = re.search(r"(?i)\b(?:p\.?|page)\s*(\d+)", sec)
        if m:
            page, sec = m.group(1), (sec[:m.start()] + sec[m.end():]).strip(" ,;-")
        rules.append({
            "rule_id": f"{REMINDER_PREFIX}{i:03d}", "title": rem["text"][:80], "description": rem["text"],
            "source_type": "OM-A", "category": "Reminder", "source_document": doc, "chapter": "", "section": sec,
            "revision": revision, "aircraft_types": rem.get("aircraft") or ["ALL"], "jurisdictions": ["ALL"],
            "conditions": reminder_scope(rem), "logic_ref": "engine/reminders.py",
            "parameters": {k: rem.get(k, [] if k != "edto_only" else False)
                           for k in ("text", "airports", "countries", "roles", "aircraft", "edto_only")},
            "severity": "RESTRICTIVE", "effective_date": None, "verification_status": "DRAFT",
            "required_information": "", "is_active": True,
            "notes": "; ".join(x for x in (f"PDF p.{page}" if page else "", stamp) if x)})
    return rules
