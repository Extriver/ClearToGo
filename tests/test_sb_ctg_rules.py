"""ClearToGo rules builder (2026-12-11): fictional airline data; the ClearToGo source (if on this computer) checks
that the exported file is accepted and that the template reproduces every value of the operator's own rules."""

import json
import os
import re
import sys
from pathlib import Path

import pytest

from setupbuilder import ctg_rules as cr

CTG = Path(__file__).resolve().parent.parent  # the ClearToGo repo (the Setup Builder ships in it)


def _ctg():
    if not (CTG / "cleartogo").is_dir():
        pytest.skip("ClearToGo source not on this computer")
    if str(CTG) not in sys.path:
        sys.path.insert(0, str(CTG))


def _fictional() -> dict:
    p = cr.new_project("Fictional Air")
    p["revision"] = "7"
    p["fleet"] = [{"family": "XY10", "code": "XY1A", "name": "FICTIONAL JET", "engine_count": 2,
                   "approach_category": "C", "min_runway_width_m": 45, "registrations": ["ZZ-AAA", "ZZ-AAB"]}]
    for rid in cr.rule_ids(p):
        if rid in cr.OPTIONAL:
            continue
        e = cr.entry(p, rid)
        e.update(page="12", section="8.1", checked=True)
    cr.set_path(cr.entry(p, "OMA-10.1.4.2-01")["values"], ("XY10",), 7)
    cr.set_path(cr.entry(p, "OMA-10.1.7.4-01")["values"], ("DESTINATION", "tempo_transient"), "NOT_APPLICABLE")
    cr.set_path(cr.entry(p, "FCOM-XY10-LIM-01")["values"], ("takeoff_tailwind_kt", "ZZ-AAA"), 15)
    return p


def test_template_carries_no_operator_information():
    text = json.dumps(cr.TEMPLATE) + Path(cr.__file__).read_text(encoding="utf-8")
    assert not re.search(r"(?i)israir|\b4X-|\bA3[23]\d\b|LLBG|\b6H\b", text)


def test_a_fictional_airline_exports_a_file_clearToGo_accepts():
    p = _fictional()
    assert cr.problems(p) == []
    pack = cr.export_pack(p)
    by = {r["rule_id"]: r for r in pack["rules"]}
    assert "FCOM-XY10-LIM-01" in by and not any(r.startswith("OPR-") for r in by)  # optional rules unused
    assert by["OMA-10.1.4.2-01"]["parameters"] == {"XY10": 7}
    assert by["OMA-2.3.3-01"]["parameters"] == {"XY10": ["ZZ-AAA", "ZZ-AAB"]}  # from the fleet step
    assert by["OMA-10.1.5.4-03"]["parameters"] == {"npa_ceiling_add_ft": None, "npa_vis_add_m": None}  # missing
    assert all(r["verification_status"] == "DRAFT" and "PDF p.12" in r["notes"] and r["revision"] == "7"
               for r in pack["rules"])
    assert pack["aircraft"][0]["oma_family"] == "XY10" and pack["aircraft"][0]["code"] == "XY1A"
    _ctg()
    from cleartogo.rules import oma_pack
    from cleartogo.engine.airport_engine import REQUIRED_OMA_RULES
    parsed = oma_pack.parse_pack(json.loads(json.dumps(pack)))
    assert set(REQUIRED_OMA_RULES) <= {r.rule_id for r in parsed.rules}  # every rule the engine needs is there
    assert not cr.OPTIONAL & set(REQUIRED_OMA_RULES)
    assert [a.oma_family for a in parsed.aircraft] == ["XY10"]


def test_export_is_blocked_until_every_rule_is_checked():
    p = _fictional()
    cr.entry(p, "OMA-10.5.1-01")["checked"] = False
    cr.entry(p, "OMA-10.1.5.4-06")["page"] = ""
    cr.set_path(cr.entry(p, "OMA-10.5.1-01")["values"], ("threshold_min",), "sixty")
    probs = " | ".join(cr.problems(p))
    assert "OMA-10.5.1-01" in probs and "not yet marked as checked" in probs and "whole number" in probs
    assert "OMA-10.1.5.4-06" in probs and "page missing" in probs
    cr.entry(p, "OMA-10.1.5.4-06")["not_in_oma"] = True  # not in this OM-A: no page needed
    assert "OMA-10.1.5.4-06" not in " | ".join(cr.problems(p))


def test_typed_values():
    assert cr.parse_value(" 120 ", cr.I()) == 120 and cr.parse_value("", cr.I()) is None
    assert cr.parse_value("1,5", cr.F()) == 1.5
    assert cr.parse_value("sh, ts;gr", cr.TS()) == ["SH", "TS", "GR"]
    assert cr.parse_value("250 / 1200 1000", cr.NS("a", "b", "c")) == [250, 1200, 1000]
    rows = {"t": "rows", "cols": ["a", "b"]}
    assert cr.parse_value("X; Y\n\nZ; W", rows) == [["X", "Y"], ["Z", "W"]]
    for bad, spec in (("12a", cr.I()), ("1 2", cr.NS("a", "b", "c")), ("X", rows)):
        with pytest.raises(ValueError):
            cr.parse_value(bad, spec)
    assert cr.format_value([250, 1200, 1000], cr.NS("a", "b", "c")) == "250 / 1200 / 1000"


def test_projects_are_saved_and_listed(tmp_path):
    p = _fictional()
    path = cr.save(p, tmp_path)
    assert path.name == "fictional-air.json"
    assert cr.list_projects(tmp_path) == [("Fictional Air", path)]
    assert cr.load(path)["fleet"][0]["registrations"] == ["ZZ-AAA", "ZZ-AAB"]
    (tmp_path / "other.json").write_text("{}", encoding="utf-8")  # not a project: ignored
    assert len(cr.list_projects(tmp_path)) == 1


def test_the_operators_own_rules_round_trip_unchanged():
    """Every value of the operator's rules file survives: file -> project -> file (the template has every key)."""
    _ctg()
    from cleartogo.rules import oma_pack
    from cleartogo.rules.oma_rev41 import SUPERSEDES, oma_aircraft, oma_rules
    orig = json.loads(json.dumps(oma_pack.make_pack(oma_rules(), SUPERSEDES, aircraft=oma_aircraft())))
    p = cr.project_from_pack(orig, "Test")
    assert {r for r in cr.rule_ids(p)} == {r["rule_id"] for r in orig["rules"]}
    for rid in cr.rule_ids(p):
        cr.entry(p, rid).update(checked=True, page=cr.entry(p, rid)["page"] or "1")
    out = {r["rule_id"]: r["parameters"] for r in cr.export_pack(p)["rules"]}

    def same(a, b, where):
        if isinstance(a, dict):
            assert isinstance(b, dict), where
            for k, v in a.items():
                same(v, b.get(k), f"{where}.{k}")
            for k, v in b.items():  # keys the template adds must be empty
                if k not in a:
                    assert v in (None, []) or (isinstance(v, dict) and all(x in (None, []) for x in v.values())), \
                        f"{where}.{k}"
        else:
            assert a == b or (a is None and b in (None, [])), where

    for r in orig["rules"]:
        same(r["parameters"], out[r["rule_id"]], r["rule_id"])
    assert cr.SUPERSEDES == orig["supersedes"]


def test_rules_tab_builds_and_exports(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from setupbuilder.rules_page import RulesPage
    app = QApplication.instance() or QApplication([])  # noqa: F841
    cr.save(_fictional(), tmp_path)
    page = RulesPage(None, folder=tmp_path)
    page.reload_projects(select="Fictional Air")
    assert page.project["airline"] == "Fictional Air"
    assert page.progress.text().startswith(f"{cr.progress(page.project)[0]} of")
    for i in range(page.steps.count()):  # every step opens
        if page.steps.item(i).data(0x0100):
            page.steps.setCurrentRow(i)
    out = page.export(str(tmp_path / "out.json"), quiet=True)
    assert out and json.loads(out.read_text(encoding="utf-8"))["format"] == "cleartogo/oma-rules"


def test_page_references_name_their_document():
    assert cr.page_ref("12") == ("OM-A", 12) and cr.page_ref("12-14") == ("OM-A", 12)
    assert cr.page_ref("FCOM XY10 p.40") == ("FCOM XY10", 40)
    assert cr.page_ref("Operations Specifications p 3") == ("Operations Specifications", 3)
    assert cr.page_ref("") == ("OM-A", None)
    p = _fictional()
    cr.entry(p, "FCOM-XY10-LIM-01")["page"] = "FCOM XY10 p.40"
    pack = cr.export_pack(p)
    notes = {r["rule_id"]: r["notes"] for r in pack["rules"]}
    assert notes["FCOM-XY10-LIM-01"].startswith("Source: FCOM XY10 p.40") and notes["OMA-10.5.1-01"].startswith("PDF p.12")
    back = cr.project_from_pack(json.loads(json.dumps(pack)), "Fictional Air")
    assert back["rules"]["FCOM-XY10-LIM-01"]["page"] == "FCOM XY10 p.40"


def test_the_manager_stays_light_in_windows_dark_mode():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication
    from setupbuilder.app import light_palette
    app = QApplication.instance() or QApplication([])
    light_palette(app)
    assert app.palette().color(QPalette.ColorRole.Base).name() == "#ffffff"
    assert app.palette().color(QPalette.ColorRole.Window).lightness() > 200


def test_the_program_opens_on_its_own_folder(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from setupbuilder.app import MainWindow, TITLE
    cr.save(cr.new_project("Fictional Air"), tmp_path)
    win = MainWindow(folder=tmp_path)
    assert win.windowTitle() == TITLE and win.rules.pick.findText("Fictional Air") > 0
    assert cr.PROJECTS.parts[-2:] == ("ClearToGo-Setup-Builder", "projects")


def test_complex_airline_values_are_accepted_and_labels_match_clearToGo():
    """Complex-airline test 2026-12-11: an isolated-destination extra fuel of 1.5 h was refused ('not a whole
    number'); the tankering temperatures were labelled 'above' while ClearToGo applies them BELOW (OAT)."""
    spec = cr.template_for("OMA-10.1.5.4-06")[0]["spec"]
    leaf = dict(cr.leaves(spec))[("isolated_extra_fuel_h",)]
    assert cr.parse_value("1.5", leaf) == 1.5
    assert "below" in cr.LABELS["oat_not_recommended_c"] and "below" in cr.LABELS["oat_not_permitted_c"]
