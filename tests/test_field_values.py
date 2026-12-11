"""Every value of a rules file is used as the airline wrote it (complex-airline test 2026-12-11).

Found by changing each value of a complex fictional airline's rules file in turn: several values were never applied,
or the message showed the original operator's number instead of the airline's:
  - fuel policy texts said 5 % / 5 min / 15 min / 30 min whatever the rules held; an empty value crashed the check;
  - the CAT II / CAT IIIA minima approved in the Operations Specifications were not applied (published used);
  - the FCOM autoland headwind limit was not applied;
  - RFF, inexperienced-captain, isolated-destination and EDTO-fuel texts showed fixed numbers.
"""

import copy
from datetime import timedelta

from cleartogo.core.enums import CheckCategory, Status
from cleartogo.core.models import Approach
from cleartogo.engine import assess_flight
from cleartogo.engine.landing_minima import compute_landing_minima
from cleartogo.rules.rule import RuleSet
from test_oma_rules import AC, ETA, ETD, NOW, OK_FUEL, ap, base, chk, metar, rules_for_tests, taf

from cleartogo.core.models import AirportDataInput, Flight


def _rules(**changes):
    """Test rules with some parameters replaced: {rule_id: {key: value}} (a value None = empty in the file)."""
    out = []
    for r in rules_for_tests().all():
        if r.rule_id in changes:
            r = copy.copy(r)
            r.parameters = {**copy.deepcopy(r.parameters), **changes[r.rule_id]}
        out.append(r)
    return RuleSet(out)


def _run(airports, data, rules, aircraft="A320", alternates=("ALT1",), **fk):
    fk.setdefault("commander_category", "EXPERIENCED")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", list(alternates), registration=fk.pop("reg", "4X-ABF"),
                aircraft_type=aircraft, etd=ETD, eta=ETA, alternate_times_min={a: 30 for a in alternates}, **fk)
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=NOW)
              for k, (m, t, n) in data.items()}
    lookup = {a.icao: a for a in airports}
    return assess_flight(fl, lookup.get, AC[aircraft], inputs, rules, now=NOW)


def _fuel(fa):
    return next(c for c in fa.flight_checks if c.category == CheckCategory.FUEL)


FUEL = "OMA-10.1.8.2-01"


def test_fuel_uses_the_airlines_holding_times_and_percentage():
    airports, data = base()
    rules = _rules(**{FUEL: {"contingency_pct": 3, "contingency_min_hold_min": 7, "final_reserve_hold_min": 45}})
    f = _fuel(_run(airports, data, rules, fuel={**OK_FUEL, "final_reserve": 1500, "block": 14700}))
    text = " ".join(f.reasons + f.details)
    assert f.status == Status.INVALID and "below 45 min holding (1800 kg)" in text  # 45 min x 2400 kg/h
    assert "30 min" not in text and "3% of trip" in text
    f = _fuel(_run(airports, data, rules, fuel={**OK_FUEL, "final_reserve": 1800, "block": 15000}))
    assert f.status == Status.VALID, f.reasons


def test_fuel_no_alternate_uses_the_airlines_holding_time():
    airports, data = base()
    fuel = {k: v for k, v in OK_FUEL.items() if k != "alternate"}
    fuel.update(extra=600, block=12500)  # 600 kg = 15 min, not 20 min
    f = _fuel(_run(airports, data, _rules(**{FUEL: {"no_alternate_hold_min": 20}}), alternates=(), fuel=fuel))
    assert f.status == Status.INVALID and any("20 min holding (800 kg)" in x for x in f.reasons)


def test_an_empty_fuel_value_is_unknown_not_a_crash_or_a_guess():
    airports, data = base()
    for key, alts in (("contingency_pct", ("ALT1",)), ("contingency_min_hold_min", ("ALT1",)),
                      ("final_reserve_hold_min", ("ALT1",)), ("no_alternate_hold_min", ())):
        f = _fuel(_run(airports, data, _rules(**{FUEL: {key: None}}), alternates=alts, fuel=dict(OK_FUEL)))
        assert f.status == Status.UNKNOWN and any("not in the OM-A rules" in x for x in f.reasons), (key, f.reasons)


def test_tankering_text_shows_the_airlines_temperatures():
    airports, data = base()
    rules = _rules(**{"OMA-10.1.8.2-02": {"oat_not_recommended_c": 8, "oat_not_permitted_c": 3}})
    f = _fuel(_run(airports, data, rules, fuel=dict(OK_FUEL), fuel_tankering=True))
    assert any("below 8 degC not recommended, below 3 degC not permitted" in x for x in f.reasons)


CAT2 = Approach("27", "ILS", "ILS 27 CAT II", 100, 300, [], True, "CAT II", approach_lighting="FULL", vis_kind="RVR")


def test_cat2_never_below_the_ops_specs_approval():
    rules = _rules(**{"OMA-2.3.1-01": {"A320": {**rules_for_tests().param("OMA-2.3.1-01", "A320"),
                                                "cat2": {"rvr_m": 350, "dh_ft": 120}}}})
    lm = compute_landing_minima(CAT2, "C", {}, rules, "A320")
    assert (lm.approach.minimum_height_ft, lm.approach.minimum_visibility_m) == (120, 350)
    assert any(s.ref == "OMA-2.3.1-01" for s in lm.steps)
    # published higher than the approval: published kept
    lm = compute_landing_minima(replace_minima(CAT2, 150, 400), "C", {}, rules, "A320")
    assert (lm.approach.minimum_height_ft, lm.approach.minimum_visibility_m) == (150, 400)


def test_cat2_approval_missing_is_flagged():
    rules = _rules(**{"OMA-2.3.1-01": {"A320": {**rules_for_tests().param("OMA-2.3.1-01", "A320"),
                                                "cat2": {"rvr_m": None, "dh_ft": 100}}}})
    lm = compute_landing_minima(CAT2, "C", {}, rules, "A320")
    assert lm.status == Status.CONDITIONAL and "approved CAT II minima" in " ".join(lm.reasons)


def replace_minima(a, h, v):
    b = copy.copy(a)
    b.minimum_height_ft, b.minimum_visibility_m = h, v
    return b


def _lowvis(wind):
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", approach_lighting="FULL", vis_kind="RVR"),
            copy.copy(CAT2)]
    airports, data = base(DEST=ap("DEST", apps=apps))
    data["DEST"] = (metar("DEST", f"{wind} 0400 FG VV001 05/05 Q1015"), taf("DEST", f"{wind} 0400 FG VV001"), "NIL")
    return airports, data


def _fcom_autoland(**auto):
    rid = "FCOM-A320-LIM-01"
    cur = rules_for_tests().param(rid, "autoland") or {}
    return {rid: {"autoland": {**cur, **auto}}}


def test_autoland_headwind_limit_is_applied():
    airports, data = _lowvis("27020KT")
    ok = _run(airports, data, _rules(**_fcom_autoland(headwind_kt=30)), crew_cat23_qualified=True)
    over = _run(airports, data, _rules(**_fcom_autoland(headwind_kt=15)), crew_cat23_qualified=True)
    wx_ok, wx_over = chk(ok, "DEST", CheckCategory.WEATHER), chk(over, "DEST", CheckCategory.WEATHER)
    text = " ".join(wx_over.reasons + wx_over.details)
    assert "headwind 20 kt exceeds the autoland headwind limit 15 kt" in text
    assert "headwind" not in " ".join(wx_ok.reasons + wx_ok.details).lower() or wx_ok.status != wx_over.status


def test_an_empty_autoland_limit_means_cat23_is_not_used():
    airports, data = _lowvis("27005KT")
    fa = _run(airports, data, _rules(**_fcom_autoland(crosswind_kt=None)), crew_cat23_qualified=True)
    wx = chk(fa, "DEST", CheckCategory.WEATHER)
    assert "crosswind limit is not in the OM-A / FCOM rules" in " ".join(wx.reasons + wx.details)


def test_rff_text_shows_the_airlines_values():
    airports, data = base(ALT1=ap("ALT1", rff=4))
    rules = _rules(**{"OMA-10.1.4.2.1-01": {"alternate_categories_below": 3, "absolute_minimum_category": 5}})
    r = chk(_run(airports, data, rules), "ALT1", CheckCategory.RFF)
    assert r.status == Status.INVALID  # A320 cat 7: 3 below = 4, but never below 5
    assert any("3 categories below, not lower than Cat 5" in x for x in r.reasons + r.details)


def test_inexperienced_captain_text_shows_the_airlines_crosswind():
    airports, data = base()
    fa = _run(airports, data, _rules(**{"OMA-10.1.5.2.10-01": {"max_crosswind_kt": 18}}),
              commander_category="INEXPERIENCED")
    r = chk(fa, "DEST", CheckCategory.COMMANDER)
    assert any("crosswind limited to 18 kt" in x for x in r.reasons)


def test_edto_fuel_reminder_shows_the_airlines_values():
    airports, data = base()
    rules = _rules(**{"OMA-10.5.1.7.5-01": {"holding_min": 20, "holding_ft": 1000, "wind_error_pct": 7,
                                            "deterioration_pct": 3}})
    fa = _run(airports, data, rules, reg="4X-ABI", edto=True, edto_diversion_time_min=100, edto_alternates=["ALT1"],
              edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
              edto_alternate_windows={"ALT1": [60, 150]})
    edto = next(c for c in fa.flight_checks if c.category == CheckCategory.EDTO)
    assert any("20 min hold at 1000 ft, APU, 7% wind error, icing allowance, 3% deterioration" in x
               for x in edto.reasons)


def test_edto_without_an_approved_maximum_diversion_time_is_unknown_not_valid():
    airports, data = base()
    spec = {**rules_for_tests().param("OMA-2.3.1-01", "A320"), "edto_max_diversion_min": None}
    fa = _run(airports, data, _rules(**{"OMA-2.3.1-01": {"A320": spec}}), reg="4X-ABS", edto=True,
              edto_diversion_time_min=100, edto_alternates=["ALT1"], edto_eep=ETD + timedelta(minutes=60),
              edto_exp=ETD + timedelta(minutes=120), edto_alternate_windows={"ALT1": [60, 150]})
    edto = next(c for c in fa.flight_checks if c.category == CheckCategory.EDTO)
    assert edto.status != Status.VALID
    assert any("approved maximum diversion time for A320 is not in the OM-A rules" in x for x in edto.reasons)


def test_an_empty_om_a_value_names_the_rule_and_the_value():
    airports, data = base(ALT1=ap("ALT1", rff=4))
    fa = _run(airports, data, _rules(**{"OMA-10.1.4.2.1-01": {"alternate_categories_below": None}}))
    alt = next(a for a in fa.airports if a.icao == "ALT1")
    miss = [c for c in alt.checks if c.title.startswith("OM-A value missing")]
    assert miss and miss[0].status == Status.UNKNOWN and alt.status != Status.VALID
    assert "'alternate_categories_below' of rule OMA-10.1.4.2.1-01 is empty" in miss[0].reasons[0]
    assert not any("internal error" in x.lower() for c in alt.checks for x in c.reasons)


def test_edto_alternate_rff_not_below_the_edto_adequate_airport_category():
    from cleartogo.core.enums import AirportRole
    airports, data = base(EDT1=ap("EDT1", rff=5))
    fk = dict(reg="4X-ABI", edto=True, edto_diversion_time_min=100, edto_alternates=["EDT1"],
              edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
              edto_alternate_windows={"EDT1": [60, 150]})

    def rff(rules):
        fa = _run(airports, data, rules, **fk)
        return chk(fa, "EDT1", CheckCategory.RFF, AirportRole.EDTO_ALTERNATE)
    assert rff(rules_for_tests()).status != Status.INVALID  # A320 cat 7: alternate 2 below = 5 accepted
    r = rff(_rules(**{"OMA-10.5.1-01": {"adequate_min_rff": 6}}))
    assert r.status == Status.INVALID and "OMA-10.5.1-01" in r.rule_refs
