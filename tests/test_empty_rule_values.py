"""A rules file from the ClearToGo Setup Builder may leave ANY value empty (null): the airline's OM-A does not give it.
The engine must then answer UNKNOWN / review for the checks that need it - never crash, never guess (SYS-001).
Found by the onboarding demonstration of 2026-12-11 (empty 'per 50 ft' increment crashed the minima calculation)."""

import copy
from datetime import timedelta

import pytest

from cleartogo.core.models import Approach, Runway
from cleartogo.rules.rule import RuleSet
from test_oma_rules import NOW, ap, base, metar, rules_for_tests, run, taf


def _leaves(value, path=()):
    if isinstance(value, dict):
        if not value:
            return
        for k, v in value.items():
            yield from _leaves(v, path + (k,))
    else:
        yield path


def _set(params, path, new):
    if not path:
        return new
    out = copy.deepcopy(params)
    cur = out
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = new
    return out


def _scenarios():
    """Flights that reach most checks: CAT I above the lowest DH (per-50-ft increment), NPA, circling, outages,
    TEMPO / PROB weather, crosswind, inexperienced captain, RFF downgrade, take-off alternate."""
    apps = [Approach("27", "ILS", "ILS 27", 290, 800, [], True, "CAT I", approach_lighting="INTERMEDIATE",
                     vis_kind="RVR"),
            Approach("09", "VOR", "VOR 09", 480, 1600, ["VOR"], False, "NPA", approach_lighting="BASIC",
                     vis_kind="VIS"),
            Approach("09", "ILS", "ILS 09", 200, 550, [], True, "CAT I", approach_lighting="FULL", vis_kind="RVR")]
    rwys = [Runway("09", 90, 2400, 30, 2400, 2400, 2400, 2400, "", "HIRL"),
            Runway("27", 270, 2400, 30, 2400, 2400, 2400, 2400, "", "HIRL CL")]
    airports, data = base(DEST=ap("DEST", rff=7, rwys=rwys, apps=apps), ALT1=ap("ALT1", rff=5, apps=apps))
    out = [(airports, data, {})]
    s, e = NOW - timedelta(hours=1), NOW + timedelta(hours=30)
    notam = (f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {s:%y%m%d%H%M} C) {e:%y%m%d%H%M}\n"
             "E) RWY 27 APPROACH LIGHTING SYSTEM U/S")
    bad = dict(data)
    bad["DEST"] = (metar("DEST", "31025G38KT 1500 BR BKN004 05/04 Q1010"),
                   taf("DEST", "31025G38KT 1500 BR BKN004 TEMPO 0700 FG OVC001 PROB30 TEMPO 0400 +TSRA"), notam)
    bad["ALT1"] = (data["ALT1"][0], taf("ALT1", "18012KT 3000 SHRA BKN008 BECMG 2000 BR"), "NIL")
    out.append((airports, bad, {"commander_category": "INEXPERIENCED", "takeoff_alternate": "ALT1",
                                "takeoff_alternate_time_min": 40}))
    # complex-airline test 2026-12-11: fuel, tankering, narrow / short runways, CAT II / III, EDTO, no alternate,
    # isolated destination, USA / Canada alternates
    narrow = [Runway("09", 90, 1900, 40, 1900, 1900, 1900, 1900, "", "HIRL"),
              Runway("27", 270, 1900, 40, 1900, 1900, 1900, 1900, "", "HIRL CL")]
    lvo = apps + [Approach("27", "ILS", "ILS 27 CAT II", 100, 300, [], True, "CAT II", approach_lighting="FULL",
                           vis_kind="RVR"),
                  Approach("27", "ILS", "ILS 27 CAT III", 50, 200, [], True, "CAT III", approach_lighting="FULL",
                           vis_kind="RVR")]
    airports2, data2 = base(DEPA=ap("DEPA", rwys=narrow), DEST=ap("DEST", rff=7, apps=lvo),
                            ALT1=ap("ALT1", rff=5, apps=apps, country="USA"), ALT2=ap("ALT2", apps=apps, country="Canada"),
                            EDT1=ap("EDT1", rff=6, apps=apps))
    low = dict(data2)
    low["DEPA"] = (metar("DEPA", "33018G30KT 0300 FG VV001 05/05 Q1010"), taf("DEPA", "33018G30KT 0300 FG VV001"),
                   "NIL")
    low["DEST"] = (metar("DEST", "27022KT 0350 FG VV001 05/05 Q1015"), taf("DEST", "27022KT 0350 FG VV001"), "NIL")
    fuel = {"block": 14600, "taxi": 200, "trip": 10000, "contingency": 400, "alternate": 2400, "final_reserve": 1500,
            "additional": 300, "extra": 400, "holding_ff": 2400, "cruise_ff": 2600}
    rich = {"fuel": fuel, "fuel_tankering": True, "crew_cat23_qualified": True, "captain_narrow_runway_trained": True,
            "alternates": ("ALT1", "ALT2")}
    out.append((airports2, low, rich))
    out.append((airports2, data2, {**rich, "registration_override": "4X-ABI", "edto": True,
                                   "edto_diversion_time_min": 100, "edto_alternates": ["EDT1"],
                                   "edto_eep": NOW + timedelta(hours=2), "edto_exp": NOW + timedelta(hours=3),
                                   "edto_alternate_windows": {"EDT1": [60, 150]}, "edto_alternate_minutes": {"EDT1": 90},
                                   "edto_alternate_minima": {"EDT1": {"approach": "NPA", "runway": "09", "min_ft": 400,
                                                                      "vis_m": 1500}}}))
    out.append((airports2, data2, {"fuel": fuel, "alternates": ()}))
    iso, iso_data = base(DEST=ap("DEST", isolated=True))
    out.append((iso, iso_data, {"fuel": fuel, "alternates": ()}))
    return out


@pytest.fixture()
def patched_run(monkeypatch):
    import test_oma_rules as tor
    plain = tor.rules_for_tests
    state = {}
    monkeypatch.setattr(tor, "rules_for_tests", lambda manager=False: state.get("rules") or plain(manager))

    def go(rules):
        state["rules"] = rules
        errors = []
        for airports, data, fk in _scenarios():
            for actype in ("A320", "A330"):
                fa = tor.run(airports, data, actype, **fk)
                for c in list(fa.flight_checks) + [c for a in fa.airports for c in a.checks]:
                    # an empty value must give a clear 'not in the OM-A rules' result, not the internal-error guard
                    errors += [f"{c.title}: {x[:160]}" for x in c.reasons + c.details if "internal error" in x.lower()]
        assert not errors, sorted(set(errors))[:3]
    return go


def _rules_with(rule_id, params):
    rules = []
    for r in rules_for_tests().all():
        if r.rule_id == rule_id:
            r = copy.copy(r)
            r.parameters = params
        rules.append(r)
    return RuleSet(rules)


def _cases():
    for r in rules_for_tests().all():
        if not r.rule_id.startswith(("OMA-", "OPR-", "FCOM-")) or not isinstance(r.parameters, dict):
            continue
        yield r.rule_id, ()  # the whole rule without values
        for path in _leaves(r.parameters):
            yield r.rule_id, path


CASES = list(_cases())


def test_the_scenarios_run_with_full_rules(patched_run):
    patched_run(rules_for_tests())


@pytest.mark.parametrize("rule_id,path", CASES, ids=[f"{r}:{'/'.join(map(str, p)) or '*'}" for r, p in CASES])
def test_an_empty_value_never_crashes_the_calculation(patched_run, rule_id, path):
    rule = next(r for r in rules_for_tests().all() if r.rule_id == rule_id)
    patched_run(_rules_with(rule_id, _set(rule.parameters, path, None if path else {})))
