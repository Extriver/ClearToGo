"""Landing-minima layer: OM-A lowest non-precision minima (10.1.5.2.3) and equipment penalties from NOTAMs.

CAT I: the chart minima - OM-A 10.1.5.2.4 is not used (operator 2026-12-16: irrelevant, removed completely).

All approaches / minima are FICTIONAL test values (not operational data).
"""

from datetime import timedelta

from cleartogo.core.enums import AirportRole, CheckCategory, Status
from cleartogo.core.models import Approach
from cleartogo.engine.landing_minima import compute_landing_minima
from cleartogo.rules import RuleSet, default_rules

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


def test_cat1_uses_the_chart_minima():
    # operator 2026-12-16: OM-A 10.1.5.2.4 (facility table, note 4, penalties) removed completely
    for a, want in ((cat1(200, 550, "BASIC"), (200, 550)), (cat1(260, 550, "FULL"), (260, 550)),
                    (cat1(180, 500, "FULL"), (180, 500)), (cat1(250, 700, "", kind="VIS"), (250, 700))):
        r = lm(a)
        assert (r.approach.minimum_height_ft, r.approach.minimum_visibility_m) == want
        assert r.status == Status.VALID and not any(s.layer == "OM-A FLOOR" for s in r.steps)
    assert lm(cat1(), cat="").status == Status.VALID  # no OM-A table -> the aircraft category is not needed


def test_unknown_lighting_class_assumes_full_facilities():
    # operator 2026-11-18 (OPR-LGT-001): lights present and serviceable unless a NOTAM says otherwise
    r = lm(npa("RNP", 400, 900, ""))
    assert r.approach.minimum_visibility_m == 900 and any("full facilities" in s.text for s in r.steps)


def test_missing_aircraft_category_is_unknown():
    r = lm(npa(), cat="")
    assert r.status == Status.UNKNOWN and "category not recorded" in r.reasons[0]


# ------------------------------------------------------------------ equipment penalties

def test_npa_penalties():
    assert lm(npa("LOC", 500, 1000, "FULL"), {"ALS": "out"}).approach.minimum_visibility_m == 1800  # note 2
    assert lm(npa("NDB", 500, 1200, "FULL"), {"ALS": "out"}).approach.minimum_visibility_m == 1600  # note 1
    r = lm(npa("VOR", 500, 1000, "FULL"), {"HIRL": "out", "REIL": "out"})
    assert r.approach.minimum_visibility_m == 1400 and r.status == Status.VALID  # HIRL or REIL: one +400 (note 3)
    r = lm(npa("NDB", 500, 1200, "FULL"), {"HIRL": "out"})
    assert r.status == Status.CONDITIONAL and "no OM-A penalty listed" in r.reasons[0]  # not listed -> review


def test_cat1_outage_flagged_no_penalty():
    # operator 2026-12-16: no OM-A 10.1.5.2.4 penalty - the outage is flagged for review (chart minima for it)
    for out in ({"ALS": "out"}, {"RVR": "out"}, {"HIRL": "out", "RVR": "out"}, {"RCL": "possible"}):
        r = lm(cat1(200, 550, "FULL"), out)
        assert (r.approach.minimum_height_ft, r.approach.minimum_visibility_m) == (200, 550)
        assert r.status == Status.CONDITIONAL and "no OM-A penalty" in r.reasons[0]
        assert not any(s.layer == "EQUIPMENT" for s in r.steps)


def test_notam_on_cat1_flags_review_end_to_end():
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
    assert calc["landing"][:2] == [200, 550]
    assert any(s["layer"] == "REVIEW" and "no OM-A penalty" in s["text"] for s in calc["steps"])
    assert chk(fa, "DEST", CheckCategory.APPROACH, AirportRole.DESTINATION).status == Status.CONDITIONAL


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
    from cleartogo.reports.html_report import render_html
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", vis_kind="RVR", approach_lighting="BASIC")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    html = render_html(run(airports, data))
    assert "Minima calculation" in html and "PLANNING" in html and "OMA-10.1.5.2.4" not in html


def test_notam_that_causes_a_penalty_is_marked():
    """Operator 2026-11-18: a NOTAM that caused a minima penalty is marked on the NOTAM itself (FICTIONAL NOTAM).
    Non-precision approach (OM-A 10.1.5.2.3 penalties; CAT I has none since 2026-12-16)."""
    from cleartogo.reports.html_report import minima_summary, notam_section
    from cleartogo.palette import resolve
    t0 = NOW - timedelta(days=1)
    notam = (f"A1234/26 NOTAMN\nQ) LLLL/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} C) PERM\n"
             "E) RWY 27 ALS U/S")
    airports, data = base(DEST=ap("DEST", apps=[npa("VOR", 500, 1000, "FULL")]))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 SCT030"), notam)
    dest = next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)
    pens = dest.flags.get("notam_penalties") or {}
    assert "A1234/26" in pens and pens["A1234/26"][0]["eq"] == "ALS"
    html = resolve(notam_section(dest))
    assert "PENALTY" in html and "Penalty applied: ALS inoperative" in html and "VOR 27" in html
    assert "NOTAM A1234/26" in minima_summary(dest)


def test_calculation_always_states_notam_penalty_step():
    from datetime import timedelta
    from cleartogo.reports.html_report import minima_summary as _minima_section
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
    assert "ALS inoperative" in html and "no OM-A penalty" in html and "none - no equipment outage" not in html



def test_penalty_on_one_runway_uses_another_runway_when_wind_allows():
    """Non-precision approaches (OM-A 10.1.5.2.3 ALS penalty: VOR + 500 m, note 1/2)."""
    from cleartogo.core.models import Runway
    from cleartogo.reports.html_report import minima_summary
    rwys = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL"),
            Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL")]
    apps = [Approach("09", "VOR", "VOR 09", 500, 1000, [], False, "NPA", vis_kind="VIS", approach_lighting="FULL"),
            Approach("27", "VOR", "VOR 27", 500, 1000, [], False, "NPA", vis_kind="VIS", approach_lighting="FULL")]
    t0 = NOW - timedelta(days=1)
    notam = (f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} "
             f"C) {NOW + timedelta(days=3):%y%m%d%H%M}\nE) ALS RWY 27 U/S")

    def dest_for(wind):
        airports, data = base(DEST=ap("DEST", rwys=rwys, apps=[Approach(**a.__dict__) for a in apps]))
        data["DEST"] = (data["DEST"][0], taf("DEST", f"{wind} 9999 SCT030"), notam)
        return next(a for a in run(airports, data).airports if a.icao == "DEST" and a.role == AirportRole.DESTINATION)

    d = dest_for("00000KT")
    assert d.flags["planning_min"]["approaches"] == ["VOR 09"]
    html = minima_summary(d)
    assert "Not used: VOR 27" in html and "ALS inoperative" in html and "VOR 09 used instead" in html
    d = dest_for("27025KT")
    assert d.flags["planning_min"]["approaches"] == ["VOR 27"]
    assert d.flags["planning_min"]["vis_m"] > 1000
