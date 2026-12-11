"""Security test 2026-11-23 (docs/SECURITY_TEST_2026-11-23.md): one regression test per confirmed finding.

All inputs are FICTIONAL. Each test reproduces the finding and asserts the safe behaviour: a hostile or damaged value
is refused, or the result is UNKNOWN - never VALID (SYS-001).
"""

import json
import sqlite3
import time
from datetime import timedelta

import pytest

from cleartogo.core.enums import AirportRole, Status, VerificationStatus
from cleartogo.core.models import AircraftType, AirportDataInput, AirportInfo, ApproachChart, ChartMinima, Flight
from cleartogo.core.units import make_visibility, parse_entry, parse_height, parse_number, split_minimum
from cleartogo.data.database import Database
from cleartogo.data.demo import seed_reference_data
from cleartogo.data.orm import OmaDocumentRow, OmaPageRow
from cleartogo.data.repository import Repository
from cleartogo.engine import assess_flight
from cleartogo.parsers.briefing import _PB_START, convert_pilot_briefing, is_pilot_briefing, split_briefing
from cleartogo.rules import RuleSet, default_rules
from cleartogo.rules.rule import clean_parameters, parameter_problems

import test_oma_rules as T

NAN = float("nan")
R_INEXP = "OMA-10.1.5.2.10-01"


@pytest.fixture()
def repo(tmp_path):
    r = Repository(Database(tmp_path / "t.db"))
    seed_reference_data(r)
    return r


def _rules(rule_id=None, **params):
    rules = default_rules()
    for r in rules:
        if r.rule_id == rule_id:
            r.parameters = {**r.parameters, **params}
    return rules


def _assess(rules, wx, warnings=None, **fk):
    """DEPA -> DEST, alternate ALT1; ``wx`` is the weather at DEST and ALT1 (fictional airports of test_oma_rules)."""
    airports, data = T.base()
    for k in ("DEST", "ALT1"):
        data[k] = (T.metar(k, wx + " 15/05 Q1015"), T.taf(k, wx), "NIL")
    fk.setdefault("commander_category", "EXPERIENCED")
    fl = Flight("T1", T.ETD.date(), "DEPA", "DEST", ["ALT1"], registration="4X-ABF", aircraft_type="A320",
                etd=T.ETD, eta=T.ETA, alternate_times_min={"ALT1": 30}, **fk)
    ac = AircraftType(**{**T.AC["A320"].__dict__, "max_tailwind_kt": 10})
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=T.NOW)
              for k, (m, t, n) in data.items()}
    return assess_flight(fl, {a.icao: a for a in airports}.get, ac, inputs, RuleSet(rules, warnings=warnings),
                         now=T.NOW)


def _airport(fa, icao, role=None):
    return next(a for a in fa.airports if a.icao == icao and (role is None or a.role == role))


def _check(fa, icao, title, role=None):
    """The check, or - when an OM-A value it needs is empty - the 'OM-A value missing' check that replaces it."""
    checks = _airport(fa, icao, role).checks
    return next((c for c in checks if c.title == title), None) or next(
        c for c in checks if c.title.startswith("OM-A value missing"))


def _never_valid(fa, icao, title, role=None):
    """The check is not VALID: it gives another status, or it failed and is reported as an internal error
    (UNKNOWN) - and the airport itself is not VALID either."""
    a = _airport(fa, icao, role)
    found = [c for c in a.checks if c.title == title]
    assert all(c.status != Status.VALID for c in found)
    assert found or any(c.title.startswith(("Internal error", "OM-A value missing")) and c.status == Status.UNKNOWN
                        for c in a.checks)
    assert a.status != Status.VALID


# ------------------------------------------------------------------ PT-01 HIGH: NaN in a rule parameter = no limit

def test_pt01_nan_is_removed_from_rule_parameters():
    clean, bad = clean_parameters({"a": NAN, "t": {"x": float("inf"), "y": 5}, "l": [1, NAN]})
    assert clean == {"a": None, "t": {"x": None, "y": 5}, "l": [1, None]}
    assert bad == ["a", "t.x", "l[1]"]
    rs = RuleSet(_rules("OMA-10.1.5.4-03", npa_ceiling_add_ft=NAN))
    assert rs.param("OMA-10.1.5.4-03", "npa_ceiling_add_ft") is None
    assert any("OMA-10.1.5.4-03" in w and "npa_ceiling_add_ft" in w for w in rs.warnings)


WX_BELOW_ALT = "27008KT 1500 BR BKN003"  # below the alternate planning minima of the fictional ILS / RNP


def test_pt01_nan_alternate_increment_never_gives_valid_weather():
    base = _check(_assess(default_rules(), WX_BELOW_ALT), "ALT1", "Weather")
    assert base.status == Status.INVALID  # the scenario really is below the minima
    fa = _assess(_rules("OMA-10.1.5.4-03", npa_ceiling_add_ft=NAN), WX_BELOW_ALT)
    _never_valid(fa, "ALT1", "Weather")  # was VALID: 'ceiling >= NaN' never failed
    assert any("RULE BASE WARNING" in d for d in fa.disclaimers)


def test_pt01_nan_edto_ceiling_increment_never_gives_valid_weather():
    edto = dict(edto=True, edto_diversion_time_min=110, edto_alternates=["ALT1"],
                edto_eep=T.ETD + timedelta(minutes=60), edto_exp=T.ETD + timedelta(minutes=120),
                edto_alternate_windows={"ALT1": [60, 120]})
    rules = default_rules()
    edto_rule = next(r for r in rules if isinstance(r.parameters.get("precision"), dict)
                     and "ceiling_add_ft" in r.parameters["precision"])
    assert _check(_assess(default_rules(), WX_BELOW_ALT, **edto), "ALT1", "Weather",
                  AirportRole.EDTO_ALTERNATE).status == Status.INVALID
    edto_rule.parameters = {**edto_rule.parameters, "precision": {**edto_rule.parameters["precision"],
                                                                  "ceiling_add_ft": NAN}}
    fa = _assess(rules, WX_BELOW_ALT, **edto)
    _never_valid(fa, "ALT1", "Weather", AirportRole.EDTO_ALTERNATE)


# ------------------------------------------------------------------ PT-02 HIGH: empty inexperienced-captain cap

@pytest.mark.parametrize("cap", [None, NAN, "x", True])
def test_pt02_missing_inexperienced_crosswind_cap_is_unknown_not_valid(cap):
    wx = "18030KT 9999 SCT040"  # 30 kt across RWY 09/27: above the 25 kt cap, within the aircraft limit
    wind = "Wind / crosswind / tailwind"
    assert _check(_assess(default_rules(), wx, commander_category="INEXPERIENCED"), "DEST", wind).status == Status.INVALID
    fa = _assess(_rules(R_INEXP, max_crosswind_kt=cap), wx, commander_category="INEXPERIENCED")
    assert _check(fa, "DEST", wind).status == Status.UNKNOWN  # None / NaN were VALID before


# ------------------------------------------------------------------ PT-03 HIGH: rules checked where they are stored

def test_pt03_update_rule_refuses_nan_and_wrong_kinds(repo):
    r = next(x for x in repo.list_rules() if x.rule_id == R_INEXP)
    for bad in (NAN, float("inf"), "25", [25], {"kt": 25}):
        r.parameters = {**r.parameters, "max_crosswind_kt": bad}
        with pytest.raises(ValueError, match="max_crosswind_kt"):
            repo.update_rule(r, "security test")
    assert next(x for x in repo.list_rules() if x.rule_id == R_INEXP).parameters["max_crosswind_kt"] == 25
    r.parameters = {**r.parameters, "max_crosswind_kt": 20}  # a normal edit is still accepted
    repo.update_rule(r, "security test: operator value")
    assert next(x for x in repo.list_rules() if x.rule_id == R_INEXP).parameters["max_crosswind_kt"] == 20


def test_pt03_verified_needs_references_in_the_repository_too(repo):
    r = next(x for x in repo.list_rules() if x.rule_id == R_INEXP)
    r.source_document, r.chapter, r.section, r.revision = "", "", "", ""
    r.verification_status = VerificationStatus.VERIFIED
    with pytest.raises(ValueError, match="VERIFIED"):
        repo.update_rule(r, "security test")  # was enforced by the edit form only


def test_pt03_parameter_problems():
    ref = {"n": 5, "t": {"a": 1}, "l": [1], "opt": None}
    assert parameter_problems({"n": 6.5, "t": {"a": 2}, "l": [], "opt": 3, "new": "x", "n2": None}, ref) == []
    assert parameter_problems({"n": None}, ref) == []  # empty = missing information, handled by the engine
    assert parameter_problems([1], ref) == ["Parameters must be a JSON object."]
    assert len(parameter_problems({"n": "5", "t": {"a": "1"}, "l": {}}, ref)) == 3
    assert parameter_problems({"n": True}, ref)  # true is not a number


# ------------------------------------------------------------------ PT-04 HIGH: rule changed in the database file

def _tamper(repo, rule_id, **params):
    con = sqlite3.connect(repo.db.path)
    p = json.loads(con.execute("select parameters from rules where rule_id=?", (rule_id,)).fetchone()[0])
    con.execute("update rules set parameters=? where rule_id=?", (json.dumps({**p, **params}), rule_id))
    con.commit()
    con.close()


def test_pt04_rule_changed_outside_the_application_is_reported(repo):
    assert repo.rule_integrity_issues() == []  # a fresh rule base is consistent with its history
    _tamper(repo, R_INEXP, max_crosswind_kt=99)
    issues = repo.rule_integrity_issues()
    assert len(issues) == 1 and issues[0].startswith(R_INEXP) and "parameters" in issues[0]
    rs = repo.load_ruleset()
    assert rs.warnings == issues
    fa = _assess(rs.all(), "27008KT 9999 SCT040", warnings=rs.warnings)
    assert any("RULE BASE WARNING" in d and R_INEXP in d for d in fa.disclaimers)  # printed on the assessment
    # the operator confirms the rule through the editor (reason recorded): consistent again
    r = next(x for x in repo.list_rules() if x.rule_id == R_INEXP)
    r.parameters["max_crosswind_kt"] = 25
    repo.update_rule(r, "security test: value restored from OM-A 10.1.5.2.10")
    assert repo.rule_integrity_issues() == []


def test_pt04_edits_through_the_application_are_not_reported(repo):
    r = next(x for x in repo.list_rules() if x.rule_id == "OPR-WX-001")
    r.notes = "edited"
    repo.update_rule(r, "security test")
    seed_reference_data(repo)  # library sync at the next start
    assert repo.rule_integrity_issues() == []


def test_pt04_rule_without_history_is_reported(repo):
    con = sqlite3.connect(repo.db.path)
    con.execute("delete from rule_history where rule_id=?", (R_INEXP,))
    con.commit()
    con.close()
    assert any(i.startswith(R_INEXP) and "no change history" in i for i in repo.rule_integrity_issues())


def test_pt04_main_window_shows_the_warning(repo, tmp_path):
    from PySide6.QtWidgets import QApplication, QLabel
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    app = QApplication.instance() or QApplication([])  # noqa: F841 - kept alive for the window
    services = Services(tmp_path / "ui.db")
    _tamper(services.repo, R_INEXP, max_crosswind_kt=99)
    win = MainWindow(services)
    banner = win.findChild(QLabel, "Banner")
    assert "RULE BASE WARNING" in banner.text() and R_INEXP in banner.text()
    rules_page = win.page("Operational Rules")
    rules_page.refresh()
    assert not rules_page.integrity.isHidden() and R_INEXP in rules_page.integrity.text()
    # confirmed through the editor (the page refreshes after a save): both warnings go
    r = next(x for x in services.repo.list_rules() if x.rule_id == R_INEXP)
    services.repo.update_rule(r, "security test: confirmed")
    rules_page.refresh()
    assert "RULE BASE WARNING" not in banner.text() and rules_page.integrity.isHidden()
    win.close()


# ------------------------------------------------------------------ PT-05 MEDIUM: published minimum of 0 m accepted

@pytest.mark.parametrize("text", ["inf", "Infinity", "nan", "1e999", "1e5", "1e-9", "5_5_0", "+550", "-550", "0x10",
                                  "٥٥٠", "５５０", "9" * 5000, "", " "])
def test_pt05_parse_number_reads_plain_ascii_numbers_only(text):
    assert parse_number(text) is None


def test_pt05_numbers_still_read():
    assert parse_number("800") == 800 and parse_number("1.5") == 1.5
    assert parse_number("1/2") == 0.5 and parse_number("1 1/4") == 1.25
    assert parse_entry("RVR 550").metres == 550 and parse_height("213'(200')") == (200, 213)
    assert split_minimum("RVR 18 or 1/2", "SM", "FT") == {"RVR": ("1800", "FT"), "VIS": ("1/2", "SM")}


@pytest.mark.parametrize("value,unit", [("0", "M"), ("0.4", "M"), ("0/1", "SM"), ("0.0", "KM")])
def test_pt05_zero_metres_is_not_a_minimum(value, unit):
    assert make_visibility("VIS", value, unit) is None


def test_pt05_long_digit_strings_do_not_raise():
    big = "9" * 200000  # was OverflowError / ValueError (integer string conversion limit)
    assert parse_entry(big) is None and parse_height(big) is None and split_minimum(big) is None


def _chart(**kw):
    m = dict(aircraft_cat="C", dh_ft=200, rvr_value="550", rvr_unit="M")
    m.update(kw)
    return ApproachChart(icao="XPTA", runway="27", approach_type="ILS", oma_category="CAT I", minima=[ChartMinima(**m)])


@pytest.mark.parametrize("kw", [dict(rvr_value="0"), dict(rvr_value="0.4"), dict(rvr_value="1e-9"), dict(rvr_value="inf"),
                                dict(rvr_value="5_5_0"), dict(rvr_value="", vis_value="0", vis_unit="M"),
                                dict(rvr_value="", vis_value="0/1", vis_unit="SM"), dict(dh_ft=True),
                                dict(dh_ft="200"), dict(dh_ft=NAN)])
def test_pt05_save_chart_refuses_zero_and_malformed_minima(repo, kw):
    repo.save_airport_header(AirportInfo(icao="XPTA", name="PT TEST (FICTIONAL)"))
    with pytest.raises(ValueError):
        repo.save_chart(_chart(**kw))
    assert repo.get_airport("XPTA").charts == []


def test_pt05_save_chart_still_accepts_a_normal_minimum(repo):
    repo.save_airport_header(AirportInfo(icao="XPTA", name="PT TEST (FICTIONAL)"))
    repo.save_chart(_chart())
    assert repo.get_airport("XPTA").charts[0].minima[0].rvr().metres == 550


# ------------------------------------------------------------------ PT-06 MEDIUM: briefing with many empty lines

def test_pt06_many_empty_lines_do_not_freeze_the_briefing_parser():
    text = "\n" * 200000
    t0 = time.perf_counter()
    assert not is_pilot_briefing(text)
    split_briefing(text, ["XDMA"], T.NOW)
    convert_pilot_briefing(text)
    assert time.perf_counter() - t0 < 10  # was 50-100 s (the search ran over the line breaks again and again)


def test_pt06_pilot_briefing_start_is_still_found():
    assert _PB_START.search("x\n   AERODROME INFORMATION \t\ny")
    assert _PB_START.match("AERODROME INFORMATION")
    assert not _PB_START.search("NO AERODROME INFORMATION HERE")


# ------------------------------------------------------------------ PT-07 LOW: errors must reach the dispatcher

def test_pt07_error_hook_works_without_a_console(monkeypatch):
    from cleartogo.ui import app

    class Legacy:  # a console that cannot print the character
        def write(self, _):
            raise UnicodeEncodeError("charmap", "→", 0, 1, "character maps to <undefined>")

    monkeypatch.setattr(app.sys, "stderr", None)
    app._log_error("error")  # pythonw: no stderr - must not raise, or the error dialog is never shown
    monkeypatch.setattr(app.sys, "stderr", Legacy())
    app._log_error("error →")


def test_pt07_damaged_database_is_explained(tmp_path):
    from cleartogo.ui import app
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 500)
    with pytest.raises(Exception) as exc:
        Database(bad)
    text = app.startup_error_text(exc.value)
    assert "could not be loaded" in text and "Restore a backup" in text


# ------------------------------------------------------------------ PT-08 LOW: input checks in the repository

def test_pt08_icao_is_ascii_only(repo):
    for code in ("ＸＤＭＺ", "XDМA", "../x", "XDM", "XDMAA", "XD A"):  # full-width, Cyrillic M
        with pytest.raises(ValueError):
            repo.save_airport_header(AirportInfo(icao=code, name="n"))
    repo.save_airport_header(AirportInfo(icao="xptb", name="n"))
    assert "XPTB" in repo.airport_codes()


def test_pt08_oma_search_takes_wildcards_literally(repo):
    with repo.db.session() as s:
        doc = OmaDocumentRow(title="T", file_path="x.pdf", imported_at=T.NOW)
        s.add(doc)
        s.flush()
        s.add_all([OmaPageRow(document_id=doc.id, page_no=1, text="fuel 100% of trip"),
                   OmaPageRow(document_id=doc.id, page_no=2, text="alternate minima"),
                   OmaPageRow(document_id=doc.id, page_no=3, text="RWY_CC table")])
    assert [r["page"] for r in repo.search_oma("100%")] == [1]
    assert repo.search_oma("%%") == [] and repo.search_oma("__") == []  # were: every page
    assert [r["page"] for r in repo.search_oma("Y_C")] == [3]
    assert [r["page"] for r in repo.search_oma("ALTERNATE")] == [2]  # still case-insensitive
    assert repo.search_oma("x' OR '1'='1") == []


def test_pt08_only_a_pdf_is_read_as_pdf(tmp_path):
    from cleartogo.parsers.pdf_text import PdfTextError, pdf_text
    fake = tmp_path / "briefing.pdf"  # HTML named .pdf: was opened as an HTML document and its text imported
    fake.write_text("<html><body>TAF XDMA 161000Z 1610/1710 27008KT 9999 SCT040</body></html>", encoding="utf-8")
    with pytest.raises(PdfTextError):
        pdf_text(fake)


def test_pt08_waypoint_cache_ignores_malformed_entries(tmp_path):
    from cleartogo.edto_map.route import WaypointStore
    f = tmp_path / "waypoints.json"
    f.write_text(json.dumps({"points": {"GOOD": [40.5, 50.1], "TXT": ["x", None], "BIG": [1e999, 0], "OUT": [95, 0],
                                        "BOOL": [True, False], "LONG": [1, 2, 3]}, "scanned": 5}), encoding="utf-8")
    store = WaypointStore(f)
    assert store.points == {"GOOD": [40.5, 50.1]} and store.scanned == {}
    f.write_text("[1, 2]", encoding="utf-8")
    assert WaypointStore(f).points == {}
