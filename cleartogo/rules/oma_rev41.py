"""ISRAIR OM-A rules - transcribed from OM-A Revision 41.

Source document : ISRAIR OM-A (GENERAL / BASIC), file OMA_REV41.pdf
Chapter 10 pages: Revision 41, 10-AUG-2026
Chapter 2 / 6  : Revision 40, 01-JUL-2026

Every rule is entered with verification status DRAFT: it has been transcribed
from the manual (tables checked against the rendered page images) but has NOT
yet been verified by the operator. Assessments using DRAFT rules remain
non-operational until the rules are reviewed and marked VERIFIED in the
Operational Rules page.

PDF page numbers ("p.") refer to the PDF page index; OM-A page numbers
("10-NN") refer to the manual's own page footer.
"""

from __future__ import annotations

from datetime import date

from ..core.enums import RuleSourceType as Src
from ..core.enums import Severity as Sev
from ..core.enums import VerificationStatus as V
from .rule import Rule

DOC = "ISRAIR OM-A"
CH10 = dict(source_document=DOC, revision="41", effective_date=date(2026, 8, 10))
CH2 = dict(source_document=DOC, revision="40", effective_date=date(2026, 7, 1))
CH6 = dict(source_document=DOC, revision="40", effective_date=date(2026, 7, 1))

# Rule IDs from the Phase 1 library that these OM-A rules replace.
SUPERSEDES = {
    "DEMO-RFF-001": ["OMA-10.1.4.2-01", "OMA-10.1.4.2.1-01"],
    "DEMO-WX-002": ["OMA-10.1.5.4-01"],
    "DEMO-WX-004": ["OMA-10.1.5.4-01"],
    "DEMO-WX-005": ["OMA-10.1.5.4-02", "OMA-10.1.5.4-03", "OMA-10.1.5.4-04", "OMA-10.1.5.4-05"],
    "DEMO-WX-006": ["OMA-10.1.5.1.3-01"],
    "DEMO-WX-003": ["OMA-10.1.5.1.3-01"],
    "DEMO-WX-001": ["OPR-WX-001"],
    "DEMO-WX-007": ["OMA-10.1.7.4-01"],
    "DEMO-WIND-001": ["OMA-10.3.18.3.4.4-01"],
    "PH-OMA-ALT-001": ["OMA-10.1.5.4-06", "OMA-10.1.5.4.1-01"],
    "PH-OMA-CMD-001": ["OMA-10.1.5.2.10-01", "OMA-10.1.4.3-01"],
    "PH-OMA-EDTO-001": ["OMA-2.3.1-01", "OMA-10.5.1-01", "OMA-10.5.1.7-01", "OMA-10.5.1.7.5-01", "OMA-10.5.2-01"],
}

EDTO_A320 = ["4X-ABI", "4X-ABS", "4X-ABT"]
EDTO_A330 = ["4X-BAK", "4X-BAL"]


def oma_rules() -> list[Rule]:
    return [
        # ------------------------------------------------------------------ fleet / RFFS
        Rule("OMA-2.3.3-01", "Approved list of airplanes",
             "ISRAIR is authorised to operate A-320-232 (4X-ABF, ABG, ABI, ABS, ABT, ABW, ABX, ABY; 180 seats) "
             "and A-330-243 (4X-BAK, BAL; 247 seats), international and domestic scheduled/non-scheduled.",
             Src.OMA, "Fleet", chapter="2.3 Operations Specifications", section="2.3.3", **CH2,
             aircraft_types=["A320", "A330"], logic_ref="Aircraft database",
             parameters={"A320": ["4X-ABF", "4X-ABG", "4X-ABI", "4X-ABS", "4X-ABT", "4X-ABW", "4X-ABX", "4X-ABY"],
                         "A330": ["4X-BAK", "4X-BAL"]},
             severity=Sev.INFO, verification_status=V.DRAFT, notes="PDF p.57 (OM-A 2-8)."),
        Rule("OMA-10.1.4.2-01", "Aircraft RFFS category",
             "Aerodrome RFFS category normally required: A320-200 = Category 6 (FAA Index B); "
             "A330-200 = Category 8 (FAA Index D).",
             Src.OMA, "RFF", chapter="10.1.4 Authorization of the Use of Aerodromes", section="10.1.4.2", **CH10,
             aircraft_types=["A320", "A330"], logic_ref="check_rff",
             parameters={"A320": 6, "A330": 8},
             verification_status=V.DRAFT, notes="PDF p.301 (OM-A 10-13)."),
        Rule("OMA-10.1.4.2.1-01", "Minimum acceptable aerodrome RFFS category",
             "Published RFFS category of each OFP airport should be equal to or better than the airplane RFFS "
             "category. Departure/destination: one category below may be accepted where provided [note 2: "
             "<700 movements of the highest category in the busiest 3 months], not lower than Cat 4. "
             "Departure/destination in case of temporary downgrade (up to 72 h) AND take-off alternate, "
             "destination alternate and en-route alternate: two categories below, not lower than Cat 4. "
             "Operations below the aircraft category: coordination with the airport operator and a risk "
             "assessment are required. Note 1: an aerodrome serving more than one purpose - highest "
             "required category applies.",
             Src.OMA, "RFF", chapter="10.1.4 Authorization of the Use of Aerodromes", section="10.1.4.2.1", **CH10,
             aircraft_types=["A320", "A330"], logic_ref="check_rff",
             parameters={"dep_dest_categories_below": 1, "temporary_downgrade_categories_below": 2,
                         "temporary_downgrade_max_hours": 72, "alternate_categories_below": 2,
                         "absolute_minimum_category": 4},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.302-303 (OM-A 10-14/15). Table row split across pages verified against page image."),

        # ------------------------------------------------------------------ aerodrome category / crew
        Rule("OMA-10.1.4.3-01", "Aerodrome categorisation for flight crew competence",
             "Category A: approved IAP, one runway without performance-limited procedure, circling minima "
             "<= 1000 ft AAL, night capability. Category B: commander briefed/self-briefed, certified on OFP. "
             "Category C: commander briefed and visited as observer and/or simulator instruction certified by "
             "the Chief Pilot. USA Special PIC airports: PIC qualification per 10.1.4.3 unless ceiling >= 1000 ft "
             "above lowest MEA/MOCA/IAF altitude and visibility >= 3 SM. Validity 12 calendar months.",
             Src.OMA, "Crew", chapter="10.1.4 Authorization of the Use of Aerodromes", section="10.1.4.3", **CH10,
             logic_ref="check_commander / check_oma",
             verification_status=V.DRAFT,
             required_information="Airport category (A/B/C) for each authorised airport and the USA Special "
                                  "PIC airport list (EFB library OM Part A - List of Approved Airports).",
             notes="PDF p.303-305 (OM-A 10-15..17)."),
        Rule("OMA-6.1.4-01", "Definition of inexperienced captain",
             "A captain is inexperienced until 100 hrs as captain following the final line qualification check on "
             "the type operated (may be reduced up to 50% per 6.1.4). Released by written letter.",
             Src.OMA, "Crew", chapter="6.1 Flight Crew Composition", section="6.1.4", **CH6,
             logic_ref="Flight input (commander category)", severity=Sev.INFO, verification_status=V.DRAFT,
             notes="PDF p.214-215 (OM-A 6-4/5)."),
        Rule("OMA-10.1.5.2.10-01", "Airport operating minima for inexperienced captains",
             "Destination: MDA or DA/H = higher of (minima + 100 ft) or 300 ft DH; visibility = higher of "
             "(minima + 750 m) or 1500 m. Alternate: planning minima but not less than 300 ft DH and 1500 m. "
             "No CAT II/III. Maximum crosswind 25 kt. Visibility/RVR conversion (10.1.5.2.8) not used.",
             Src.OMA, "Crew", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.2.10", **CH10,
             logic_ref="minima.select_minima / check_wind",
             parameters={"dest_height_add_ft": 100, "dest_height_floor_ft": 300, "dest_vis_add_m": 750,
                         "dest_vis_floor_m": 1500, "alt_height_floor_ft": 300, "alt_vis_floor_m": 1500,
                         "captain_first_roles": ["EDTO_ALTERNATE", "DESTINATION_ALTERNATE"],
                         "max_crosswind_kt": 25, "cat23_allowed": False, "vis_rvr_conversion_allowed": False},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.342 (OM-A 10-54). 'Visibility / RVR conversion shall not be used' -> requirements are "
                   "compared as visibility (no 10.1.5.2.8 credit). Operator procedure 2026-11-24 ('בדיקת מינימה "
                   "מצטברת', replaces Q43 of 2026-11-23): at destination alternates and EDTO alternates the captain's "
                   "minimum (OM-A: not less than 300 ft / 1500 m) is set FIRST and the alternate table / EDTO "
                   "increment is added to it (example 6: 300 / 1500 + 200 / 800 = 500 ft / 2300 m). Destination: "
                   "higher of +100 ft or 300 ft, higher of +750 m or 1500 m. Take-off alternate: floor."),
        Rule("OMA-10.1.5.2.3-01", "Non-precision landing minima - lowest values and equipment penalties",
             "Lowest MDH: LLZ only 250 ft, VOR 300 ft, VOR/DME 250 ft, NDB 300 ft (or OCH, whichever higher). "
             "Minimum values (MDH / visibility / TDZ RVR): Cat C basic 400 ft / 1600 m / 1600 m, intermediate 400 ft "
             "/ 1200 m / 1200 m, full 320 ft / 800 m / 800 m; Cat D basic and intermediate 400 ft / 1600 / 1600, full "
             "320 ft / 1600 / 1600. Facility classes: full ALS 720 m or more, intermediate 420-719 m, basic less "
             "than 420 m (HI/MI), nil. Note 1: NDB with ALS inoperative +400 m. Note 2: LOC/VOR/LDA with ALS "
             "inoperative +800 m. Note 3: LOC/VOR/LDA with HIRL or REIL inoperative +400 m. Note 4: NDB lowest "
             "visibility 1200 m. Note 5: LOC with FAF and MM lowest visibility 1200 m.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.2.3", **CH10,
             logic_ref="landing_minima._npa",
             parameters={"lowest_mdh_by_navaid": {"LLZ": 250, "VOR": 300, "VOR/DME": 250, "NDB": 300},
                         "class_minima": {"C": {"BASIC": [400, 1600, 1600], "INTERMEDIATE": [400, 1200, 1200],
                                                "FULL": [320, 800, 800]},
                                          "D": {"BASIC": [400, 1600, 1600], "INTERMEDIATE": [400, 1600, 1600],
                                                "FULL": [320, 1600, 1600]}},
                         "ndb_min_vis_m": 1200, "loc_faf_mm_min_vis_m": 1200,
                         "penalties": {"ALS": {"NDB": 400, "LLZ": 800, "VOR": 800, "VOR/DME": 800, "LDA": 800},
                                       "HIRL_REIL": {"LLZ": 400, "VOR": 400, "VOR/DME": 400, "LDA": 400}}},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.326-328 (OM-A 10-38..40), tables verified on page images 2026-11-16. Applied as 'higher of "
                   "published and OM-A' (operator decision). Unknown facility class -> Basic (conservative)."),
        Rule("OMA-10.1.5.4-01", "Planning period at destination and alternates",
             "Take-off must not be commenced unless at the ETA at destination, and at ETA +/- 1 hour at the "
             "alternate, forecast conditions are at or above the applicable minima. For dispatch, alternate ETA "
             "means from 1 hour before the earliest ETA to 1 hour after the latest ETA. Take-off alternate: "
             "1 hr before to 1 hr after ETA (10.1.5.1.1).",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.1.2 / 10.1.5.4",
             **CH10, logic_ref="windows.assessment_window",
             parameters={"destination_before_min": 0, "destination_after_min": 0,
                         "alternate_before_min": 60, "alternate_after_min": 60},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.314-315, 342 (OM-A 10-26/27, 10-54)."),
        Rule("OMA-10.1.7.4-01", "Application of TAF & TREND to pre-flight planning",
             "Initial part of the TAF applies until the first FM/BECMG. FM and BECMG deteriorations apply from "
             "the start of the change; BECMG improvements from the end. TEMPO / PROB30/40: transient (showery, "
             "short-lived) deteriorations - not applicable at destination and alternates (applicable at EDTO "
             "alternates); persistent deteriorations (haze/mist/fog/dust/continuous precipitation) - destination: "
             "may be disregarded subject to note 1, alternates: applicable; improvements must be disregarded at "
             "alternates. PROB + TEMPO: destination may be disregarded; alternates: deterioration may be "
             "disregarded. Gusts may be disregarded at destination; mean and gusts applicable at alternates. "
             "Remark 3: 'may be disregarded' requires dual approval of the shift operation manager and the PIC. "
             "Note 1: (a) 30 min additional fuel at 1500 ft standard conditions and (b) two separate runways, "
             "available by NOTAM, each with an operational precision approach at the filed alternate.",
             Src.OMA, "Weather", chapter="10.1.7 Interpretation of Meteorological Information", section="10.1.7.4",
             **CH10, logic_ref="check_weather / check_wind",
             parameters={
                 "DESTINATION": {"tempo_transient": "NOT_APPLICABLE", "tempo_persistent": "MAY_DISREGARD_NOTE1",
                                 "prob_tempo": "MAY_DISREGARD", "gusts": False},
                 "ALTERNATE": {"tempo_transient": "NOT_APPLICABLE", "tempo_persistent": "APPLICABLE",
                               "prob_tempo": "MAY_DISREGARD", "gusts": True},
                 "EDTO_ALTERNATE": {"tempo_transient": "APPLICABLE", "tempo_persistent": "APPLICABLE",
                                    "prob_tempo": "MAY_DISREGARD", "gusts": True},
                 "transient_codes": ["SH", "TS", "SQ", "FC", "GR", "GS"],
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.355-356 (OM-A 10-67/68). Table embedded as rotated image - read from rendered image. "
                   "The table has no row for the departure aerodrome; the app applies the ALTERNATE row there "
                   "(conservative) pending operator confirmation."),
        Rule("OMA-10.1.7-01", "Aerodrome below minimum - planning definition",
             "Aerodrome is below minimum if RVR or visibility is below the applicable minimum, or the steady "
             "crosswind component exceeds limits. USA and Canada: for destination and alternate airports ceiling "
             "must be above DH/MDH and gust must not exceed limits. Forecast VIS may be treated as RVR for "
             "planning. Latest report's runway-specific VIS/RVR controls for that runway.",
             Src.OMA, "Weather", chapter="10.1.7 Interpretation of Meteorological Information", section="10.1.7",
             **CH10, logic_ref="check_weather / check_wind", verification_status=V.DRAFT,
             notes="PDF p.351 (OM-A 10-63)."),

        # ------------------------------------------------------------------ minima
        Rule("OMA-10.1.5.2.1-01", "Circling approach minima (ISRAIR policy)",
             "Circling MDA = highest of published minima and 1000 ft AGL. Required conditions: ceiling = circling "
             "height + 500 ft; visibility 5000 m.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.2.1", **CH10,
             logic_ref="minima", parameters={"min_mdh_ft": 1000, "ceiling_add_ft": 500, "visibility_m": 5000},
             verification_status=V.DRAFT, notes="PDF p.323 (OM-A 10-35)."),
        Rule("OMA-10.1.5.4-02", "Destination aerodrome planning minima",
             "Destination minima per 10.1.5.2 (Jeppesen aerodrome operating minima). Non-precision or circling: "
             "ceiling at or above MDH (or circling minima). USA and Canada: ceiling at or above DH/MDH for "
             "precision and non-precision approaches.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4", **CH10,
             logic_ref="minima", verification_status=V.DRAFT, notes="PDF p.343 (OM-A 10-55)."),
        Rule("OMA-10.1.5.4-03", "Destination alternate planning minima (CAAI authorised table)",
             "CAT II & III -> CAT I RVR; CAT I -> non-precision RVR, ceiling at or above MDH; non-precision -> "
             "non-precision RVR plus 1000 m, ceiling at or above MDH plus 200 ft; circling -> circling. Only "
             "suitable runways. Procedures stating alternate minima not authorised shall not be used. CAT II/IIIA "
             "credit requires aircraft capability and crew qualification.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4", **CH10,
             logic_ref="minima",
             parameters={"npa_ceiling_add_ft": 200, "npa_vis_add_m": 1000},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.343 (OM-A 10-55)."),
        Rule("OMA-10.1.5.4-04", "Alternate weather minima - USA",
             "One operational navigational facility: add 400 ft to MDA/H or DA/H and 1 SM (1600 m) to visibility. "
             "Two facilities providing straight-in approaches to different suitable runways: add 200 ft to the "
             "higher DA/H and 1/2 SM (800 m) to the higher visibility (add to at least CAT I minima; one approach "
             "may be used if lower). One usable CAT II ILS: 300 ft / 3/4 SM (1200 m). One usable CAT III ILS: "
             "200 ft / 1/2 SM (800 m) or RVR 1800 ft (550 m). Overrides Jeppesen 'for filing as alternate' minima.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4 (USA ONLY)",
             **CH10, jurisdictions=["USA"], logic_ref="minima",
             parameters={"one_facility": {"ceiling_add_ft": 400, "vis_add_m": 1600},
                         "two_facilities": {"ceiling_add_ft": 200, "vis_add_m": 800},
                         "cat2": {"ceiling_ft": 300, "vis_m": 1200, "rvr_m": 1200},
                         "cat3": {"ceiling_ft": 200, "vis_m": 800, "rvr_m": 550}},
             verification_status=V.DRAFT,
             notes="PDF p.344-346 (OM-A 10-56..58), table verified on page image 2026-11-16. Visibility values "
                   "are VISIBILITY (no VIS/RVR conversion credit); CAT II/III: visibility, or RVR when reported. "
                   "CAT III corrected 2026-11-16 to 1/2 SM (800 m) or RVR 1800 ft (550 m)."),
        Rule("OMA-10.1.5.4-05", "Alternate weather minima - Canada",
             "Two or more usable precision approaches to separate suitable runways: 400-1 or 200-1/2 above lowest "
             "usable HAT and visibility, whichever is greater. One usable precision approach: 600-2 or 300-1 "
             "above, whichever greater. Non-precision only: 800-2 or 300-1 above lowest usable HAT/HAA, whichever "
             "greater. No IFR approach: not lower than 500 ft above a minimum IFR altitude permitting VFR approach.",
             Src.OMA, "Weather", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4 (Canada Only)",
             **CH10, jurisdictions=["CANADA"], logic_ref="minima",
             parameters={"two_precision": {"base_ceiling_ft": 400, "base_vis_m": 1609, "add_ft": 200, "add_m": 805},
                         "one_precision": {"base_ceiling_ft": 600, "base_vis_m": 3219, "add_ft": 300, "add_m": 1609},
                         "npa_only": {"base_ceiling_ft": 800, "base_vis_m": 3219, "add_ft": 300, "add_m": 1609}},
             verification_status=V.DRAFT,
             notes="PDF p.346 (OM-A 10-58), table verified on page image 2026-11-16. 1 SM = 1609 m (no metric value "
                   "in the OM-A). Ground visibility (no VIS/RVR conversion credit). Each approach evaluated with its "
                   "own HAT and visibility; the lowest usable one is used."),
        Rule("OMA-10.1.5.4-06", "Destination alternate requirement / dispatch without alternate",
             "At least one destination alternate forecast at or above alternate minima is required for each IFR "
             "flight unless (a) planned flight time does not exceed 6 hours AND two separate runways are available "
             "and usable at destination with at least one IAP, and for ETA -1h to +1h the ceiling is at least "
             "1500 ft above the lowest circling MDA (if circling required) or 1500 ft above the lowest published "
             "IAP minimum or 2000 ft above aerodrome elevation, whichever greater, and visibility at least 5 km or "
             "3 km more than the lowest applicable minimum, whichever greater; or (b) the destination is isolated "
             "and fuel for trip + 2 hours at normal cruise consumption is carried (IAR 522).",
             Src.OMA, "Alternates", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4", **CH10,
             logic_ref="flight_engine._check_alternates",
             parameters={"max_flight_time_min": 360, "ceiling_above_lowest_minimum_ft": 1500,
                         "ceiling_above_elevation_ft": 2000, "vis_min_m": 5000, "vis_above_lowest_m": 3000,
                         "window_before_min": 60, "window_after_min": 60, "isolated_extra_fuel_h": 2},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.315, 344 (OM-A 10-27, 10-56)."),
        Rule("OMA-10.1.5.4.1-01", "Dispatch to a destination considered as closed",
             "Destination is considered closed if forecasts indicate weather below planning minima at ETA, or no "
             "meteorological information is available. Strategy 1: dispatch to closed destination with two "
             "destination alternates, both at least AAM. Strategy 2: re-dispatch en-route. Any dispatch to a closed "
             "destination must be authorised by the OCC Duty Manager.",
             Src.OMA, "Alternates", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.4.1", **CH10,
             logic_ref="flight_engine._check_alternates", parameters={"alternates_required_when_closed": 2},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.347-348 (OM-A 10-59/60)."),

        # ------------------------------------------------------------------ take-off
        Rule("OMA-10.1.5.1.1-01", "Take-off alternate requirement",
             "For IFR flight initiation, weather at the departure aerodrome (TAF + trend) shall not be less than "
             "the applicable landing minima at that aerodrome (CAT II/IIIA credit included when OEI approach is "
             "authorised), unless a take-off alternate meeting alternate minima from 1 hr before to 1 hr after "
             "ETA is available within 1 hr flying time at single-engine cruise speed (twin-engine, still air). "
             "The take-off alternate must be specified in the OFP. A320/A330 are OEI CAT II/III certified, so "
             "OEI landing minima equal two-engine minima (10.1.5.3).",
             Src.OMA, "Take-off", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.1.1 / 10.1.5.3",
             **CH10, logic_ref="flight_engine._check_takeoff_alternate",
             parameters={"max_oei_time_min": 60, "window_before_min": 60, "window_after_min": 60},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.314, 342 (OM-A 10-26, 10-54)."),
        Rule("OMA-10.1.5.1.3-01", "Take-off minima",
             "RVR 400 m: runway edge lights + runway centreline lights + centreline marking (night: runway end "
             "identifier/stop lights ON). RVR 500 m: day - no facilities; night - edge lights + CL lights or RCLM. "
             "RVR 175/200 m require RVR readouts and Low Visibility Procedures (RVR < 400 m requires LVP in force). "
             "Values valid provided they do not contradict more conservative State minima. USA and Canada have "
             "separate tables (10.1.5.1.3).",
             Src.OMA, "Take-off", chapter="10.1.5 Aerodrome Operating Minima", section="10.1.5.1.3", **CH10,
             logic_ref="check_takeoff_minima",
             parameters={"minimum_rvr_m": 175, "lvp_below_m": 400, "no_lvto_approval_minimum_m": 400},
             verification_status=V.DRAFT,
             notes="PDF p.316-321 (OM-A 10-28..33). Operator 2026-11-16 (Q1/Q2): the only departure weather "
                   "limitation is take-off RVR 175 m (Ops Specs LVTO 175 m), assessed at ETD; no TAF-table "
                   "application and no departure time window. RVR < 400 m requires LVP in force (10.1.5.1.4). "
                   "A330: no LVTO approval in the Ops Specs -> 400 m."),

        # ------------------------------------------------------------------ wind
        Rule("OMA-10.3.18.3.4.4-01", "Maximum crosswind component by runway condition (gust included)",
             "Captain limits. A320 (T/O & LDG): RWYCC 6 dry 38 kt, 5 good 38, 4 good-medium 29, 3 medium 25, "
             "2 medium-poor 20, 1 poor 10, 0 not authorised. A330: take-off 32/32/27/20/20/10, landing "
             "45/45/27/20/20/10 kt (RWYCC 6..1). Table valid for runway width >= 45 m and length >= 2000 m "
             "(otherwise 10.3.18.3.4.5). Use the lowest RWYCC reported (remark 1). F/O column: A320 T/O & LDG "
             "25/20/10 kt (RWYCC 6/5/4), RWYCC 3 and below not authorised; A330 T/O and LDG 25/25/10 kt, RWYCC 3 "
             "and below not authorised. F/O during IOE: F/O limits (remark 3). Inexperienced captain: maximum "
             "crosswind 25 kt (remark 4). F/O shall not act as PF whenever windshear or a gust value greater than "
             "10 kt is expected (remark 6). Tailwind: aircraft limitation per OM Part B (remark 7).",
             Src.OMA, "Wind", chapter="10.3 Flight Procedures", section="10.3.18.3.4.4", **CH10,
             aircraft_types=["A320", "A330"], logic_ref="check_wind",
             parameters={
                 "A320": {"takeoff": {"6": 38, "5": 38, "4": 29, "3": 25, "2": 20, "1": 10, "0": None},
                          "landing": {"6": 38, "5": 38, "4": 29, "3": 25, "2": 20, "1": 10, "0": None}},
                 "A330": {"takeoff": {"6": 32, "5": 32, "4": 27, "3": 20, "2": 20, "1": 10, "0": None},
                          "landing": {"6": 45, "5": 45, "4": 27, "3": 20, "2": 20, "1": 10, "0": None}},
                 "table_min_width_m": 45, "table_min_length_m": 2000,
                 # F/O column (None = not authorised); advice only - the dispatch limit is the captain's
                 "fo": {"A320": {"takeoff": {"6": 25, "5": 20, "4": 10, "3": None, "2": None, "1": None, "0": None},
                                 "landing": {"6": 25, "5": 20, "4": 10, "3": None, "2": None, "1": None, "0": None}},
                        "A330": {"takeoff": {"6": 25, "5": 25, "4": 10, "3": None, "2": None, "1": None, "0": None},
                                 "landing": {"6": 25, "5": 25, "4": 10, "3": None, "2": None, "1": None, "0": None}}},
                 "inexperienced_captain_max_kt": 25,
                 "fo_pf_max_gust_kt": 10,
                 # 'Runway surface condition' column -> RWYCC (same in the A320 and A330 tables; RWYCC 0 rows from
                 # the A320 table, Q55). Columns: condition; depth above (mm); depth up to (mm); OAT above (C);
                 # OAT at or below (C); RWYCC. Empty = no condition. Used to cross-check SNOWTAMs (advice only).
                 "surface_conditions": [
                     ["DRY", "", "", "", "", "6"],
                     ["DAMP", "", "", "", "", "5"],
                     ["WET", "", "3", "", "", "5"],
                     ["SLUSH", "", "3", "", "", "5"],
                     ["DRY SNOW", "", "3", "", "", "5"],
                     ["WET SNOW", "", "3", "", "", "5"],
                     ["FROST", "", "", "", "", "5"],
                     ["COMPACTED SNOW", "", "", "", "-15", "4"],
                     ["DRY SNOW", "3", "100", "", "", "3"],
                     ["WET SNOW", "3", "30", "", "", "3"],
                     ["COMPACTED SNOW", "", "", "-15", "", "3"],
                     ["DRY SNOW ON TOP OF COMPACTED SNOW", "", "", "", "", "3"],
                     ["WET SNOW ON TOP OF COMPACTED SNOW", "", "", "", "", "3"],
                     ["SLIPPERY WET", "", "", "", "", "3"],
                     ["STANDING WATER", "3", "13", "", "", "2"],
                     ["SLUSH", "3", "13", "", "", "2"],
                     ["ICE", "", "", "", "", "1"],
                     ["WET ICE", "", "", "", "", "0"],
                     ["WATER ON TOP OF COMPACTED SNOW", "", "", "", "", "0"],
                     ["DRY SNOW ON TOP OF ICE", "", "", "", "", "0"],
                     ["WET SNOW ON TOP OF ICE", "", "", "", "", "0"],
                 ],
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.613-616 (OM-A 10-325..328). Tables are images - read from rendered pages (re-read "
                   "2026-12-22, F/O columns added). Remarks p.614 (A320) / p.615-616 (A330). The inexperienced "
                   "captain cap is the lower of remark 4 and OMA-10.1.5.2.10-01 max_crosswind_kt (both 25 kt). "
                   "Remark 6 'gust value greater than 10 knots': read conservatively as any forecast/reported gust "
                   "above 10 kt (Q55, confirmed 2026-12-22). The A330 table has no RWYCC 0 row: not authorised, as for the A320 (Q55, operator 2026-12-22). Tailwind: see OMA-10.3.18.3.4.4-02."),

        Rule("OMA-10.3.18.3.4.4-02", "Tailwind limitation",
             "Take-off and landing tailwind is according to the aircraft limitation (OM-A refers to OM Part B, "
             "which the operator does not hold - BASE VALUE TO BE ENTERED with its source). OM-A provisions: "
             "runways shorter than 2000 m - subtract 5 kt from the tailwind limitation (10.3.18.3.4.5); CAT II/III "
             "approaches - maximum tailwind 10 kt and crosswind 20 kt (15 kt US operations) (10.1.5.2.6/7).",
             Src.OMA, "Wind", chapter="10.3 Flight Procedures", section="10.3.18.3.4.4 / 10.3.18.3.4.5 / 10.1.5.2.6",
             **CH10, aircraft_types=["A320", "A330"], logic_ref="check_wind / minima",
             parameters={"A320": None, "A330": None, "short_runway_m": 2000, "short_runway_reduction_kt": 5,
                         "cat23_max_tailwind_kt": 10, "cat23_max_crosswind_kt": 20, "cat23_max_crosswind_us_kt": 15},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             required_information="Provided by rules FCOM-A320-LIM-01 and FCOM-A330-LIM-01 (FCOM, per "
                                  "registration).",
             notes="PDF p.614, 616 (remark: refer to OM Part B), p.617, p.337, p.340."),
        Rule("FCOM-A320-LIM-01", "A320 airport operations and wind limitations (FCOM)",
             "Aircraft limitations from the ISR A320 FCOM (operator fleet, 09 JUN 26), LIM-AG-OPS 'Airport "
             "operations and wind limitations', per MSN. Maximum tailwind for take-off: 15 kt (MSN 02934-07110), "
             "10 kt (MSN 02587-02728). Maximum tailwind for landing: 10 kt (MSN 02587-02728, 04354-04413, 07110), "
             "15 kt (MSN 02934-03010, 06200; FLAPS FULL recommended above 10 kt). Maximum demonstrated crosswind 38 kt "
             "gust included (not an AFM limitation). Runway width nominal 45 m, minimum 30 m. Autoland / CAT II-III "
             "(LIM-AFS-20): headwind 30 kt, tailwind 10 kt, crosswind 20 kt (MSN 07110: 15 kt with automatic "
             "rollout). Registration-MSN cross reference from the FCOM Aircraft Allocation Table.",
             Src.AIRCRAFT, "Wind", source_document="Airbus A318/A319/A320/A321 FCOM - ISR fleet",
             chapter="LIM-AG-OPS / LIM-AFS-20", section="Airport operations and wind limitations",
             revision="09 JUN 26", effective_date=date(2026, 6, 9), aircraft_types=["A320"],
             logic_ref="check_wind", parameters={
                 "msn": {"4X-ABW": "02587", "4X-ABS": "02728", "4X-ABX": "02934", "4X-ABY": "03010",
                         "4X-ABF": "04354", "4X-ABG": "04413", "4X-ABT": "06200", "4X-ABI": "07110"},
                 "takeoff_tailwind_kt": {"4X-ABW": 10, "4X-ABS": 10, "4X-ABX": 15, "4X-ABY": 15, "4X-ABF": 15,
                                         "4X-ABG": 15, "4X-ABT": 15, "4X-ABI": 15},
                 "landing_tailwind_kt": {"4X-ABW": 10, "4X-ABS": 10, "4X-ABX": 15, "4X-ABY": 15, "4X-ABF": 10,
                                         "4X-ABG": 10, "4X-ABT": 15, "4X-ABI": 10},
                 "max_demonstrated_crosswind_kt": 38, "nominal_width_m": 45, "min_width_m": 30,
                 "autoland": {"headwind_kt": 30, "tailwind_kt": 10, "crosswind_kt": 20,
                              "crosswind_auto_rollout_kt": {"4X-ABI": 15}},
                 # PRO-SPO-40-60 maximum diversion distance, ISA, no wind, MCT/320 kt, 70 000 kg (OM-A reference
                 # weight): 60 min = 423 NM (MSN 07110) / 421 NM (MSN 02587-06200) -> 421 (smaller) used
                 "edto_distance_60_nm": 421,
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="FCOM A320 - 09JUN2026.pdf: PDF p.27 (PLP-AAT aircraft allocation table, 03 DEC 25), "
                   "p.4288-4289 (LIM-AG-OPS P 2/4-3/4), p.4317 (LIM-AFS-20 P 3/8), p.4241-4242 (PRO-SPO-40-60 "
                   "maximum diversion distance - 60 min radius for the EDTO map). Unknown registration -> most "
                   "restrictive fleet value (10 kt) applied."),
        Rule("FCOM-A330-LIM-01", "A330 airport operations and wind limitations (FCOM)",
             "Aircraft limitations from the ISR A330 FCOM (19 AUG 26). LIM-AG-OPS: maximum tailwind for take-off "
             "10 kt; maximum tailwind for landing 10 kt; maximum demonstrated crosswind for landing 45 kt gust "
             "included (not an AFM limitation); nominal runway width 45 m. LIM-ENG 'Crosswind operation on ground' "
             "(AFM engine limitation): take-off crosswind envelope, gust included - 32 kt with no tailwind, reducing "
             "linearly to 21 kt at 10 kt tailwind. LIM-AFS-20 CAT II/III / GLS CAT I: headwind 35 kt, tailwind "
             "10 kt, crosswind 20 kt. Applies to 4X-BAK (MSN 1095) and 4X-BAL (MSN 1100).",
             Src.AIRCRAFT, "Wind", source_document="Airbus A330 FCOM - ISR fleet",
             chapter="LIM-AG-OPS / LIM-ENG / LIM-AFS-20", section="Airport operations and wind limitations",
             revision="19 AUG 26", effective_date=date(2026, 8, 19), aircraft_types=["A330"],
             logic_ref="check_wind", parameters={
                 "msn": {"4X-BAK": "1095", "4X-BAL": "1100"},
                 "takeoff_tailwind_kt": {"4X-BAK": 10, "4X-BAL": 10},
                 "landing_tailwind_kt": {"4X-BAK": 10, "4X-BAL": 10},
                 "max_demonstrated_crosswind_landing_kt": 45, "nominal_width_m": 45,
                 "takeoff_engine_envelope": {"crosswind_no_tailwind_kt": 32, "crosswind_at_max_tailwind_kt": 21,
                                             "max_tailwind_kt": 10},
                 "autoland": {"headwind_kt": 35, "tailwind_kt": 10, "crosswind_kt": 20},
                 # PRO-SPO-40A maximum diversion distance, ISA, no wind, MCT/310 kt: 60 min = 421 NM (210 t) /
                 # 419 NM (220 t); OM-A reference weight 217 t -> 419 (conservative) used
                 "edto_distance_60_nm": 419,
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="A330 FCOM - 19AUG2026.pdf: PDF p.25 (PLP-AAT allocation table, 26 MAY 26), p.3474 (LIM-AG-OPS "
                   "P 2/4), p.3531 (LIM-ENG P 3/4, envelope is an image - read from the rendered page: corner points "
                   "32 kt at 0 tailwind and 21 kt at 10 kt tailwind), p.3500 (LIM-AFS-20 P 2/4), p.3425-3426 "
                   "(PRO-SPO-40A maximum diversion distance - 60 min radius for the EDTO map)."),
        Rule("OMA-10.3.18.3.4.5-01", "Operation on short and narrow runways",
             "Narrow runway: narrower than 45 m but not less than 30 m. Crosswind limit 25 kt dry / 20 kt wet for "
             "captains who underwent Narrow Runway Simulator Training, otherwise 15 kt. Minimum runway width for the "
             "A330 is 45 m. Short runway: shorter than 2000 m (tailwind limit - 5 kt). CM1 is PF on short/narrow "
             "runways.",
             Src.OMA, "Wind", chapter="10.3 Flight Procedures", section="10.3.18.3.4.5", **CH10,
             aircraft_types=["A320", "A330"], logic_ref="check_wind",
             parameters={"narrow_below_m": 45, "narrow_min_m": 30, "trained_dry_kt": 25, "trained_wet_kt": 20,
                         "untrained_kt": 15, "min_width_m": {"A330": 45}},
             verification_status=V.DRAFT, notes="PDF p.617 (OM-A 10-329)."),
        Rule("OMA-10.3.18.1.8-01", "Wind policy",
             "For crosswind and tailwind limitations both the steady and gust components are considered; for "
             "headwind the gust may be disregarded. VRB / light and variable wind is considered tailwind. Maximum "
             "windspeed for company operation 65 kt including gusts.",
             Src.OMA, "Wind", chapter="10.3 Flight Procedures", section="10.3.18.1.8", **CH10,
             logic_ref="check_wind", parameters={"max_windspeed_kt": 65},
             verification_status=V.DRAFT, notes="PDF p.559 (OM-A 10-271)."),

        # ------------------------------------------------------------------ operations specifications
        Rule("OMA-2.3.1-01", "Operations Specifications - approvals per aircraft",
             "CAAI Operations Specifications: A320-232 - LVO approach CAT IIIA RVR 200 m DH 50 ft, CAT II RVR 300 m "
             "DH 100 ft (auto-land required for CAT II RVR below 350 m), LVTO RVR 175 m; EDTO approved only for "
             "4X-ABI, 4X-ABS, 4X-ABT (threshold 60 min, maximum diversion 120 min); area EUR, MID/ASIA, AFI. "
             "A330-243 (4X-BAK, 4X-BAL) - NO low-visibility approach/landing or take-off approval; EDTO threshold "
             "60 min, maximum diversion 120 min; area EUR, AFI, MID/ASIA, NAM, NAT. All: circle-to-land authorised "
             "to 1000 ft ceiling / 5000 m visibility.",
             Src.OMA, "Fleet", chapter="2.3 Operations Specifications", section="2.3.1", **CH2,
             aircraft_types=["A320", "A330"], logic_ref="minima / flight_engine._check_edto",
             parameters={
                 "A320": {"lvo_approach": True, "cat2": {"rvr_m": 300, "dh_ft": 100},
                          "cat3a": {"rvr_m": 200, "dh_ft": 50}, "lvto_rvr_m": 175,
                          "edto_registrations": EDTO_A320, "edto_threshold_min": 60, "edto_max_diversion_min": 120,
                          "areas": ["EUR", "MID/ASIA", "AFI"]},
                 "A330": {"lvo_approach": False, "lvto_rvr_m": None,
                          "edto_registrations": EDTO_A330, "edto_threshold_min": 60, "edto_max_diversion_min": 120,
                          "areas": ["EUR", "AFI", "MID/ASIA", "NAM", "NAT"]},
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.53-55 (OM-A 2-4..2-6). Ops Specs pages are scanned images - read from rendered pages. "
                   "A320 OpSpec dated 26/01/2025; A330 OpSpec dated 04.08.2026."),

        # ------------------------------------------------------------------ EDTO (10.5)
        Rule("OMA-10.5.1-01", "EDTO applicability and adequate airport",
             "EDTO applies to flights over a route containing a point further than 60 min (ISA, still air, approved "
             "OEI cruise speed) from an EDTO en-route alternate. Requires an EDTO-certificated aircraft and operator "
             "approval. Adequate airport: available; overflight/landing authorisation; at least one compatible "
             "navaid for an authorised instrument approach; performance at expected landing weight; ATC, MET, AIS, "
             "lighting; RFFS category 4 or above for A320 and A330.",
             Src.OMA, "EDTO", chapter="10.5 EDTO", section="10.5.1 / 10.5.1.4.3", **CH10,
             logic_ref="flight_engine._check_edto / EDTO alternate checks",
             parameters={"threshold_min": 60, "adequate_min_rff": 4},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.699, 703 (OM-A 10-411, 10-415)."),
        Rule("OMA-10.1.5.2.8-01", "Visibility / RVR conversion",
             "Reported meteorological visibility may be converted to RVR, especially where the minimum is an RVR "
             "and the data is a visibility: RVR = VIS x factor. HI approach + runway lighting: day 1.5 / night 2.0; "
             "any other lighting installation: day 1.0 / night 1.5; no lighting: day 1.0 / night - . Not to be used "
             "for take-off minima (below 400 m VIS), CAT II/III minima or when a reported RVR is available. In "
             "flight, visibility below 800 m: RVR report mandatory, conversion prohibited.",
             Src.OMA, "WEATHER", chapter="10.1 Flight preparation", section="10.1.5.2.8", **CH10,
             logic_ref="minima.apply_vis_kind / checks._compare",
             parameters={"factors": {"HI": {"day": 1.5, "night": 2.0}, "OTHER": {"day": 1.0, "night": 1.5},
                                     "NONE": {"day": 1.0, "night": None}},
                         "planning_period": "day", "not_for_categories": ["CAT II", "CAT III"],
                         "apply_to_forecast_visibility": True, "unknown_lighting_class": "NONE"},
             verification_status=V.DRAFT, severity=Sev.RESTRICTIVE,
             notes="PDF p.341 (OM-A 10-53), table verified on page image. Operator decision 2026-11-16: the table is "
                   "applied to FORECAST (TAF) visibility for planning. The DAY factor is always used for planning "
                   "(lower = conservative); unknown lighting -> OPR-LGT-001 default (HI, operator 2026-11-21, "
                   "Q33; NOTAM ALS / runway lights out -> other lighting). A reported RVR takes precedence; no conversion for CAT II/III (RVR forecast needed -> UNKNOWN)."),
        Rule("OMA-10.5.1.7-01", "EDTO en-route alternate: dispatch weather minima and period of validity",
             "EDTO en-route alternate = adequate airport meeting the EDTO dispatch weather minima for ceiling and "
             "visibility throughout the period of validity: CAT I or CAT II & III approach - DH/DA + 200 ft, "
             "authorised visibility + 800 m; non-precision or circling - MDH/MDA + 400 ft, authorised visibility "
             "+ 1500 m (aircraft category C). Period of validity: 1 h before the earliest ETA to 1 h after the "
             "latest ETA (10.5.1.7.3). Crosswind forecast within aircraft capability; NOTAMs/SNOWTAMs reviewed. "
             "EDTO dispatch minima do not apply once in flight.",
             Src.OMA, "EDTO", chapter="10.5 EDTO", section="10.5.1.7.1 / 10.5.1.7.2 / 10.5.1.7.3", **CH10,
             logic_ref="minima._edto_options / windows",
             parameters={"precision": {"ceiling_add_ft": 200, "vis_add_m": 800},
                         "npa_circling": {"ceiling_add_ft": 400, "vis_add_m": 1500},
                         "validity_before_min": 60, "validity_after_min": 60},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="PDF p.707-708 (OM-A 10-419/420). Table verified on page image. Operator 2026-11-16 (Q9): the "
                   "validity period is entered manually by the dispatcher per alternate and used as entered."),
        Rule("OMA-10.5.1.7.5-01", "EDTO dispatch fuel - critical fuel scenario",
             "Critical fuel scenario at the CP (engine + pressurisation failure, or pressurisation failure only - the "
             "higher). Diversion fuel includes: burn CP to alternate (worst case, FL100 or higher if oxygen allows); "
             "15 min holding at 1500 ft at max endurance speed; APU if required; 5% wind-error reserve; icing "
             "(engine and wing anti-ice for the time icing is forecast; plus 3.5% A320 / 0.5% A330 OEI, 6% A320 / 1% "
             "A330 two-engine); 5% engine deterioration. Normally computed by the CFP.",
             Src.OMA, "EDTO", chapter="10.5 EDTO", section="10.5.1.7.5", **CH10,
             logic_ref="flight_engine._check_edto (checklist - fuel not computed)",
             parameters={"holding_min": 15, "holding_ft": 1500, "wind_error_pct": 5, "deterioration_pct": 5,
                         "icing_oei_pct": {"A320": 3.5, "A330": 0.5}, "icing_two_eng_pct": {"A320": 6, "A330": 1}},
             verification_status=V.DRAFT, notes="PDF p.709-710 (OM-A 10-421/422)."),
        Rule("OMA-10.5.2-01", "EDTO operational policies - diversion speed, reference weight, distance",
             "Diversion speed schedule: A320-232 320 kt, A330-243 310 kt. Reference weight: A320 70,000 kg; A330 "
             "217,000 kg. Maximum diversion distance: A320 (120 min) 833 NM; A320 (180 min) 1,246 NM; A330 (120 min) "
             "820 NM. Maximum diversion time per 10.5.2.1: A320 180/120 min, A330 120 min (certified 120). Before "
             "the EEP, en-route alternate forecasts must meet published landing minima.",
             Src.OMA, "EDTO", chapter="10.5 EDTO", section="10.5.2.1 / 10.5.2.3", **CH10,
             logic_ref="EDTO page / flight_engine._check_edto",
             parameters={"diversion_speed_kt": {"A320": 320, "A330": 310},
                         "reference_weight_kg": {"A320": 70000, "A330": 217000},
                         "max_diversion_distance_nm": {"A320": {"120": 833, "180": 1246}, "A330": {"120": 820}}},
             verification_status=V.DRAFT,
             notes="PDF p.713-715 (OM-A 10-425..427). 10.5.2.1 lists A320 180 min, but 10.5.1.4.1 ('temporary "
                   "approved for 120 minutes') and the CAAI Ops Specs (120 min) govern - the app uses 120 min."),

        # ------------------------------------------------------------------ fuel (10.1.8)
        Rule("OMA-10.1.8.2-01", "Fuel policy - standard procedure",
             "Required fuel = taxi + trip + reserve fuel (contingency + alternate if required + final reserve + "
             "additional if required) + extra. Contingency: 5% of trip fuel but not less than 5 min holding at 1500 ft "
             "above destination (standard conditions); no other IAR 522(C)(3) options used. Alternate fuel: missed "
             "approach at destination to landing at the destination alternate filed in the OFP; with two destination "
             "alternates, the alternate requiring the greater amount. No destination alternate (10.1.5.4): reserve "
             "must include fuel to hold 15 min at 1500 ft above destination elevation. Final reserve: 30 min holding at "
             "1500 ft above aerodrome elevation, at the estimated mass on arrival at the alternate (or destination). "
             "Additional fuel: engine failure / depressurisation at the most critical point, descend and proceed to an "
             "adequate aerodrome, hold 15 min at 1500 ft, approach and land - only if not covered by the other "
             "portions. Extra fuel: at the discretion of the dispatcher and/or commander.",
             Src.OMA, "Fuel", chapter="10.1.8 Determination of the Quantities of Fuel and Oil",
             section="10.1.8.1 / 10.1.8.2", **CH10, logic_ref="flight_engine._check_fuel",
             parameters={"contingency_pct": 5, "contingency_min_hold_min": 5, "final_reserve_hold_min": 30,
                         "no_alternate_hold_min": 15, "additional_hold_min": 15},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.357-359 (OM-A 10-69..71)."),
        Rule("OMA-10.1.8.2-02", "Economical fuel tankering",
             "Decision reserved to Management. About 2% (A320) / 3% (A330) per hour of the tankered fuel is burned "
             "to carry it. No delays from tankering; payload may be restricted; tankering limited to 500 kg (A320) / "
             "2000 kg (A330) below the restricted landing weight; not permitted from contaminated runways or in "
             "severe adverse weather; ReFuel EU takes precedence; avoid when de-icing is expected at destination. "
             "With ice accretion expected: destination OAT below 10 degC not recommended, below 5 degC not permitted "
             "(unless a minimum refuel of 5 t A320 / 25 t A330 is expected for the next flight). Operator decision "
             "2026-12-20: the destination OAT limits apply on EVERY flight (not only with ice accretion), and visible "
             "moisture at the destination around landing (rain, snow, drizzle, mist, fog...) is warned.",
             Src.OMA, "Fuel", chapter="10.1.8 Determination of the Quantities of Fuel and Oil",
             section="10.1.8.2 (Economical fuel tankering)", **CH10,
             logic_ref="flight_engine._check_fuel / engine.tankering",
             parameters={"burn_pct_per_hour": {"A320": 2, "A330": 3},
                         "landing_weight_margin_kg": {"A320": 500, "A330": 2000},
                         "oat_not_recommended_c": 10, "oat_not_permitted_c": 5,
                         "min_refuel_t": {"A320": 5, "A330": 25},
                         "visible_moisture_codes": ["RA", "SN", "DZ", "SG", "PL", "GR", "GS", "IC", "UP", "BR",
                                                    "FG"],
                         "other_conditions": [
                             "Tankering is a Management decision.",
                             "No delays may arise from tankering; payload may be restricted.",
                             "Limited to 500 kg (A320) / 2000 kg (A330) below the restricted landing weight.",
                             "Not permitted when operating from contaminated runways or in severe adverse weather.",
                             "ReFuel EU takes precedence over economic tankering.",
                             "Avoid tankering when de-icing is expected at the destination."]},
             verification_status=V.DRAFT,
             notes="PDF p.359-360 (OM-A 10-71/72). OAT: 'higher than 10' -> above 10 may be considered; 10 to 5 "
                   "inclusive not recommended; below 5 not permitted (boundaries and moisture list confirmed by the operator "
                   "2026-12-20). Operator decisions 2026-12-20 (register Q54): "
                   "limits on every flight; visible-moisture warning; landing OAT from the dispatcher's entry or the "
                   "model forecast (OPR-TMP-001)."),
        Rule("OMA-10.1.8.3-01", "PDP procedure and isolated destination",
             "Pre-determined point (PDP) re-dispatch: the flight is not continued beyond the PDP unless destination "
             "weather is at or above landing minima and all destination alternates at or above alternate planning "
             "minima at the expected time of use. Isolated destination (PDP used as point of no return): fuel for "
             "the section from the decision point to the isolated destination plus a total reserve sufficient to fly "
             "two hours at normal cruise consumption above the destination; forecast weather from 2 h before to 2 h "
             "after ETA at landing minima (ALM) or better. Isolated aerodromes are defined via the 2.3.7.5 procedure "
             "or ad hoc by VP Flight Operations (10.1.8.4).",
             Src.OMA, "Fuel", chapter="10.1.8 Determination of the Quantities of Fuel and Oil",
             section="10.1.8.3 / 10.1.8.4", **CH10, logic_ref="flight_engine._check_fuel / windows",
             parameters={"isolated_reserve_h": 2, "isolated_wx_before_min": 120, "isolated_wx_after_min": 120},
             verification_status=V.DRAFT, severity=Sev.CRITICAL, notes="PDF p.360-362 (OM-A 10-72..74)."),

        # ------------------------------------------------------------------ aerodrome authorisation
        Rule("OMA-2.3.7-01", "Aerodrome authorisations and limitations",
             "Operate only to/from pre-approved aerodromes, subject to the type of airport v. operation type "
             "(destination / alternate / refuelling). No operations outside Israel to aerodromes without ATC tower "
             "service. Non-scheduled / new destinations require the 2.3.7.5 approval procedure (VP Operations).",
             Src.OMA, "OM-A", chapter="2.3 Operations Specifications", section="2.3.7", **CH2,
             logic_ref="check_oma", verification_status=V.DRAFT, severity=Sev.CRITICAL,
             parameters={"list_authorized_uses": ["DESTINATION", "ALTERNATE"], "home_countries": ["ISRAEL", "IL"]},
             required_information="A/B/C category per airport.",
             notes="PDF p.88-92 (OM-A 2-39..43). Per-type lists imported (A320, A330). Operator 2026-11-16: every "
                   "airport on a type list is authorised as destination and alternate; the A330 four-column table "
                   "has no pairing meaning (both columns destination and alternate)."),
        # operator rule kept with the OM-A rules (registrations are company data, never in the installer)
        Rule("OPR-EDTO180-001", "EDTO 180 min approval per registration (operator statement - OM-A not yet updated)",
             "Operator statement 2026-12-06: the airline is approved for EDTO with a maximum diversion time of 180 "
             "minutes for the listed registrations. The OM-A (Ops Specs 2.3.1, 10.5.2) is not updated yet: for these "
             "registrations the dispatcher chooses per EDTO alternate 'EDTO (120 min)' or 'EDTO (180 min)' (or a "
             "60-min airport); every other aircraft keeps 120 min. The 180 min maximum diversion distance is taken "
             "from OM-A 10.5.2 Table 3 where it is given; where it is not (A330), from max_diversion_distance_nm here "
             "- empty until the operator enters it (then the 180 min distance is unknown: no circle, no suggestion "
             "radius). EDTO alternate weather minima and period of validity are the same for 120 and 180 min "
             "(OM-A 10.5.1.7).",
             Src.DISPATCHER, "EDTO", source_document="Operator statement (dispatcher, 2026-12-06)",
             logic_ref="engine.edto_approval",
             parameters={"registrations": ["4X-ABI", "4X-BAK", "4X-BAL"], "max_diversion_min": 180,
                         "max_diversion_distance_nm": {"A320": None, "A330": 1246}},
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="A330 180 min distance 1246 NM: operator decision 2026-12-19 - the same value as the A320 180 min "
                   "distance of OM-A 10.5.2 Table 3 (the OM-A gives no A330 180 min value)."),
        # operator rule kept with the OM-A rules (fleet values are company data, never in the installer)
        Rule("OPR-RFF-001", "RFF in Dispatch Flow - A330 below category 8 is red",
             "Operator decision 2026-11-29: in Dispatch Flow, an airport whose available RFFS category (published, or "
             "lowered by NOTAM) is below the value below for the aircraft family is NOT SUITABLE (red), for every role. "
             "Stricter than OM-A 10.1.4.2 / 10.1.4.2.1 (which allow one / two categories below with coordination); "
             "the Flight Assessment page still shows the OM-A assessment. Unknown RFF adds nothing in the flow. "
             "A320: not set (no flow RFF check).",
             Src.DISPATCHER, "RFF", source_document="Operator decision (dispatcher, 2026-11-29)",
             logic_ref="checks._rff_flow_flag / flow.flow_row",
             parameters={"flow_red_below": {"A330": 8}},
             verification_status=V.DRAFT, severity=Sev.RESTRICTIVE),
        # operator sheet kept with the OM-A rules (company document, never in the installer)
        Rule("OPR-USCAN-001", "USA / Canada airports - calculated per the A330 'Main differences' sheet",
             "Operator decision 2026-12-16: every airport in the USA or Canada (departure, destination, alternates, "
             "take-off alternate, en-route / EDTO) is ALWAYS calculated per the A330 sheet 'Main differences: "
             "Europe - USA - Canada' (Revision 8, page 3, 26 Sep 2026). The sheet's penalties are added ON TOP of "
             "the other penalties, never instead of them (operator 2026-12-16): at an EDTO alternate the EDTO "
             "increment (OM-A 10.5.1.7.2) first, then the USA / Canada alternate increments; CAT II / CAT III "
             "alternate increments are added to the approach minimum. Approach category: Vref up to 140 kt CAT C, "
             "above 140 kt CAT D. Take-off minimum 600 ft RVR; Canada: LVO take-off only for captains with 100 hours "
             "or more. CAT I: 1/2 SM or RVR 1800 ft (OM-A 10.1.5.2.4 is not used anywhere, operator "
             "2026-12-16). CAT II: USA 1000 ft / 1200 ft, all three RVRs controlling; Canada "
             "1200 ft (TDZ) and 600 ft (MID). CAT III: 700 ft TDZ, MID and stop-end 300 ft or above (rollout inop: "
             "MID 400 ft). CAT II/III crosswind: USA 15 kt, Canada 20 kt. Alternates USA: 2 navaids with straight-in "
             "approaches - add 200 ft and 1/2 SM to the HIGHER minima; 1 navaid with any approach - add 400 ft and "
             "1 SM; CAT III - add 200 ft and 1/2 SM; CAT II - add 300 ft and 3/4 SM. Alternates Canada: 2 precision "
             "approaches - add 200 ft and 1/2 SM to the LOWER minima, not below 400 ft and 1 SM; 1 precision approach "
             "- add 300 ft and 1 SM, not below 600 ft and 2 SM; no precision approach - add 300 ft and 1 SM, not "
             "below 800 ft and 2 SM. Airport minima: visibility and ceiling apply; gusts always apply. RFFS: USA "
             "Index D, no reductions; Canada as Europe. Inexperienced captain: higher of minimum + 1/2 SM or 1 SM "
             "(RVR: minimum + 2400 ft or 5000 ft). Extended delay with doors closed (to and from USA airports): "
             "30 min inform passengers, 2 h food and water, 4 h disembark (OM-A 10.3.18.1.22). Approach ban "
             "decision point: FAF (Canada: CAT II/III - RVR below minimum after the FAF - go-around). Slot: EDCT "
             "-5 to +5 min.",
             Src.DISPATCHER, "Weather",
             source_document="A330 'Main differences: Europe - USA - Canada' Rev 8 p.3 (26 Sep 2026); operator "
                             "decision 2026-12-16",
             logic_ref="engine.region_rules (landing_minima / minima / checks)",
             parameters={
                 "USA": {
                     "cat_c_max_vref_kt": 140,
                     "takeoff_min_rvr_ft": 600,
                     "cat1": {"vis_sm": 0.5, "rvr_ft": 1800},
                     "cat2_rvr_ft": 1200, "cat3_rvr_ft": 700,
                     "cat23_max_crosswind_kt": 15,
                     "alternate": {"two_navaids": {"add_ft": 200, "add_sm": 0.5},
                                   "one_navaid": {"add_ft": 400, "add_sm": 1},
                                   "cat3": {"add_ft": 200, "add_sm": 0.5},
                                   "cat2": {"add_ft": 300, "add_sm": 0.75}},
                     "gusts_always": True, "rff_no_reductions": True,
                     "inexperienced_vis": {"add_sm": 0.5, "min_sm": 1, "add_rvr_ft": 2400, "min_rvr_ft": 5000},
                     "notes": ["CAT II: 1000 ft / 1200 ft - all three RVRs (TDZ, MID, rollout) are controlling "
                               "(1200 ft used; 1000 ft not credited automatically).",
                               "CAT III: TDZ RVR controlling; MID and stop-end 300 ft or above (rollout inop: MID "
                               "400 ft or above).",
                               "Approach ban decision point: FAF (OM-A 10.4.7).",
                               "Slot: EDCT -5 to +5 min.",
                               "Extended delay with doors closed (to and from USA airports): 30 min inform "
                               "passengers, 2 h food and water, 4 h disembark - consult OM-A 10.3.18.1.22."]},
                 "CANADA": {
                     "cat_c_max_vref_kt": 140,
                     "takeoff_min_rvr_ft": 600, "lvto_inexperienced_captain": False,
                     "cat1": {"vis_sm": 0.5, "rvr_ft": 1800},
                     "cat2_rvr_ft": 1200, "cat3_rvr_ft": 700,
                     "cat23_max_crosswind_kt": 20,
                     "alternate": {"two_precision": {"add_ft": 200, "add_sm": 0.5, "min_ft": 400, "min_sm": 1},
                                   "one_precision": {"add_ft": 300, "add_sm": 1, "min_ft": 600, "min_sm": 2},
                                   "npa_only": {"add_ft": 300, "add_sm": 1, "min_ft": 800, "min_sm": 2}},
                     "gusts_always": True, "rff_no_reductions": False,
                     "inexperienced_vis": {"add_sm": 0.5, "min_sm": 1, "add_rvr_ft": 2400, "min_rvr_ft": 5000},
                     "notes": ["CAT II: 1200 ft if TDZ or MID RVR available; 1200 ft (TDZ) and 600 ft (MID) if both "
                               "are available. Manual landing only if the autopilot is inoperative.",
                               "CAT III: TDZ RVR controlling; MID and stop-end 300 ft or above (rollout inop: MID "
                               "400 ft or above).",
                               "Approach ban decision point: FAF. CAT II/III: RVR below the minimum after the FAF - "
                               "go-around (OM-A 10.4.7).",
                               "Slot: EDCT -5 to +5 min."]},
             },
             verification_status=V.DRAFT, severity=Sev.CRITICAL,
             notes="Sheet received 2026-12-16 (A330, Revision 8, page 3). The sheet says the OM-A controls where they "
                   "differ; the operator decided 2026-12-16 that USA / Canada airports are ALWAYS calculated per the "
                   "sheet (register Q51). CAT II USA '1000 ft / 1200 ft': 1200 ft used (1000 ft not credited "
                   "automatically). Alternates CAT II / CAT III: 'add' read as an increment to the approach minimum "
                   "(the OM-A 10.1.5.4 USA table gives fixed values). Conversions: 1 SM = 1609 m, 1 ft = 0.3048 m."),
        # operator corrections of the authorised airports lists (company data, never in the installer)
        Rule("OPR-APL-001", "Authorised airports lists - operator corrections applied at import",
             "Operator 2026-11-16: rows of the type lists whose source document is wrong (columns swapped, ICAO "
             "truncated, wrong IATA) are corrected when the list PDF is imported (and in the stored list when a new "
             "OM-A pack arrives). The source values are kept in the entry note. Rows: [source ICAO, source IATA, ICAO, "
             "IATA, reason] per aircraft family; remove_duplicates: ICAO codes listed twice by mistake (first row "
             "kept); notes: information added to an entry (operator 2026-12-25).",
             Src.DISPATCHER, "Airports", source_document="Operator confirmation (dispatcher, 2026-11-16)",
             logic_ref="data.approval_list.parse_pdf",
             parameters={"corrections": {"A320": [
                             ["PEK", "ZBA", "ZBAA", "PEK", "columns swapped and ICAO truncated in source - Beijing Capital"],
                             ["PVG", "ZSP", "ZSPD", "PVG", "columns swapped and ICAO truncated in source - Shanghai Pudong"],
                             ["SZX", "ZGS", "ZGSZ", "SZX", "columns swapped and ICAO truncated in source - Shenzhen"],
                             ["UCFM", "FRU", "UCFM", "BSZ", "IATA for UCFM is BSZ (operator)"],
                             # operator 2026-12-25 (register Q15)
                             ["HYD", "VOHS", "VOHS", "HYD", "columns swapped in source - Hyderabad"],
                             ["OJAI", "AM", "OJAI", "AMM", "IATA for OJAI (Amman Queen Alia) is AMM"],
                             ["HHMS", "MS", "HHMS", "ASM", "IATA for HHMS (Asmara) is ASM"],
                             ["EPWA", "WA", "EPWA", "WAW", "IATA for EPWA (Warsaw Chopin) is WAW"],
                             ["EKVG", "FAO", "EKVG", "FAE", "FAO is Faro (LPFR); IATA for EKVG (Vagar) is FAE"],
                             ["EGPD", "GDN", "EGPD", "ABZ", "IATA for EGPD (Aberdeen) is ABZ (GDN is Gdansk)"],
                             ["LRIQ", "FLR", "LIRQ", "FLR", "ICAO for Florence (FLR) is LIRQ"],
                             ["EZNV", "LED", "ENZV", "SVG", "Stavanger is ENZV / SVG (LED is St Petersburg, ULLI)"]]},
                         # operator 2026-12-25 (Q15): listed twice by mistake - the first row kept
                         "remove_duplicates": {"A320": ["EGBB", "UWKD", "LDPL", "ENTC", "ENZV"]},
                         "notes": {"A320": [["EDDT", "Berlin Tegel - closed in 2020 (operator 2026-12-25)"],
                                            ["EYKI", "Kaisiadorys, Lithuania - civil airport (operator 2026-12-25)"]]},
                         # operator 2026-12-25 (Q15): airports with no IATA code (a missing IATA is not an issue)
                         "no_iata": {"A320": ["EYKI"]},
                         # operator 2026-12-25 (Q15): rows taken off the list (URRR: ROV is URRP)
                         "remove": {"A320": ["URRR"]}},
             verification_status=V.DRAFT, severity=Sev.ADVISORY),
    ]


# --------------------------------------------------------------------------- fleet (moved from data/demo.py 2026-12-07)

OMA_AIRCRAFT_SOURCE = ("OM-A: 2.3.1/2.3.3 (Ops Specs, fleet), 10.1.4.2 (RFFS), 10.1.5 (approach cat C), "
                       "10.3.18.3.4.4/.5 (crosswind, A330 min width 45 m). Tailwind: rule OMA-10.3.18.3.4.4-02.")


def oma_aircraft() -> list:
    """The operator's fleet types - values come from OM-A rules, not from this record (except name/category)."""
    from ..core.models import AircraftType
    return [
        AircraftType("A320", "AIRBUS A-320-232", 2, max_crosswind_kt=None, max_tailwind_kt=None,
                     min_runway_length_m=None, min_runway_width_m=None, required_rff_category=None,
                     is_demo=False, data_source=OMA_AIRCRAFT_SOURCE, approach_category="C", oma_family="A320"),
        AircraftType("A330", "AIRBUS A-330-243", 2, max_crosswind_kt=None, max_tailwind_kt=None,
                     min_runway_length_m=None, min_runway_width_m=45, required_rff_category=None,
                     is_demo=False, data_source=OMA_AIRCRAFT_SOURCE, approach_category="C", oma_family="A330"),
    ]


# --------------------------------------------------------------------------- A330 authorised airports lists
# (moved from data/approval_list.py 2026-12-11: company data, never in the installer)
# The five A330 PDFs are scanned images without a text layer. They were transcribed by reading the
# rendered page images at high resolution (2026-11-16); every row was checked against the image.
# Format: (file, raw ICAO, raw IATA, note)
A330_TRANSCRIPTION: list[tuple[str, str, str, str]] = []
_A330_PAIRS = [  # A330 1.pdf - four columns: ICAO IATA | ICAO IATA (meaning of the pairing not stated)
    ("LKPR", "PRG", "EDDB", "BER"), ("LLER", "ETM", "LLBG", "TLV"), ("LGRP", "RHO", "LGAV", "ATH"),
    ("LGAV", "ATH", "LBWN", "VAR"), ("LIRF", "FCO", "LIPX", "VRN"), ("EYVI", "VNO", "EYKA", "KUN"),
    ("LIPX", "VRN", "LIRF", "FCO"), ("LBWN", "VAR", "LGAV", "ATH"), ("LLBG", "TLV", "LCLK", "LCA"),
    ("LCLK", "LCA", "LLBG", "TLV"), ("LHBP", "BUD", "LKPR", "PRG"), ("EINN", "SNN", "EIDW", "DUB"),
    ("ENBR", "BGO", "ENGM", "OSL"), ("EGLL", "LHR", "EHAM", "AMS"), ("LFPG", "CGD", "EGLL", "LHR"),
    ("EHAM", "AMS", "EGLL", "LHR"), ("LEMD", "MAD", "LEBL", "BCN"), ("EDDF", "FRA", "EDDM", "MUC"),
    ("LEBL", "BCN", "LEMD", "MAD"), ("EDDM", "MUC", "EDDF", "FRA"), ("EIDW", "DUB", "EINN", "SNN"),
    ("LPPT", "LIS", "LPPR", "OPO"), ("LPPR", "OPO", "LPPT", "LIS"), ("EDDB", "BER", "LHBP", "BUD"),
    ("LKPR", "PRG", "LHBP", "BUD"), ("EYKA", "KUN", "EYVI", "VNO"), ("ENGM", "OSL", "ENBR", "BGO"),
    ("UGTB", "TBS", "UBBB", "GYD"), ("EPKK", "KRK", "EPKT", "KTW"), ("EPWA", "WAW", "EPKK", "KRK"),
    ("EPKT", "KTW", "EPKK", "KRK"), ("EPRZ", "RZE", "EPKK", "KRK"), ("LROP", "OTP", "LBWN", "VAR"),
    ("LIMC", "MXP", "LIRF", "FCO"),
]
for a, b, c, d in _A330_PAIRS:
    # operator 2026-11-16: the pairing has no meaning - both airports authorised as destination and alternate
    A330_TRANSCRIPTION.append(("A330 1.pdf", a, b, f"4-column table, left (same row as {c})"))
    A330_TRANSCRIPTION.append(("A330 1.pdf", c, d, f"4-column table, right (same row as {a})"))
A330_TRANSCRIPTION += [("A330 2.pdf", a, b, "") for a, b in [
    ("OMDW", "DWC"), ("UAAA", "ALA"), ("OJAI", "AMM"), ("OBBI", "BAH"), ("UBBB", "GYD"), ("VOBL", "BLR"),
    ("", "BKK"), ("ZBAA", "PEK"), ("ZUUU", "CTU"), ("OMDB", "DXB"), ("ZGGG", "CAN"), ("HYD", "VOHS"),
    ("VABB", "BOM"), ("VIDP", "DEL"), ("PVG", "ZSPD"), ("SZX", "ZGSZ"), ("UTTT", "TAS"), ("ZHCC", "CGO"),
    ("UCFM", "BSZ"), ("UTAT", "TAZ"), ("UATT", "AKX"), ("UAII", "CIT")]]
A330_TRANSCRIPTION += [("a330 3.pdf", a, b, "") for a, b in [
    ("HAAB", "ADD"), ("GMAD", "AGA"), ("GMMN", "CMN"), ("HTDA", "DAR"), ("HDAM", "JIB"), ("FLKK", "LUN"),
    ("HTKJ", "JRO"), ("GMMX", "RAK"), ("HKMO", "MBA"), ("HKJK", "NBO"), ("HTZA", "ZNZ")]]
A330_TRANSCRIPTION += [("a330 4.pdf", a, b, "") for a, b in [("BIKF", "KEF"), ("BGSF", "SFJ"), ("LPLA", "TER")]]
A330_TRANSCRIPTION += [("a330 5.pdf", a, b, "") for a, b in [
    ("KJFK", "JFK"), ("KMIA", "MIA"), ("KEWR", "EWR"), ("KBDL", "BDL"), ("KBWI", "BWI"), ("KFLL", "FLL"),
    ("KBOS", "BOS"), ("KTUS", "TUS"), ("KPHL", "PHL"), ("KMZJ", "MZJ"), ("KIAD", "IAD"), ("CYQX", "YQX"),
    ("CYYR", "YYR"), ("CYHZ", "YHZ"), ("CYYT", "YYT"), ("CYUL", "YUL"), ("CYYZ", "YYZ"), ("KORD", "ORD")]]


# Operator corrections (confirmed by the operator, 2026-11-16).
# key: (file, source ICAO, source IATA) -> (ICAO, IATA, reason). The source values are kept in the entry note.
A330_CORRECTIONS: dict[tuple[str, str, str], tuple[str, str, str]] = {
    ("A330 2.pdf", "", "BKK"): ("VTBS", "BKK", "ICAO added - BKK is Bangkok (Suvarnabhumi) International"),
    ("A330 1.pdf", "LFPG", "CGD"): ("LFPG", "CDG", "IATA corrected - Paris Charles de Gaulle is CDG"),
    ("A330 2.pdf", "HYD", "VOHS"): ("VOHS", "HYD", "columns swapped in source - Hyderabad"),
    ("A330 2.pdf", "PVG", "ZSPD"): ("ZSPD", "PVG", "columns swapped in source - Shanghai Pudong"),
    ("A330 2.pdf", "SZX", "ZGSZ"): ("ZGSZ", "SZX", "columns swapped in source - Shenzhen"),
}


def a330_entries() -> list:
    """The transcribed A330 lists with the operator corrections, validated (ApprovalEntry list)."""
    from ..data.approval_list import ApprovalEntry, apply_corrections, validate
    es = [ApprovalEntry(row=i + 1, raw_icao=a, raw_iata=b, source_ref=f, note=n)
          for i, (f, a, b, n) in enumerate(A330_TRANSCRIPTION)]
    apply_corrections(es, A330_CORRECTIONS, lambda e: (e.source_ref, e.raw_icao, e.raw_iata))
    return validate(es, flag_duplicates=False)
