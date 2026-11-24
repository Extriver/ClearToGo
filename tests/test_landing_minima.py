"""Landing-minima layer: OM-A lowest minima (10.1.5.2.3 / 10.1.5.2.4) and equipment penalties from NOTAMs.

All approaches / minima are FICTIONAL test values (not operational data).
"""

from datetime import timedelta

from dispatch_assistant.core.enums import AirportRole, CheckCategory, Status
from dispatch_assistant.core.models import Approach
from dispatch_assistant.engine.landing_minima import compute_landing_minima
from dispatch_assistant.rules import RuleSet, default_rules

from test_oma_rules import NOW, ap, base, chk, run, taf

RULES = RuleSet([r for r in default_rules() if r.rule_id != "OPR-MGR-001"])


def lm(ap_, outages=None, cat="C"):
    return compute_landing_minima(ap_, cat, outages or {}, RULES)


def npa(t="VOR", h=250, v=600, cls="FULL", kind="VIS", **kw):
    return Approach("27", t, f"{t} 27", h, v, [], False, "NPA", vis_kind=kind, approach_lighting=cls, **kw)


def cat1(h=200, v=550, cls="FULL", kind="RVR"):
    return Approach("27", "ILS", "ILS 27", h, v, [], True, "CAT I", vis_kind=kind, approach_lighting=cls)


# ------------------------------------------------------------------ OM-A lowest minima (higher of published / OM-A)

def test_npa_floors_navaid_and_facility_class():
    r = lm(npa("VOR", 250, 600, "FULL"))
    # VOR lowest MDH 300, class FULL cat C 320 ft / 800 m
    assert (r.approach.minimum_height_ft, r.approach.minimum_visibility_m) == (320, 800)
    assert any("lowest MDH for VOR" in s.text for s in r.steps) and all(s.ref for s in r.steps if s.layer == "OM-A FLOOR")
    r = lm(npa("NDB", 500, 900, "FULL"))
    assert r.approach.minimum_visibility_m == 1200  # NDB lowest 1200 m (note 4)
    r = lm(npa("LOC", 500, 900, "FULL", faf_mm=True))
    assert r.approach.minimum_visibility_m == 1200  # LOC with FAF + MM (note 5)
    r = lm(npa("RNP", 500, 1000, "BASIC"))
    assert (r.approach.minimum_height_ft, r.approach.minimum_visibility_m) == (500, 1600)  # basic 400 ft / 1600 m
    assert lm(npa("VOR", 500, 2000, "FULL")).approach.minimum_visibility_m == 2000  # published higher -> kept


def test_cat1_floors_by_class_and_note4():
    assert lm(cat1(200, 550, "FULL")).approach.minimum_visibility_m == 550
    assert lm(cat1(200, 550, "INTERMEDIATE")).approach.minimum_visibility_m == 800
    assert lm(cat1(200, 550, "BASIC")).approach.minimum_visibility_m == 1200
    # DH 260 = one complete 50 ft step -> RVR floor 550 + 135 = 685
    assert lm(cat1(260, 550, "FULL")).approach.minimum_visibility_m == 685
    # visibility minimum uses the visibility row (800 + 200 per 50 ft)
    assert lm(cat1(250, 700, "FULL", kind="VIS")).approach.minimum_visibility_m == 1000
    assert lm(cat1(180, 550, "FULL")).approach.minimum_height_ft == 200  # DH not below 200 ft


def test_unknown_lighting_class_assumes_full_facilities():
    # operator 2026-11-18 (OPR-LGT-001): lights present and serviceable unless a NOTAM says otherwise
    r = lm(cat1(200, 550, ""))
    assert r.approach.minimum_visibility_m == 550 and any("full facilities" in s.text for s in r.steps)
    assert lm(npa("RNP", 400, 900, "")).approach.minimum_visibility_m == 900  # full: 320 ft / 800 m floor


def test_missing_aircraft_category_is_unknown():
    r = lm(cat1(), cat="")
    assert r.status == Status.UNKNOWN and "category not recorded" in r.reasons[0]


# ------------------------------------------------------------------ equipment penalties

def test_npa_penalties():
    assert lm(npa("LOC", 500, 1000, "FULL"), {"ALS": "out"}).approach.minimum_visibility_m == 1800  # note 2
    assert lm(npa("NDB", 500, 1200, "FULL"), {"ALS": "out"}).approach.minimum_visibility_m == 1600  # note 1
    r = lm(npa("VOR", 500, 1000, "FULL"), {"HIRL": "out", "REIL": "out"})
    assert r.approach.minimum_visibility_m == 1400 and r.status == Status.VALID  # HIRL or REIL: one +400 (note 3)
    r = lm(npa("NDB", 500, 1200, "FULL"), {"HIRL": "out"})
    assert r.status == Status.CONDITIONAL and "no OM-A penalty listed" in r.reasons[0]  # not listed -> review


def test_cat1_penalties_full_amount_and_review_flags():
    r = lm(cat1(200, 550, "FULL"), {"ALS": "out"})
    # note 6: +50 ft HAT and +1200 m (full amount); note 4 interaction flagged, not added
    assert (r.approach.minimum_height_ft, r.approach.minimum_visibility_m) == (250, 1750)
    assert r.status == Status.CONDITIONAL and any("note 4" in x for x in r.reasons)
    r = lm(cat1(200, 550, "FULL"), {"RVR": "out"})
    assert r.approach.minimum_visibility_m == 1350 and r.status == Status.VALID  # note 8
    r = lm(cat1(200, 550, "FULL"), {"HIRL": "out", "RVR": "out"})
    assert r.approach.minimum_visibility_m == 550 + 800 + 800
    assert any("Several equipment penalties" in x for x in r.reasons)
    r = lm(cat1(200, 550, "FULL"), {"RCL": "possible"})
    assert r.approach.minimum_visibility_m == 1350 and any("possibly in force" in x for x in r.reasons)


def test_notam_triggers_penalty_end_to_end():
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="FULL",
                     lighting_class="HI")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    t0 = NOW - timedelta(days=1)
    notam = (f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} C) "
             f"{NOW + timedelta(days=3):%y%m%d%H%M}\nE) ALS RWY 27 U/S")
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 1300 BR BKN010"), notam)
    fa = run(airports, data)
    dest = next(a for a in fa.airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)
    calc = dest.flags["minima_calc"][0]
    assert any(s["layer"] == "EQUIPMENT" and "ALS inoperative" in s["text"] for s in calc["steps"])
    assert calc["landing"][:2] == [250, 1750]
    # ALS out: the 10.1.5.2.8 'HI approach + runway lighting' row is not 'in operation' (p.341) -> other lighting,
    # factor 1.0 (operator 2026-11-21, Q33). TAF 1300 m = RVR 1300 < 1750 -> below; 1800 m meets it.
    # (Before the audit this test expected x 1.5 with the approach lights out.)
    assert chk(fa, "DEST", CheckCategory.WEATHER, AirportRole.DESTINATION).status == Status.INVALID
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 1800 BR BKN010"), notam)
    fa = run(airports, data)
    assert chk(fa, "DEST", CheckCategory.WEATHER, AirportRole.DESTINATION).status in (Status.VALID,
                                                                                      Status.CONDITIONAL)
    assert chk(fa, "DEST", CheckCategory.APPROACH, AirportRole.DESTINATION).status == Status.CONDITIONAL  # review
    # without the NOTAM, landing minimum stays at the published value
    data["DEST"] = (data["DEST"][0], data["DEST"][1], "NIL")
    dest = next(a for a in run(airports, data).airports if a.icao == "DEST")
    assert dest.flags["minima_calc"][0]["landing"][:2] == [200, 550]


def test_inexperienced_captain_no_conversion():
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="FULL",
                     lighting_class="HI")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 1400 BR BKN010"), "NIL")
    # experienced: RVR requirement, TAF visibility converted
    w = chk(run(airports, data), "DEST", CheckCategory.WEATHER, AirportRole.DESTINATION)
    assert any("OM-A 10.1.5.2.8" in d for d in w.details + w.reasons)
    # inexperienced: visibility max(550 + 750, 1500) = 1500 m compared as VISIBILITY -> 1400 m fails
    w = chk(run(airports, data, commander_category="INEXPERIENCED"), "DEST", CheckCategory.WEATHER,
            AirportRole.DESTINATION)
    assert w.status == Status.INVALID
    assert any("no VIS/RVR conversion" in d for d in w.details)


def test_report_shows_calculation():
    from dispatch_assistant.reports.html_report import render_html
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="BASIC")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    html = render_html(run(airports, data))
    assert "Minima calculation" in html and "OMA-10.1.5.2.4-01" in html and "PLANNING" in html


def test_notam_that_causes_a_penalty_is_marked():
    """Operator 2026-11-18: a NOTAM that caused a minima penalty is marked on the NOTAM itself (FICTIONAL NOTAM)."""
    from test_oma_rules import base, run
    from dispatch_assistant.core.enums import AirportRole
    from dispatch_assistant.reports.html_report import minima_summary, notam_section
    from dispatch_assistant.palette import resolve
    notam = ("A1234/26 NOTAMN\nQ) LLLL/QLAAS/IV/NBO/A/000/999/\nA) ALT1 B) 2601010000 C) PERM\n"
             "E) RWY 27 ALS U/S")
    airports, data = base()
    data["ALT1"] = (data["ALT1"][0], data["ALT1"][1], notam)
    fa = run(airports, data)
    alt = next(a for a in fa.airports if a.role == AirportRole.DESTINATION_ALTERNATE)
    pens = alt.flags.get("notam_penalties") or {}
    assert "A1234/26" in pens and pens["A1234/26"][0]["eq"] == "ALS"
    html = resolve(notam_section(alt))
    assert "PENALTY" in html and "Penalty applied: ALS inoperative" in html and "ILS 27" in html
    summary = minima_summary(alt)
    assert "(approach used for the minima)" in html and "NOTAM A1234/26" in summary
    assert "uses the RNP 27 minima" in summary and "+-" not in summary  # CAAI CAT I row: non-precision minima


def test_calculation_always_states_notam_penalty_step():
    from datetime import timedelta
    from dispatch_assistant.reports.html_report import minima_summary as _minima_section
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="FULL")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 SCT030"), "NIL")
    dest = next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)
    assert "none - no equipment outage in the NOTAMs" in _minima_section(dest)
    data["DEST"] = (data["DEST"][0], data["DEST"][1], "")  # no NOTAMs pasted
    dest = next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)
    assert "not checked - NOTAMs not provided" in _minima_section(dest)
    t0 = NOW - timedelta(days=1)
    data["DEST"] = (data["DEST"][0], data["DEST"][1],
                    f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} "
                    f"C) {NOW + timedelta(days=3):%y%m%d%H%M}\nE) ALS RWY 27 U/S")
    dest = next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)
    html = _minima_section(dest)
    assert "ALS inoperative" in html and "none - no equipment outage" not in html



def test_penalty_on_one_runway_uses_another_runway_when_wind_allows():
    from datetime import timedelta
    from dispatch_assistant.core.models import Runway
    from dispatch_assistant.reports.html_report import minima_summary
    rwys = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL"),
            Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL")]
    apps = [Approach("09", "ILS", "ILS 09", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="FULL"),
            Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="FULL")]
    t0 = NOW - timedelta(days=1)
    notam = (f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} "
             f"C) {NOW + timedelta(days=3):%y%m%d%H%M}\nE) ALS RWY 27 U/S")

    def dest_for(wind):
        airports, data = base(DEST=ap("DEST", rwys=rwys, apps=[Approach(**a.__dict__) for a in apps]))
        data["DEST"] = (data["DEST"][0], taf("DEST", f"{wind} 9999 SCT030"), notam)
        return next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)

    # calm: RWY 09 has no penalty -> lower minimum -> used; RWY 27 shown as not used because of the ALS penalty
    d = dest_for("00000KT")
    assert d.flags["planning_min"]["approaches"] == ["ILS 09"]
    html = minima_summary(d)
    assert "Not used: ILS 27" in html and "ALS inoperative" in html and "ILS 09 used instead" in html
    # strong westerly: RWY 09 tailwind exceeds the limit -> RWY 27 used, with the penalty applied
    d = dest_for("27025KT")
    assert d.flags["planning_min"]["approaches"] == ["ILS 27"]
    assert d.flags["planning_min"]["vis_m"] == 550 + 1200 and d.flags["planning_min"]["ceiling_ft"] in (0, 250)
