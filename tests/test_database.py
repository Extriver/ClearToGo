from datetime import datetime, timezone

import pytest

from cleartogo.core.enums import VerificationStatus
from cleartogo.data.database import Database
from cleartogo.data.demo import demo_scenario, seed_reference_data
from cleartogo.data.repository import Repository
from cleartogo.engine import assess_flight
from cleartogo.reports import render_html

NOW = datetime(2026, 11, 16, 10, 7, tzinfo=timezone.utc)


@pytest.fixture()
def repo(tmp_path):
    r = Repository(Database(tmp_path / "t.db"))
    seed_reference_data(r)
    return r


def test_seed_is_idempotent(repo):
    again = seed_reference_data(repo)
    assert again == {"airports": 0, "aircraft": 0, "rules": 0}
    assert set(repo.airport_codes()) >= {"XDMA", "XDMB", "XDMC", "XDMD"}


def test_airport_roundtrip(repo):
    a = repo.get_airport("XDMB")
    assert a and a.is_demo and len(a.runways) == 2 and len(a.approaches) == 3
    a.rff_category = 6
    repo.save_airport(a)
    assert repo.get_airport("xdmb").rff_category == 6


def test_rule_update_records_history(repo):
    rules = {r.rule_id: r for r in repo.list_rules()}
    r = rules["OPR-WX-001"]
    r.parameters["metar_no_trend_validity_min"] = 30
    r.verification_status = VerificationStatus.VERIFIED
    with pytest.raises(ValueError):
        repo.update_rule(r, "")
    if not (r.source_document and r.revision and (r.chapter or r.section)):
        # VERIFIED needs full references, now enforced in the repository too (security test 2026-11-23, PT-03)
        with pytest.raises(ValueError, match="VERIFIED"):
            repo.update_rule(r, "test change")
        r.source_document, r.section, r.revision = "TEST DOCUMENT (FICTIONAL)", "1.2.3", "Rev 0"
    repo.update_rule(r, "test change")
    hist = repo.rule_history("OPR-WX-001")
    assert hist[0].change_type == "MODIFIED" and hist[0].before["parameters"]["metar_no_trend_validity_min"] == 60
    assert repo.load_ruleset().param("OPR-WX-001", "metar_no_trend_validity_min") == 30
    repo.sync_default_rules()  # operator edit must survive the library sync
    assert repo.load_ruleset().param("OPR-WX-001", "metar_no_trend_validity_min") == 30


def test_additive_migration_of_old_schema(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE airports (id INTEGER PRIMARY KEY, icao VARCHAR(4) UNIQUE, iata VARCHAR(3), "
                "name VARCHAR(120), country VARCHAR(60), jurisdiction VARCHAR(40), elevation_ft INTEGER, "
                "latitude FLOAT, longitude FLOAT, operating_hours VARCHAR(60), rff_category INTEGER, "
                "is_demo BOOLEAN, data_source VARCHAR(200), notes TEXT, updated_at DATETIME)")
    con.execute("INSERT INTO airports (icao, iata, name, country, jurisdiction, operating_hours, is_demo, "
                "data_source, notes) VALUES ('LLBG','TLV','KEEP ME','Israel','CAAI','H24',0,'AIP','')")
    con.commit()
    con.close()
    db = Database(p)
    assert "airports.oma_category" in db.migrated_columns and "airports.authorized_uses" in db.migrated_columns
    r = Repository(db)
    a = r.get_airport("LLBG")
    assert a.name == "KEEP ME" and a.authorized_uses == [] and a.oma_category == ""


def test_sync_supersedes_demo_rules_but_keeps_operator_edits(tmp_path):
    from cleartogo.data.orm import RuleHistoryRow, RuleRow
    from cleartogo.rules.library import _phase1_rules
    from cleartogo.data.repository import rule_to_dict, _apply_rule_dict
    from datetime import datetime, timezone
    db = Database(tmp_path / "s.db")
    # simulate a Phase 1 database: DEMO rules as originally imported, one edited by the operator
    with db.session() as s:
        for rule in _phase1_rules():
            row = RuleRow(rule_id=rule.rule_id, title=rule.title, source_type=rule.source_type.value)
            _apply_rule_dict(row, rule_to_dict(rule))
            s.add(row)
            s.add(RuleHistoryRow(rule_id=rule.rule_id, changed_at=datetime.now(timezone.utc), change_type="CREATED",
                                 reason="Initial import from built-in Phase 1 library", after=rule_to_dict(rule)))
        s.add(RuleHistoryRow(rule_id="DEMO-WX-007", changed_at=datetime.now(timezone.utc), change_type="MODIFIED",
                             reason="dispatcher tuned policy"))
    r = Repository(db)
    r.sync_default_rules()
    rules = {x.rule_id: x for x in r.list_rules()}
    assert rules["DEMO-RFF-001"].verification_status == VerificationStatus.SUPERSEDED
    assert not rules["DEMO-RFF-001"].is_active
    assert rules["DEMO-WX-007"].verification_status == VerificationStatus.DEMO  # operator edit preserved
    assert rules["OMA-10.1.7.4-01"].verification_status == VerificationStatus.DRAFT
    assert r.rule_history("DEMO-RFF-001")[0].reason == "Superseded by OM-A rule(s)"
    # Databases from before 2026-12-07 hold the older automatic text (with the OM-A revision): still not an operator
    # edit, so the built-in definition keeps being updated.
    with r.db.session() as s:
        s.add(RuleHistoryRow(rule_id="DEMO-RFF-001", changed_at=datetime.now(timezone.utc), change_type="MODIFIED",
                             reason="Superseded by OM-A Rev 41 rule(s)"))
        assert not r._edited_by_operator(s, "DEMO-RFF-001")
        assert r._edited_by_operator(s, "DEMO-WX-007")


def test_save_and_list_assessment(repo):
    flight, data = demo_scenario(NOW)
    ac, _ = repo.build_flight_inputs(flight)
    fa = assess_flight(flight, repo.get_airport, ac, data, repo.load_ruleset(), now=NOW)
    aid = repo.save_assessment(fa, data, render_html(fa))
    rows = repo.list_assessments()
    assert rows[0]["id"] == aid and rows[0]["flight_number"] == "DMO101"
    assert rows[0]["issues"]
    assert "DMO101" in repo.get_assessment_html(aid)
