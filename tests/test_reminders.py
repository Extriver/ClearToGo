"""OM-A reminders (operator 2026-12-11): OM-A requirements the application cannot compute are shown on every matching
flight as an item to check (CONDITIONAL), ticked 'Checked' by the dispatcher in Dispatch Flow; never ignored."""

import json

import pytest

import test_oma_rules as tor
from cleartogo.core.enums import AirportRole, CheckCategory, RuleSourceType, Severity, Status, VerificationStatus
from cleartogo.engine.flow import ack_key, flow_summary
from cleartogo.engine.reminders import applies
from cleartogo.rules.rule import Rule, RuleSet
from test_oma_rules import base, run


def reminder(n, text, section="8.9.9", **scope) -> Rule:
    return Rule(f"OMA-REM-{n:03d}", text[:60], text, RuleSourceType.OMA, "Reminder", section=section,
                parameters={"text": text, "airports": [], "countries": [], "roles": [], "aircraft": [],
                            "edto_only": False, **scope},
                severity=Severity.RESTRICTIVE, verification_status=VerificationStatus.DRAFT)


@pytest.fixture()
def with_reminders(monkeypatch):
    def use(*rems):
        plain = tor.rules_for_tests
        monkeypatch.setattr(tor, "rules_for_tests", lambda manager=False: RuleSet(plain(manager).all() + list(rems)))
    return use


@pytest.mark.parametrize("scope,icao,role,family,country,edto,shown", [
    ({}, "DEPA", AirportRole.DEPARTURE, "A320", "", False, True),               # whole flight: on the departure
    ({}, "DEST", AirportRole.DESTINATION, "A320", "", False, False),            # ... only there
    ({"airports": ["dest"]}, "DEST", AirportRole.DESTINATION, "A320", "", False, True),
    ({"airports": ["DEST"]}, "ALT1", AirportRole.DESTINATION_ALTERNATE, "A320", "", False, False),
    ({"roles": ["DESTINATION_ALTERNATE"]}, "ALT1", AirportRole.DESTINATION_ALTERNATE, "", "", False, True),
    ({"roles": ["DESTINATION_ALTERNATE"]}, "DEST", AirportRole.DESTINATION, "", "", False, False),
    ({"aircraft": ["A330"]}, "DEPA", AirportRole.DEPARTURE, "A320", "", False, False),
    ({"aircraft": ["A330"]}, "DEPA", AirportRole.DEPARTURE, "", "", False, True),  # type unknown: shown
    ({"edto_only": True}, "DEPA", AirportRole.DEPARTURE, "A330", "", False, False),
    ({"edto_only": True}, "DEPA", AirportRole.DEPARTURE, "A330", "", True, True),
    ({"countries": ["TESTLAND"]}, "DEST", AirportRole.DESTINATION, "A320", "Testland", False, True),
    ({"countries": ["OTHERLAND"]}, "DEST", AirportRole.DESTINATION, "A320", "Testland", False, False),
    ({"countries": ["OTHERLAND"]}, "DEST", AirportRole.DESTINATION, "A320", "", False, True),  # unknown: shown
])
def test_which_flights_a_reminder_concerns(scope, icao, role, family, country, edto, shown):
    params = {"airports": [], "countries": [], "roles": [], "aircraft": [], "edto_only": False, **scope}
    got, unsure = applies(params, icao, role, family, country, edto)
    assert got is shown
    if shown and (not family and scope.get("aircraft") or not country and scope.get("countries")):
        assert unsure  # the dispatcher sees why it is shown


def test_a_reminder_must_be_checked_before_the_airport_is_suitable(with_reminders):
    with_reminders(reminder(1, "DEST: daylight operations only.", airports=["DEST"]),
                   reminder(2, "Brief the crew on the company security procedure.", section="8.4.1"))
    airports, data = base()
    fa = run(airports, data)
    rows = {r.icao: r for r in flow_summary(fa)}
    item = "OM-A reminder (OM-A 8.9.9): DEST: daylight operations only."
    assert rows["DEST"].status == Status.CONDITIONAL and item in rows["DEST"].conditions
    assert rows["DEPA"].conditions == ["OM-A reminder (OM-A 8.4.1): Brief the crew on the company security "
                                       "procedure."]  # whole flight: once, on the departure
    assert rows["ALT1"].status == Status.VALID and not rows["ALT1"].conditions
    dest = next(a for a in fa.airports if a.icao == "DEST")
    assert dest.check(CheckCategory.REMINDER).rule_refs == ["OMA-REM-001"]
    # ticked 'Checked' by the dispatcher: the airport is suitable again, the item stays recorded
    rows = {r.icao: r for r in flow_summary(fa, {ack_key("DEST", "DEST"): [item]})}
    assert rows["DEST"].status == Status.VALID and rows["DEST"].acknowledged == [item]


def test_no_reminders_change_nothing(with_reminders):
    with_reminders()
    airports, data = base()
    fa = run(airports, data)
    for a in fa.airports:
        assert a.check(CheckCategory.REMINDER).status == Status.VALID
    assert all(r.status == Status.VALID for r in flow_summary(fa))


def test_reminders_for_another_type_or_edto_only_stay_hidden(with_reminders):
    with_reminders(reminder(1, "A330 only.", aircraft=["A330"]), reminder(2, "EDTO only.", edto_only=True))
    airports, data = base()
    assert all(not r.conditions for r in flow_summary(run(airports, data, "A320")))


def test_the_rules_file_carries_reminders():
    from cleartogo.rules import oma_pack
    r = reminder(7, "Airport XDMA: no night operations.", airports=["XDMA"])
    pack = oma_pack.make_pack([r], {})
    back = oma_pack.parse_pack(json.loads(json.dumps(pack)))
    assert back.rules[0].rule_id == "OMA-REM-007" and back.rules[0].parameters["airports"] == ["XDMA"]


def test_a_reminder_removed_from_the_pack_is_switched_off(tmp_path, monkeypatch):
    from cleartogo.data import repository as repo_mod
    from cleartogo.data.database import Database
    from cleartogo.data.repository import Repository
    plain = repo_mod.default_rules
    monkeypatch.setattr(repo_mod, "default_rules", lambda: plain() + [reminder(1, "Old"), reminder(2, "Kept")])
    repo = Repository(Database(tmp_path / "r.db"))
    repo.sync_default_rules()
    assert repo.load_ruleset().get("OMA-REM-001") is not None
    monkeypatch.setattr(repo_mod, "default_rules", lambda: plain() + [reminder(2, "Kept")])  # new pack without #1
    repo.sync_default_rules()
    rs = repo.load_ruleset()
    assert rs.get("OMA-REM-001") is None and rs.get("OMA-REM-002") is not None
    old = next(r for r in repo.list_rules() if r.rule_id == "OMA-REM-001")
    assert old.is_active is False  # kept, switched off - never deleted
    assert not rs.warnings  # recorded in the rule history (no integrity warning)
