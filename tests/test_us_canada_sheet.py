"""USA / Canada airports calculated per the operator's differences sheet (rule OPR-USCAN-001, operator 2026-12-16).

The sheet rule here is a TEST rule (values chosen for the tests); the engine reads every value from the rule. Without
the rule (an older OM-A pack) the OM-A calculation is used unchanged."""

from __future__ import annotations

from datetime import timedelta

import pytest

from cleartogo.core.enums import AirportRole, CheckCategory, Status
from cleartogo.core.models import AircraftType, AirportDataInput, Approach, Flight
from cleartogo.engine import region_rules
from cleartogo.engine.flight_engine import assess_flight
from cleartogo.rules import Rule, RuleSet, default_rules
from cleartogo.core.enums import RuleSourceType as Src

from test_oma_rules import AC, ETA, ETD, NOW, ap, base, metar, taf

SHEET = {
    "USA": {"cat_c_max_vref_kt": 140, "takeoff_min_rvr_ft": 600, "cat1": {"vis_sm": 0.5, "rvr_ft": 1800},
            "cat2_rvr_ft": 1200, "cat3_rvr_ft": 700, "cat23_max_crosswind_kt": 15,
            "alternate": {"two_navaids": {"add_ft": 200, "add_sm": 0.5}, "one_navaid": {"add_ft": 400, "add_sm": 1},
                          "cat3": {"add_ft": 200, "add_sm": 0.5}, "cat2": {"add_ft": 300, "add_sm": 0.75}},
            "gusts_always": True, "rff_no_reductions": True,
            "inexperienced_vis": {"add_sm": 0.5, "min_sm": 1, "add_rvr_ft": 2400, "min_rvr_ft": 5000},
            "notes": ["Slot: test note."]},
    "CANADA": {"cat_c_max_vref_kt": 140, "takeoff_min_rvr_ft": 600, "lvto_inexperienced_captain": False,
               "cat1": {"vis_sm": 0.5, "rvr_ft": 1800}, "cat23_max_crosswind_kt": 20,
               "alternate": {"two_precision": {"add_ft": 200, "add_sm": 0.5, "min_ft": 400, "min_sm": 1},
                             "one_precision": {"add_ft": 300, "add_sm": 1, "min_ft": 600, "min_sm": 2},
                             "npa_only": {"add_ft": 300, "add_sm": 1, "min_ft": 800, "min_sm": 2}},
               "gusts_always": True, "rff_no_reductions": False},
}


def rules(sheet=True) -> RuleSet:
    out = [r for r in default_rules() if r.rule_id not in ("OPR-MGR-001", region_rules.R_USCAN)]
    if sheet:
        out.append(Rule(region_rules.R_USCAN, "TEST sheet", "test", Src.DISPATCHER, "Weather", parameters=SHEET))
    return RuleSet(out)


def run(airports, data, aircraft="A320", sheet=True, alternates=("ALT1",), **fk):
    fk.setdefault("commander_category", "EXPERIENCED")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", list(alternates), registration="4X-ABF", aircraft_type=aircraft,
                etd=ETD, eta=ETA, alternate_times_min={a: 30 for a in alternates}, **fk)
    ac = AC[aircraft]
    if ac.max_tailwind_kt is None:
        ac = AircraftType(**{**ac.__dict__, "max_tailwind_kt": 10})
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=NOW)
              for k, (m, t, n) in data.items()}
    lookup = {a.icao: a for a in airports}
    return assess_flight(fl, lookup.get, ac, inputs, rules(sheet), now=NOW)


def _a(fa, icao, role=None):
    return next(a for a in fa.airports if a.icao == icao and (role is None or a.role == role))


def _steps(a, label):
    return next(c for c in a.flags["minima_calc"] if c["approach"] == label)["steps"]


ILS_VIS = Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I", vis_kind="VIS", vis_text="800 m")


def _dest(country, apps=None, body="27008KT 9999 BKN030", notam="NIL", **kw):
    apps = [Approach(**a.__dict__) for a in (apps or [ILS_VIS])]
    airports, data = base(DEST=ap("DEST", country=country, apps=apps, **kw))
    data["DEST"] = (data["DEST"][0], taf("DEST", body), notam)
    return airports, data


# ------------------------------------------------------------------ CAT I (OM-A 10.1.5.2.4 not used)

def test_us_cat1_uses_sheet_not_oma_facility_table():
    fa = run(*_dest("USA"), vref_kt=130)
    steps = _steps(_a(fa, "DEST"), "ILS 27")
    refs = {s["ref"] for s in steps}
    assert "OMA-10.1.5.2.4-01" not in refs and region_rules.R_USCAN in refs
    assert any("raised 800 -> 805" in s["text"] for s in steps), steps  # 1/2 SM
    # same airport outside the USA / Canada: the chart minima (OM-A 10.1.5.2.4 not used anywhere, 2026-12-16)
    fa = run(*_dest("Testland"))
    st = _steps(_a(fa, "DEST"), "ILS 27")
    assert not any(s["layer"] == "OM-A FLOOR" for s in st) and _a(fa, "DEST").flags["minima_calc"][0]["landing"][1] == 800


def test_us_cat1_rvr_floor_1800_ft():
    rvr = Approach("27", "ILS", "ILS 27", 200, 500, [], True, "CAT I", vis_kind="RVR", vis_text="RVR 500 m")
    fa = run(*_dest("USA", apps=[rvr]), vref_kt=130)
    a = _a(fa, "DEST")
    assert any("raised 500 -> 549" in s["text"] for s in _steps(a, "ILS 27"))


def test_us_cat1_equipment_outage_flagged_not_penalised():
    t0 = NOW - timedelta(days=1)
    notam = (f"A0001/26 NOTAMN\nA) DEST B) {t0:%y%m%d%H%M} C) {NOW + timedelta(days=3):%y%m%d%H%M}\n"
             "E) RWY 27 APPROACH LIGHTING SYSTEM U/S")
    fa = run(*_dest("USA", notam=notam), vref_kt=130)
    steps = _steps(_a(fa, "DEST"), "ILS 27")
    assert not any(s["layer"] == "EQUIPMENT" for s in steps)
    assert any("no OM-A penalty" in s["text"] for s in steps if s["layer"] == "REVIEW")


def test_without_sheet_rule_the_oma_calculation_is_kept():
    fa = run(*_dest("USA"), sheet=False)
    a = _a(fa, "DEST")
    assert region_rules.R_USCAN not in {s["ref"] for s in _steps(a, "ILS 27")}
    rem = a.check(CheckCategory.REMINDER)
    assert region_rules.R_USCAN not in rem.rule_refs


# ------------------------------------------------------------------ approach category (Vref)

def test_approach_category_from_vref():
    rs = rules()
    assert region_rules.approach_category("C", "USA", 140, rs)[0] == "C"
    assert region_rules.approach_category("C", "CANADA", 141, rs)[0] == "D"
    cat, note = region_rules.approach_category("C", "USA", None, rs)
    assert cat == "C" and "Vref not entered" in note
    assert region_rules.approach_category("C", "", 160, rs) == ("C", "")  # other countries: unchanged
    assert region_rules.approach_category("C", "USA", 160, rules(False)) == ("C", "")  # no sheet: unchanged


def test_missing_vref_is_an_item_to_check_at_us_airports():
    fa = run(*_dest("USA"))
    rem = _a(fa, "DEST").check(CheckCategory.REMINDER)
    assert rem.status == Status.CONDITIONAL and any("Vref not entered" in x for x in rem.reasons)
    assert any("Slot: test note." in x for x in rem.details)
    fa = run(*_dest("USA"), vref_kt=150)
    a = _a(fa, "DEST")
    assert a.flags["approach_category"]["category"] == "D"
    assert a.check(CheckCategory.REMINDER).status == Status.VALID


# ------------------------------------------------------------------ gusts / take-off / RFF / inexperienced

def test_gusts_always_apply_at_us_destination():
    # 36030G45KT on RWY 09/27: crosswind 30 kt mean, 45 kt gust; A320 limit (dry) above 30 and below 45
    fa = run(*_dest("USA", body="36030G45KT 9999 BKN030"), vref_kt=130)
    us = _a(fa, "DEST").check(CheckCategory.WIND)
    fa = run(*_dest("Testland", body="36030G45KT 9999 BKN030"))
    other = _a(fa, "DEST").check(CheckCategory.WIND)
    assert region_rules.R_USCAN in us.rule_refs and region_rules.R_USCAN not in other.rule_refs
    assert us.status == Status.INVALID, us.reasons
    # Q35 (operator 2026-12-26): elsewhere the destination gust is shown and is a CHECK item, never a NO-GO
    assert other.status == Status.CONDITIONAL, other.details
    assert any("with gusts XW" in d and "may be disregarded at destination" in d for d in other.details)


def test_destination_gusts_within_limits_are_shown_but_ok():
    fa = run(*_dest("Testland", body="36010G20KT 9999 BKN030"))
    w = _a(fa, "DEST").check(CheckCategory.WIND)
    assert w.status == Status.VALID, w.details
    assert any("with gusts XW 20" in d for d in w.details), w.details


def test_us_takeoff_minimum_600_ft():
    airports, data = base(DEPA=ap("DEPA", country="USA"))
    data["DEPA"] = (metar("DEPA", "27008KT 0180 FG OVC001 15/05 Q1015"),
                    taf("DEPA", "27008KT 0180 FG OVC001"), "NIL")
    to = _a(run(airports, data, vref_kt=130), "DEPA").check(CheckCategory.TAKEOFF_MINIMA)
    assert any("600 ft = 183 m" in d for d in to.details), to.details
    assert to.status == Status.INVALID  # 180 m below 183 m


def test_canada_no_lvo_takeoff_for_inexperienced_captain():
    airports, data = base(DEPA=ap("DEPA", country="Canada"))
    data["DEPA"] = (metar("DEPA", "27008KT 0300 FG OVC001 15/05 Q1015"), taf("DEPA", "27008KT 0300 FG OVC001"), "NIL")
    to = _a(run(airports, data, commander_category="INEXPERIENCED", vref_kt=130), "DEPA").check(
        CheckCategory.TAKEOFF_MINIMA)
    assert any("no LVO take-off for an inexperienced captain" in d for d in to.details), to.details
    assert to.status == Status.INVALID


def test_us_rff_no_reductions():
    # A320 needs category 6; one below at the destination is normally accepted with coordination (CONDITIONAL)
    fa = run(*_dest("USA", rff=5), vref_kt=130)
    assert _a(fa, "DEST").check(CheckCategory.RFF).status == Status.INVALID
    fa = run(*_dest("Canada", rff=5), vref_kt=130)  # Canada: as Europe
    assert _a(fa, "DEST").check(CheckCategory.RFF).status == Status.CONDITIONAL


def test_inexperienced_captain_us_destination_visibility():
    # ILS 27 200 ft / 1/2 SM (805 m): higher of 805 + 805 (1/2 SM) and 1609 (1 SM) = 1610 m
    fa = run(*_dest("USA", body="27008KT 1600 BKN030"), commander_category="INEXPERIENCED", vref_kt=130)
    pm = _a(fa, "DEST").flags["planning_min"]
    assert pm["vis_m"] == 1610, pm


# ------------------------------------------------------------------ alternates

def test_canada_two_precision_uses_the_lower_minima():
    from cleartogo.core.models import Runway
    r4 = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", ""), Runway("27", 270, 3000, 45, 3000, 3000, 3000,
                                                                            3000, "", ""),
          Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000, "", ""), Runway("36", 360, 3000, 45, 3000, 3000, 3000,
                                                                              3000, "", "")]
    hi = Approach("27", "ILS", "ILS 27", 300, 1207, [], True, "CAT I", vis_kind="VIS", vis_text="3/4 SM")
    lo = Approach("36", "ILS", "ILS 36", 200, 805, [], True, "CAT I", vis_kind="VIS", vis_text="1/2 SM")
    airports, data = base(ALT1=ap("ALT1", country="Canada", rwys=r4, apps=[hi, lo]))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "36008KT 1SM BKN004"), "NIL")
    a = _a(run(airports, data, vref_kt=130), "ALT1")
    pm = a.flags["planning_min"]
    assert (pm["ceiling_ft"], pm["vis_m"]) == (400, 1609) and "sheet" in pm["table"], pm
    assert a.check(CheckCategory.WEATHER).status == Status.VALID
    # without the sheet: the OM-A procedure (higher of the two, example 4) -> 500 ft / 1 1/4 SM, 1 SM fails
    a = _a(run(airports, data, sheet=False), "ALT1")
    assert a.check(CheckCategory.WEATHER).status == Status.INVALID


def test_us_one_navaid_adds_one_statute_mile():
    airports, data = base(ALT1=ap("ALT1", country="USA", apps=[Approach(**ILS_VIS.__dict__)]))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "27008KT 1 1/2SM BKN006"), "NIL")
    a = _a(run(airports, data, vref_kt=130), "ALT1", AirportRole.DESTINATION_ALTERNATE)
    pm = a.flags["planning_min"]
    assert (pm["ceiling_ft"], pm["vis_m"]) == (600, 805 + 1609), pm
    assert a.check(CheckCategory.WEATHER).status == Status.VALID


@pytest.fixture(scope="module")
def qapp():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_sheet_link_opens_the_rule_text(qapp, tmp_path, monkeypatch):
    """Operator 2026-12-16: the [operator sheet] link has no OM-A page - it opens the rule as recorded instead of
    'no OM-A page recorded'."""
    from cleartogo.ui import oma_page_dialog as d
    from cleartogo.ui.services import Services
    told = []
    monkeypatch.setattr(d.QMessageBox, "information", lambda *a, **k: told.append(a))
    services = Services(tmp_path / "s.db")
    dlg = d.open_rule_source(None, services.repo, region_rules.R_USCAN)
    assert dlg is not None and not told
    html = d.rule_text_html(services.repo.load_ruleset().get(region_rules.R_USCAN))
    assert region_rules.R_USCAN in html and "Main differences" in html
    dlg.close()


def test_calculation_says_when_the_sheet_is_not_loaded():
    """Operator 2026-12-19: a computer without the sheet rule (old OM-A pack) must say so on USA / Canada airports,
    never silently calculate without the penalties."""
    import re
    from cleartogo.reports.html_report import minima_summary
    for sheet, shown in ((False, True), (True, False)):
        fa = run(*_dest("Canada"), sheet=sheet, vref_kt=130)
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", minima_summary(_a(fa, "DEST"))))
        assert ("is NOT in the OM-A rules on this computer" in t) is shown, t
    fa = run(*_dest("Testland"), sheet=False)
    assert "OPR-USCAN-001" not in minima_summary(_a(fa, "DEST"))
