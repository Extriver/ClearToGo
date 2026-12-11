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
    return out


@pytest.fixture()
def patched_run(monkeypatch):
    import test_oma_rules as tor
    plain = tor.rules_for_tests
    state = {}
    monkeypatch.setattr(tor, "rules_for_tests", lambda manager=False: state.get("rules") or plain(manager))

    def go(rules):
        state["rules"] = rules
        for airports, data, fk in _scenarios():
            for actype in ("A320", "A330"):
                tor.run(airports, data, actype, **fk)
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
