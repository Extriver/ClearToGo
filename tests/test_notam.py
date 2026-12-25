from datetime import datetime, timezone

from cleartogo.core.enums import Status
from cleartogo.engine.notam_analysis import analyze_notams
from cleartogo.parsers.notam import Activity, NotamCategory, parse_notams

UTC = timezone.utc

TEXT = """A0201/26 NOTAMN
Q) XDZZ/QMRLC/IV/NBO/A/000/999/3200N03454E005
A) XDMA B) 2611150000 C) 2611302359
D) DAILY 2200-0400
E) RWY 09/27 CLSD DUE TO MAINT

B0455/26 NOTAMN
Q) XDZZ/QICAS/I/NBO/A/000/999/3130N03500E025
A) XDMB B) 2611160600 C) 2611181800 EST
E) ILS RWY 12 U/S

A0190/26 NOTAMN
Q) XDZZ/QOBCE/IV/M/A/000/005/3200N03454E005
A) XDMA B) 2611100000 C) 2611200000
E) CRANE ERECTED 450M S OF THR RWY 27

A0203/26 NOTAMC A0190/26
Q) XDZZ/QOBXX/IV/M/A/000/005/3200N03454E005
A) XDMA B) 2611160800
E) CRANE REMOVED

D0310/26 NOTAMN
Q) XDZZ/QXXXX/IV/NBO/A/000/999/3050N03520E005
A) XDMA B) 2611140000 C) PERM
E) SEE AIP SUP 045/26 FOR PROCEDURES DURING CONSTRUCTION PHASE 2
"""


def test_split_and_parse():
    ns = parse_notams(TEXT)
    assert [n.notam_id for n in ns] == ["A0201/26", "B0455/26", "A0190/26", "A0203/26", "D0310/26"]
    rwy = ns[0]
    assert rwy.q_code == "QMRLC"
    assert rwy.category == NotamCategory.RUNWAY_CLOSURE
    assert rwy.runways == ["09", "27"]
    assert rwy.schedule_windows == [(22 * 60, 4 * 60)]
    assert rwy.start == datetime(2026, 11, 15, 0, 0, tzinfo=UTC)
    ils = ns[1]
    assert ils.category == NotamCategory.ILS_OUTAGE and ils.runways == ["12"]
    assert ils.end_estimated
    assert ns[3].is_cancellation and ns[3].referenced_id == "A0190/26"
    assert ns[4].category == NotamCategory.UNKNOWN and ns[4].requires_manual_review
    assert ns[4].permanent


def test_schedule_activity():
    rwy = parse_notams(TEXT)[0]
    # 12:00-13:00 is outside the overnight 2200-0400 schedule
    act, _ = rwy.activity(datetime(2026, 11, 16, 12, tzinfo=UTC), datetime(2026, 11, 16, 13, tzinfo=UTC))
    assert act == Activity.INACTIVE
    act, _ = rwy.activity(datetime(2026, 11, 16, 23, tzinfo=UTC), datetime(2026, 11, 17, 0, tzinfo=UTC))
    assert act == Activity.ACTIVE
    act, _ = rwy.activity(datetime(2026, 11, 17, 2, tzinfo=UTC), datetime(2026, 11, 17, 3, tzinfo=UTC))
    assert act == Activity.ACTIVE


def test_est_end_is_possible_after_expiry():
    ils = parse_notams(TEXT)[1]
    act, _ = ils.activity(datetime(2026, 11, 19, 0, tzinfo=UTC), datetime(2026, 11, 19, 1, tzinfo=UTC))
    assert act == Activity.POSSIBLE


def test_cancellation_and_effects():
    ns = parse_notams(TEXT)
    eff = analyze_notams(ns, "XDMA", datetime(2026, 11, 16, 23, tzinfo=UTC), datetime(2026, 11, 17, 0, tzinfo=UTC))
    by_id = {i.notam.notam_id: i for i in eff.items}
    assert by_id["A0190/26"].superseded
    assert "09" in eff.closed_runways and "27" in eff.closed_runways
    assert by_id["D0310/26"].status == Status.CONDITIONAL  # manual review
    assert by_id["B0455/26"].status == Status.CONDITIONAL  # location mismatch (XDMB NOTAM in XDMA list)


def test_unstructured_text_flagged():
    ns = parse_notams("SOMETHING IMPORTANT HAPPENS AT THE AIRPORT")
    assert len(ns) == 1 and ns[0].requires_manual_review


def test_faa_domestic_format():
    ns = parse_notams("!JFK 11/123 JFK RWY 04L/22R CLSD 2611161200-2611161800")
    n = ns[0]
    assert n.format == "FAA domestic"
    assert n.category == NotamCategory.RUNWAY_CLOSURE
    assert n.runways == ["04L", "22R"]
    assert n.applies_to("KJFK")


def test_rff_category_extracted():
    ns = parse_notams("C0077/26 NOTAMN\nQ) XDZZ/QFFCH/IV/NBO/A/000/999/3115N03430E005\n"
                      "A) XDMC B) 2611150000 C) 2611210000\nE) RFF CAT REDUCED TO CAT 6")
    assert ns[0].category == NotamCategory.RFF and ns[0].rff_category == 6


def test_operator_not_relevant_fuel_and_contacts():
    from cleartogo.engine.notam_analysis import operator_not_relevant
    from cleartogo.parsers.notam import parse_notam
    from cleartogo.rules import RuleSet, default_rules
    cfg = RuleSet(default_rules()).get("OPR-NOTAM-002").parameters

    def why(e):
        return operator_not_relevant(parse_notam(f"A0001/26 NOTAMN\nA) CYYT B) 2611010000 C) PERM\nE) {e}"), cfg)

    assert "fleet uses JET A-1" in why("FUEL 100LL NOT AVBL AT SHELL")
    assert "AVGAS" in why("AVGAS NOT AVBL")
    assert why("JET A1 NOT AVBL") == ""                       # our fuel - relevant
    assert why("FUEL NOT AVBL") == ""                         # fuel in general - relevant
    assert why("JET A1 AND 100LL NOT AVBL") == ""             # mentions our fuel - relevant
    assert why("JET A1 NOT AVBL, CTC TEL 709 555 0000") == ""  # contact inside an operational NOTAM - relevant
    assert "publication amendment" in why("AMEND PUBLICATIONS: SERVICES: DELETE: HANDLING SVCS 122.9 709-758-3200")
    assert "contact details" in why("HANDLING AGENT NEW TEL 709-555-0000 FAX 709-555-0001")
    assert why("AMEND PUBLICATIONS: RWY 16 LDA 2500M") == ""  # operational content - relevant
    assert why("PPR REQUIRED, TEL 709 555 0000") == ""
    assert operator_not_relevant(parse_notam("A0001/26 NOTAMN\nA) X B) 2611010000 C) PERM\nE) AVGAS NOT AVBL"),
                                 None) == ""                  # rule inactive -> nothing hidden


def test_operator_not_relevant_taxiways_and_non_minima_lights():
    from cleartogo.engine.notam_analysis import operator_not_relevant
    from cleartogo.parsers.notam import parse_notam
    from cleartogo.rules import RuleSet, default_rules
    cfg = RuleSet(default_rules()).get("OPR-NOTAM-002").parameters

    def why(e, q="QXXXX"):
        return operator_not_relevant(parse_notam(f"A0001/26 NOTAMN\nQ) KZNY/{q}/IV/NBO/A/000/999/\nA) KJFK "
                                                 f"B) 2611010000 C) PERM\nE) {e}"), cfg)

    assert why("TWY Q4 CLSD") == "taxiway / apron / stand"
    assert why("TWY A7 BTN TWY A AND TWY B WIP IRREGULAR SFC") == "taxiway / apron / stand"
    assert why("APRON TERMINAL 5 RAMP WIP CONST ADJ NW SIDE BARRICADED") == "taxiway / apron / stand"
    assert why("TWY MB IN PAVEMENT RWY GUARD LGT AT RWY 13R/31L U/S") == "taxiway / apron / stand"
    assert why("AD AP RWY STATUS LGT SYSTEM U/S", "QLXAS") == "lights not used for landing minima"
    assert why("RWY 31R LEAD ON LGT AT TWY Y SOUTH SIDE U/S", "QLXAS") == "lights not used for landing minima"
    # minima equipment and PAPI stay relevant
    assert why("ALS RWY 22L U/S", "QLAAS") == ""
    assert why("RWY 04R HIRL U/S", "QLHAS") == ""
    assert why("RWY 04R PAPI U/S", "QLPAS") == ""
    # runway closures are never filtered
    assert why("RWY 13L/31R CLSD") == ""


def test_chart_notes_are_not_equipment_outages():
    from cleartogo.engine.notam_analysis import equipment_outages
    from cleartogo.parsers.notam import parse_notam

    def kinds(e):
        return equipment_outages(parse_notam(f"A0001/26 NOTAMN\nA) KJFK B) 2611010000 C) PERM\nE) {e}"))

    # FAA chart amendment with a note about what to do IF the ALS is inoperative: not an outage
    assert kinds("IAP JOHN F KENNEDY INTL, NEW YORK, NY. VOR RWY 4R, ORIG-B... S-4R CAT C VISIBILITY RVR 5500. "
                 "NOTE: FOR INOPERATIVE ALS, INCREASE S-4R CAT D VISIBILITY TO 1 1/2 SM.") == set()
    assert kinds("JFK IAP JOHN F KENNEDY INTL ILS OR LOC RWY 22L AMDT 26 WHEN ALS INOP INCREASE VIS") == set()
    # real outages still detected
    assert kinds("ALS RWY 22L U/S") == {"ALS"}
    assert kinds("RWY 04R RVR NOT AVBL") == {"RVR"}


# ------------------------------------------------------------------ audit 2026-11-22 (FICTIONAL airport XDMA)

def _one(text, q=""):
    raw = ("A0900/26 NOTAMN\n" + (f"Q) XDZZ/{q}/IV/NBO/A/000/999/\n" if q else "")
           + f"A) XDMA B) 2611150000 C) 2611302359\nE) {text}")
    ns = parse_notams(raw)
    eff = analyze_notams(ns, "XDMA", datetime(2026, 11, 20, 10, tzinfo=UTC), datetime(2026, 11, 20, 12, tzinfo=UTC),
                         operator_relevance={"non_minima_lights_not_relevant": True, "taxiway_apron_not_relevant": True,
                                             "publication_contact_not_relevant": True})
    return ns[0], eff, eff.items[0]


def test_minima_lights_without_q_code_get_their_penalty():
    """REIL / HIRL / RCLL / TDZL / MALSR outages without a Q-line (FAA style) are lighting NOTAMs with a penalty."""
    for text, kind in (("RWY 22 REIL U/S", "REIL"), ("RWY 22 HIRL U/S", "HIRL"), ("RWY 22 RCLL OUT OF SERVICE", "RCL"),
                       ("RWY 22 TDZL UNAVBL", "TDZL"), ("RWY 22 MALSR U/S", "ALS")):
        n, eff, item = _one(text)
        assert n.category == NotamCategory.LIGHTING, text
        assert eff.equipment_out == {"22": {kind: "out"}}, text
        assert item.status == Status.VALID and "penalties" in item.handled_by


def test_minima_light_not_a_plain_outage_is_reviewed_not_hidden():
    """A NOTAM naming ALS / HIRL / REIL / RCL / TDZL that is not a plain outage (shortened, dimmed) changes the
    facility class - it is listed for review, never dropped as a light not used for landing minima."""
    n, eff, item = _one("RWY 22 ALS LEN REDUCED TO 420M")
    assert not item.not_relevant and item.status == Status.CONDITIONAL and not item.handled_by
    assert eff.equipment_out == {}
    _, _, guard = _one("RWY 22 GUARD LGT U/S")  # still not relevant
    assert guard.not_relevant


def test_ils_outage_without_runway_is_never_silent():
    n, eff, item = _one("ILS U/S", q="QICAS")
    assert n.category == NotamCategory.ILS_OUTAGE and eff.ils_unserviceable == {}
    assert "*" in eff.ils_possibly_unserviceable
    assert item.status == Status.CONDITIONAL and not item.handled_by  # listed for review
    _, eff2, item2 = _one("ILS RWY 22 U/S", q="QICAS")
    assert "22" in eff2.ils_unserviceable and item2.status == Status.VALID and item2.handled_by


def test_navaid_outage_is_listed_for_review():
    """Published approaches carry no navaid identifiers, so a VOR / DME / NDB outage cannot be matched to an
    approach automatically: it must reach the dispatcher (SYS-002)."""
    for text, q in (("VOR LCA U/S", ""), ("DVOR/DME LCA U/S", "QNMAS"), ("NDB XD NOT AVAILABLE", "")):
        n, eff, item = _one(text, q)
        assert n.category == NotamCategory.NAVAID_OUTAGE, text
        assert item.status == Status.CONDITIONAL and not item.handled_by, text


def test_glide_path_only_outage():
    _, eff, _ = _one("ILS GP RWY 22 U/S")
    assert "22" in eff.gp_unserviceable and eff.ils_unserviceable == {}
    _, eff, _ = _one("ILS RWY 22 GP U/S", q="QIGAS")
    assert "22" in eff.gp_unserviceable
    _, eff, _ = _one("ILS LOC AND GP RWY 22 U/S")  # localizer too: the whole ILS
    assert "22" in eff.ils_unserviceable and eff.gp_unserviceable == {}
    _, eff, _ = _one("ILS GP RWY 22 U/S", q="QICAS")  # Q-code says the whole ILS: conservative
    assert "22" in eff.ils_unserviceable and eff.gp_unserviceable == {}


def test_runway_named_after_the_equipment_without_rwy():
    """Operator 2026-12-13: 'RVR 21L (UNSERVICEABLE)' names runway 21L - the penalty belongs to 21L only, not to every
    runway as 'possibly in force'. FICTIONAL airport XDMA."""
    from cleartogo.parsers.notam import runways_in
    n, eff, item = _one("XDMA RVR 21L (UNSERVICEABLE) REF AIP XDMA AD 2.22.11.6 HANDLING AGENT XY 00028/08 "
                        "(01 DEC 26) *07 FEB 2008")
    assert n.runways == ["21L"]
    assert eff.equipment_out == {"21L": {"RVR": "out"}}
    assert eff.outages_for("21L") == {"RVR": "out"} and eff.outages_for("03R") == {}
    assert runways_in("TDZ RVR 03R U/S") == ["03R"] and runways_in("PAPI 03L/21R U/S") == ["03L", "21R"]
    assert runways_in("ILS 12/26 U/S") == []  # a date (Dec 2026), not runway ends
    assert runways_in("RVR 2008") == [] and runways_in("RVR 40 U/S") == [] and runways_in("RVR NOT AVBL") == []
    _, eff2, _ = _one("RVR NOT AVBL")  # no runway: still every runway, 'possibly' (conservative)
    assert eff2.outages_for("03R") == {"RVR": "possible"}


def test_caution_marks_only_the_operator_categories():
    """Operator 2026-12-24: CAUTION only for runway closure, TORA/TODA/LDA change, airport closure, curfew, ILS INOP."""
    from cleartogo.parsers.notam import parse_notam
    from cleartogo.engine.notam_view import CAUTION
    cases = {
        "RWY 04/22 CLSD": True,
        "RWY 22 TORA 2500M TODA 2600M LDA 2300M": True,
        "AD CLSD": True,
        "AD HR OF OPS 0500-2100": True,  # curfew / opening hours
        "ILS RWY 22 U/S": True,
        "TWY B CLSD": False,
        "APRON STAND 12 CLSD": False,
        "SOMETHING UNUSUAL ABOUT THE APRON SIGNS": False,
    }
    for text, caution in cases.items():
        n = parse_notam(f"A0001/26 NOTAMN\nA) XAAA B) 2612010000 C) 2612312359\nE) {text}")
        assert (n.category in CAUTION) is caution, (text, n.category)


def test_inner_marker_outage_is_not_an_ils_outage():
    # FAA 'NAV ILS RWY 22L IM U/S' = inner marker: the ILS stays usable, no CAUTION 'ILS INOP' (2026-12-25)
    from cleartogo.parsers.notam import NotamCategory, parse_notam
    n = parse_notam("A0001/26 NOTAMN A) XAAA B) 2612161330 C) 2612181330 E) NAV ILS RWY 22L IM U/S")
    assert n.category == NotamCategory.APPROACH_AID and n.runways == ["22L"]
    assert parse_notam("A0002/26 NOTAMN A) XAAA B) 2612161330 C) 2612181330 E) NAV ILS RWY 22L U/S").category \
        == NotamCategory.ILS_OUTAGE


def test_taxiway_closure_naming_runways_does_not_close_the_runways():
    # 'TWY E BTN APCH END RWY 22R AND APCH END RWY 22L CLSD': the taxiway is closed, not 22L / 22R (2026-12-25)
    from cleartogo.parsers.notam import NotamCategory, parse_notam
    for e in ("TWY E BTN APCH END RWY 22R AND APCH END RWY 22L CLSD",
              "TWY FB BTN RWY 04L/22R AND RWY 04R/22L, TWY Y BTN TWY E AND RWY 13L/31R CLSD"):
        n = parse_notam(f"A0001/26 NOTAMN A) XAAA B) 2612161407 C) 2612161530 E) {e}")
        assert n.category == NotamCategory.TAXIWAY and n.runways == [], e
    n = parse_notam("A0002/26 NOTAMN A) XAAA B) 2612161407 C) 2612161530 E) RWY 04L/22R CLSD")
    assert n.category == NotamCategory.RUNWAY_CLOSURE and n.runways == ["04L", "22R"]


def test_copter_and_departure_procedures_operator_decision():
    # operator 2026-12-25 (OPR-NOTAM-002): COPTER procedures not relevant; SID / ODP only at the departure airport
    from cleartogo.engine.notam_analysis import operator_not_relevant
    from cleartogo.parsers.notam import parse_notam
    from cleartogo.rules.library import default_rules
    cfg = next(r for r in default_rules() if r.rule_id == "OPR-NOTAM-002").parameters

    def n(e):
        return parse_notam(f"A0001/26 NOTAMN A) XAAA B) 2612010000 C) 2712312359 E) {e}")
    copter = n("XAA IAP XRAY INTL. COPTER RNAV (GPS) 027, ORIG-C... LNAV MDA 680/HAS 647.")
    sid = n("SID XRAY INTL. XRAY FIVE DEPARTURE... NOTE: COATE DEPARTURES NA.")
    odp = n("ODP XRAY INTL. TAKEOFF MINIMUMS AND (OBSTACLE) DEPARTURE PROCEDURES AMDT 9A... ADD...")
    iap = n("IAP XRAY INTL. ILS OR LOC RWY 13L, AMDT 18D... S-ILS 13L DA 278/HAT 265 ALL CATS.")
    dest, dep = dict(cfg, airport_role="DESTINATION"), dict(cfg, airport_role="DEPARTURE")
    assert operator_not_relevant(copter, dest).startswith("helicopter")
    assert operator_not_relevant(sid, dest).startswith("departure procedure")
    assert operator_not_relevant(odp, dest).startswith("departure procedure")
    assert operator_not_relevant(sid, dep) == "" and operator_not_relevant(odp, dep) == ""   # at departure: review
    assert operator_not_relevant(iap, dest) == ""                                            # approaches stay
