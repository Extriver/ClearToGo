"""Airline data sheet (2026-12-11, simplified layout): export -> airline fills it -> import. Fictional airline."""

import json
import re

import pytest
from openpyxl import Workbook, load_workbook

from setupbuilder import ctg_rules as cr
from setupbuilder import ctg_sheet as cs


def _project(families=("XY10",)) -> dict:
    p = cr.new_project("Fictional Air")
    p["fleet"] = [{"family": f, "code": "", "name": "", "engine_count": None, "approach_category": "",
                   "min_runway_width_m": None, "registrations": []} for f in families]
    return p


def _row(ws, rid, path=None, part=None):
    key = f"{rid}|" + ("@ref" if path is None else json.dumps(list(path))) + (f"#{part}" if part is not None else "")
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, cs.C_KEY).value == key:
            return r
    raise KeyError(key)


def _start(wb, question):
    st = wb["1 Start"]
    for r in range(1, st.max_row + 1):
        if st.cell(r, 1).value == question:
            return st.cell(r, 2)
    raise KeyError(question)


def test_the_airline_fills_a_simple_sheet_and_it_imports(tmp_path):
    p = cr.new_project("Fictional Air")  # no types yet: the airline writes them on '2 Fleet'
    f = tmp_path / "sheet.xlsx"
    cs.export_sheet(p, f)
    wb = load_workbook(f)
    assert wb.sheetnames[:3] == ["1 Start", "2 Fleet", "3 Aircraft"] and "Weather" in wb.sheetnames
    _start(wb, cs.START[0][0]).value = "No"  # no EDTO
    fl, ac, w = wb["2 Fleet"], wb["3 Aircraft"], wb["Wind"]
    for c, v in enumerate(["XY10", "XY1A", "Fictional jet", 2, "c", 45], start=1):
        fl.cell(2, c, v)
    fl.cell(3, 1, "ab20")
    ac.cell(2, 1, "ZZ-AAA"), ac.cell(2, 2, "xy10"), ac.cell(2, 3, "1234"), ac.cell(2, 4, 15)
    ac.cell(3, 1, "ZZ-BBB"), ac.cell(3, 2, "AB20")
    rf = wb["RFF"]
    rf.cell(_row(rf, "OMA-10.1.4.2-01"), cs.C_ALL, "8.1.2.3, p.112")
    rf.cell(_row(rf, "OMA-10.1.4.2-01", ("{FAM}",)), cs.C_TYPE0, 7)       # XY10 column
    rf.cell(_row(rf, "OMA-10.1.4.2-01", ("{FAM}",)), cs.C_TYPE0 + 1, 6)   # AB20 column
    wx = wb["Weather"]
    wx.cell(_row(wx, "OMA-10.1.5.2.1-01", ("min_mdh_ft",)), cs.C_ALL, 700)
    wx.cell(_row(wx, "OMA-10.1.5.2.8-01", ("factors", "HI", "day")), cs.C_ALL, 1.5)
    wx.cell(_row(wx, "OMA-10.1.7.4-01", ("DESTINATION", "gusts")), cs.C_ALL, "Yes")
    wx.cell(_row(wx, "OMA-10.1.7.4-01", ("DESTINATION", "tempo_transient")), cs.C_ALL, "may_disregard")
    w.cell(_row(w, "OMA-10.3.18.3.4.4-01", ("{FAM}", "takeoff", "6")), cs.C_TYPE0, 38)
    w.cell(_row(w, "FCOM-{FAM}-LIM-01"), cs.C_TYPE0, "LIM 2.1, page 40")
    w.cell(_row(w, "FCOM-{FAM}-LIM-01", ("max_demonstrated_crosswind_kt",)), cs.C_TYPE0 + 1, 33)
    for k, n in enumerate((400, 1500, 1500)):  # one row per number
        wx.cell(_row(wx, "OMA-10.1.5.2.3-01", ("class_minima", "C", "FULL"), k), cs.C_ALL, n)
    wx.cell(_row(wx, "OMA-10.1.5.2.3-01", ("class_minima", "D", "BASIC"), 0), cs.C_ALL, 500)  # 1 of 3: listed
    ap = wb["Airports"]
    ap.cell(_row(ap, "OMA-2.3.7-01", ("home_countries",)), cs.C_ALL, "fictionland, fl")
    wb.save(f)

    res = cs.import_sheet(p, f)
    assert res["problems"] == ["Weather - Minima by light class  ›  Aircraft category D  ›  Basic approach lights: "
                               "fill all 3 numbers (MDH ft / VIS m / RVR m) or none."]
    assert res["families"] == 2 and res["registrations"] == 2
    v_ = cr.entry(p, "OMA-10.1.5.2.3-01")["values"]["class_minima"]
    assert v_ == {"C": {"FULL": [400, 1500, 1500]}}
    assert cr.families(p) == ["XY10", "AB20"] and p["fleet"][0]["code"] == "XY1A"
    assert p["fleet"][0]["approach_category"] == "C" and p["fleet"][0]["min_runway_width_m"] == 45
    v = lambda rid: cr.entry(p, rid)["values"]  # noqa: E731
    assert v("OMA-10.1.4.2-01") == {"XY10": 7, "AB20": 6}
    assert cr.entry(p, "OMA-10.1.4.2-01")["section"] == "8.1.2.3" and cr.entry(p, "OMA-10.1.4.2-01")["page"] == "112"
    assert v("OMA-10.1.5.2.1-01") == {"min_mdh_ft": 700}
    assert v("OMA-10.1.5.2.8-01")["factors"]["HI"]["day"] == 1.5
    assert v("OMA-10.1.7.4-01")["DESTINATION"] == {"gusts": True, "tempo_transient": "MAY_DISREGARD"}
    assert v("OMA-10.3.18.3.4.4-01") == {"XY10": {"takeoff": {"6": 38}}}
    assert v("OMA-2.3.7-01")["home_countries"] == ["FICTIONLAND", "FL"]
    assert cr.entry(p, "FCOM-XY10-LIM-01")["page"] == "FCOM XY10 p.40"  # not an OM-A page
    assert cr.entry(p, "FCOM-XY10-LIM-01")["section"] == "LIM 2.1"
    assert v("FCOM-AB20-LIM-01") == {"max_demonstrated_crosswind_kt": 33}
    assert v("FCOM-XY10-LIM-01")["msn"] == {"ZZ-AAA": "1234"}
    assert v("FCOM-XY10-LIM-01")["takeoff_tailwind_kt"] == {"ZZ-AAA": 15}
    assert all(cr.entry(p, t["id"])["not_in_oma"] for t in cr.TEMPLATE if t["cat"] == "EDTO")  # 'No' to EDTO
    assert not any(e.get("checked") for e in p["rules"].values())  # the dispatcher still goes through each rule

    # sent again for corrections: the values come back in the same cells and import to the same project
    f2 = tmp_path / "again.xlsx"
    cs.export_sheet(p, f2)
    wb2 = load_workbook(f2)
    assert wb2["RFF"].cell(_row(wb2["RFF"], "OMA-10.1.4.2-01", ("{FAM}",)), cs.C_TYPE0 + 1).value == "6"
    assert wb2["RFF"].cell(_row(wb2["RFF"], "OMA-10.1.4.2-01"), cs.C_ALL).value == "8.1.2.3, p.112"
    before = json.dumps(p, sort_keys=True)
    assert cs.import_sheet(p, f2)["problems"] == []
    assert json.dumps(p, sort_keys=True) == before


def test_wrong_cells_are_listed_and_never_guessed(tmp_path):
    p = _project()
    f = tmp_path / "s.xlsx"
    cs.export_sheet(p, f)
    wb = load_workbook(f)
    rf, wx, fl, ac = wb["RFF"], wb["Weather"], wb["2 Fleet"], wb["3 Aircraft"]
    rf.cell(_row(rf, "OMA-10.1.4.2-01", ("{FAM}",)), cs.C_TYPE0, "seven")
    rf.cell(_row(rf, "OMA-10.1.4.2-01", ("{FAM}",)), cs.C_TYPE0 + 3, 5)  # column of no type
    wx.cell(_row(wx, "OMA-10.1.7.4-01", ("DESTINATION", "gusts")), cs.C_ALL, "maybe")
    fl.cell(2, 5, "E")
    ac.cell(2, 1, "ZZ-AAC"), ac.cell(2, 2, "QQ99")
    _start(wb, cs.START[1][0]).value = "perhaps"
    wb.save(f)
    text = "\n".join(cs.import_sheet(p, f)["problems"])
    assert "'seven' is not a whole number" in text and "'maybe' must be Yes or No" in text
    assert "approach category 'E'" in text and "type QQ99 is not on '2 Fleet'" in text
    assert "not on '2 Fleet' - ignored" in text and "'perhaps' must be Yes or No" in text
    assert cr.get_path(cr.entry(p, "OMA-10.1.4.2-01")["values"], ("XY10",)) is None


def test_other_files_are_refused(tmp_path):
    other = tmp_path / "other.xlsx"
    Workbook().save(other)
    with pytest.raises(ValueError, match="not a ClearToGo data sheet"):
        cs.import_sheet(_project(), other)
    junk = tmp_path / "junk.xlsx"
    junk.write_text("no", encoding="utf-8")
    with pytest.raises(ValueError, match="not a readable Excel"):
        cs.import_sheet(_project(), junk)
    with pytest.raises(ValueError, match="room for 6"):
        cs.export_sheet(_project([f"T{i}" for i in range(7)]), tmp_path / "x.xlsx")


def test_the_sheet_never_carries_the_example_airline(tmp_path):
    """The example airline (shown while entering) stays on this computer: the sheet only has the project's own."""
    folder = tmp_path / "projects"
    ex = cr.new_project("Example Air")
    ex["fleet"] = [{"family": "XY10", "registrations": ["ZZ-EXA"]}]
    cr.set_path(cr.entry(ex, "OMA-10.1.4.2-01")["values"], ("XY10",), 9)
    cr.entry(ex, "OMA-10.1.4.2-01").update(section="EXAMPLE-SECTION-77", page="321")
    cr.save(ex, folder)
    cr.save_settings({"example": "Example Air"}, folder)
    assert cr.example_project(folder)["airline"] == "Example Air"
    cs.export_sheet(_project(), tmp_path / "s.xlsx")
    wb = load_workbook(tmp_path / "s.xlsx")
    dump = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
    assert "EXAMPLE-SECTION-77" not in dump and "ZZ-EXA" not in dump and "Example Air" not in dump
    assert not re.search(r"(?i)israir|\b4X-", dump)
    for ws in wb:  # Excel refuses a workbook with an empty drop-down list
        assert all(d.sqref.ranges for d in ws.data_validations.dataValidation)


def test_example_shows_the_matching_rule(tmp_path):
    ex = cr.new_project("Example Air")
    ex["fleet"] = [{"family": "XY10", "registrations": ["ZZ-EXA"]}]
    cr.entry(ex, "OMA-10.1.5.2.1-01").update(section="8.1.3.4", page="120",
                                             values={"min_mdh_ft": 700, "ceiling_add_ft": 100})
    cr.entry(ex, "FCOM-XY10-LIM-01").update(page="FCOM XY10 p.40", values={"max_demonstrated_crosswind_kt": 30})
    got = cr.example_for(ex, "OMA-10.1.5.2.1-01")
    assert got["section"] == "8.1.3.4" and got["page"] == "120"
    assert ("Lowest MDH", "700 ft") in got["lines"] and ("Ceiling added", "100 ft") in got["lines"]
    assert cr.example_for(ex, "FCOM-AB20-LIM-01")["lines"] == [("Maximum demonstrated crosswind (take-off)",
                                                                 "30 kt")]  # other family name: same FCOM rule
    assert cr.example_for(ex, "OMA-10.1.7-01") is None
    assert cr.example_project(tmp_path, exclude="") is None


def test_rules_tab_example_box_and_data_sheet(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    import pymupdf
    pdf = tmp_path / "example-oma.pdf"
    doc = pymupdf.open()
    for i in range(5):
        doc.new_page().insert_text((72, 72), f"8.1.3.{i} fictional page {i + 1}")
    doc.save(pdf)
    folder = tmp_path / "projects"
    ex = cr.new_project("Example Air")
    ex["oma_pdf"] = str(pdf)
    ex["fleet"] = [{"family": "XY10", "registrations": ["ZZ-EXA"]}]
    cr.entry(ex, "OMA-10.1.5.2.1-01").update(section="8.1.3.3", page="4", values={"min_mdh_ft": 700})
    cr.save(ex, folder)
    cr.save_settings({"example": "Example Air"}, folder)
    cr.save(_project(), folder)
    from setupbuilder.rules_page import RulesPage
    w = RulesPage(folder=folder)
    w.pick.setCurrentIndex(w.pick.findText("Fictional Air"))
    assert w.example and w.example["airline"] == "Example Air"
    for i in range(w.steps.count()):
        if w.steps.item(i).data(Qt.ItemDataRole.UserRole) == "OMA-10.1.5.2.1-01":
            w.steps.setCurrentRow(i)
    texts = " ".join(lab.text() for lab in w.editor_scroll.widget().findChildren(QLabel))
    assert "Example - how Example Air entered it" in texts and "Lowest MDH: <b>700 ft</b>" in texts
    assert "Where to look:" in texts
    assert w.show_example("OMA-10.1.5.2.1-01") and w.pdf.page_no == 3
    assert w.pdf.current_name == "Example: Example Air OM-A"
    w._use_page()  # the example's page is never recorded for the airline
    assert cr.entry(w.project, "OMA-10.1.5.2.1-01").get("page") == ""
    sheet = w.export_sheet(str(tmp_path / "s.xlsx"), quiet=True)
    wb = load_workbook(sheet)
    wb["Weather"].cell(_row(wb["Weather"], "OMA-10.1.5.2.1-01", ("min_mdh_ft",)), cs.C_ALL, 800)
    wb.save(sheet)
    res = w.import_sheet(str(sheet), quiet=True)
    assert res["problems"] == [] and cr.load(cr.project_path("Fictional Air", folder))["rules"][
        "OMA-10.1.5.2.1-01"]["values"]["min_mdh_ft"] == 800
    w.example_pick.setCurrentIndex(w.example_pick.findData(""))
    assert w.example is None and cr.settings(folder)["example"] == ""


def test_delete_airline_and_clean_each_page(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    folder = tmp_path / "projects"
    p = _project()
    p.update(oma_pdf="", oma_title="Fictional OM-A", revision="3", documents=[{"name": "FCOM XY10", "path": "x"}])
    cr.entry(p, "OMA-10.1.5.2.1-01").update(section="8.1", page="4", values={"min_mdh_ft": 700}, checked=True)
    cr.entry(p, "OMA-10.1.7-01").update(section="8.6", page="9")
    cr.save(p, folder)
    cr.save_settings({"example": "Fictional Air"}, folder)
    from setupbuilder.rules_page import RulesPage
    w = RulesPage(folder=folder)
    w.pick.setCurrentIndex(w.pick.findText("Fictional Air"))

    def go(key):
        for i in range(w.steps.count()):
            if w.steps.item(i).data(Qt.ItemDataRole.UserRole) == key:
                w.steps.setCurrentRow(i)
    go("OMA-10.1.5.2.1-01")
    assert w.clean_step("x", lambda q: cr.clean_rule(q, "OMA-10.1.5.2.1-01"), confirm=False)
    saved = cr.load(cr.project_path("Fictional Air", folder))
    assert "OMA-10.1.5.2.1-01" not in saved["rules"] and saved["rules"]["OMA-10.1.7-01"]["page"] == "9"
    assert w.current == "OMA-10.1.5.2.1-01"  # stays on the page that was cleaned
    w.clean_step("x", cr.clean_setup, confirm=False)
    saved = cr.load(cr.project_path("Fictional Air", folder))
    assert saved["airline"] == "Fictional Air" and saved["oma_title"] == "" and saved["documents"] == []
    w.clean_step("x", cr.clean_fleet, confirm=False)
    assert cr.load(cr.project_path("Fictional Air", folder))["fleet"] == []

    assert w.delete_project(confirm=False)
    assert cr.list_projects(folder) == [] and w.project is None
    assert len(list((folder / "deleted").glob("fictional-air-*.json"))) == 1  # kept aside, not destroyed
    assert cr.settings(folder)["example"] == ""
    w._save_timer.timeout.emit()  # a pending autosave cannot bring it back
    assert cr.list_projects(folder) == []


def test_an_answer_in_a_grey_cell_is_reported_not_dropped(tmp_path):
    from openpyxl import load_workbook
    p = cr.new_project("Fictional Air")
    p["fleet"] = [{"family": "XY10", "code": "XY1A", "name": "X", "engine_count": 2, "approach_category": "C",
                   "min_runway_width_m": 45, "registrations": ["ZZ-AAA"]}]
    out = tmp_path / "s.xlsx"
    cs.export_sheet(p, out)
    wb = load_workbook(out)
    ws = wb["Wind"]
    per_type_ref = next(r for r in ws.iter_rows(min_row=2) if str(r[0].value).startswith("FCOM-") and
                        str(r[0].value).endswith("|@ref"))
    per_type_ref[cs.C_ALL - 1].value = "LIM, p.12"  # grey 'All aircraft' cell of a per-type question
    one_answer = next(r for r in ws.iter_rows(min_row=2) if r[0].value == 'OMA-10.3.18.1.8-01|["max_windspeed_kt"]')
    one_answer[cs.C_TYPE0 - 1].value = 50  # grey type cell of a one-answer question
    wb.save(out)
    probs = cs.import_sheet(p, out)["problems"]
    assert any("written in 'All aircraft'" in x for x in probs)
    assert any("written in a type column" in x for x in probs)
