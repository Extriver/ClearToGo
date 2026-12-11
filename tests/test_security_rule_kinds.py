"""Security test 2026-12-11: a rules file edited by hand may carry a value of the wrong kind (text, list, table,
true/false, 1e308 where the engine reads a number). The calculation must answer UNKNOWN for the airport / flight -
never crash (it crashed in 20 places) and never let a wrong-kind registration list pass silently."""

import pytest

import test_oma_rules as tor
from cleartogo.core.enums import Status
from test_empty_rule_values import CASES, _rules_with, _scenarios, _set

BAD = {"text": "abc", "list": [1], "table": {"x": 1}, "bool": True, "huge": 1e308}


@pytest.fixture()
def patched(monkeypatch):
    plain = tor.rules_for_tests
    state = {}
    monkeypatch.setattr(tor, "rules_for_tests", lambda manager=False: state.get("rules") or plain(manager))
    return state, plain


@pytest.mark.parametrize("rule_id,path", [c for c in CASES if c[1]], ids=lambda x: "/".join(map(str, x))
                         if isinstance(x, tuple) else str(x))
def test_a_value_of_the_wrong_kind_never_crashes_the_calculation(patched, rule_id, path):
    state, plain = patched
    rule = next(r for r in plain().all() if r.rule_id == rule_id)
    for value in BAD.values():
        state["rules"] = _rules_with(rule_id, _set(rule.parameters, path, value))
        for airports, data, fk in _scenarios():
            for actype in ("A320", "A330"):
                tor.run(airports, data, actype, **fk)


def test_a_registration_list_of_the_wrong_kind_is_not_passed(patched):
    state, plain = patched
    rule = next(r for r in plain().all() if r.rule_id == "OMA-2.3.3-01")
    for value in (None, "abc", {"x": 1}, True):
        state["rules"] = _rules_with("OMA-2.3.3-01", {**rule.parameters, "A330": value})
        airports, data, fk = _scenarios()[0]
        fa = tor.run(airports, data, "A330", **fk)
        assert fa.flight_checks and any(c.status == Status.CONDITIONAL and "2.3.3" in " ".join(c.reasons)
                                        for c in fa.flight_checks), value
