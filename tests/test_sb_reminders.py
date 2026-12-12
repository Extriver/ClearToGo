"""Reminders: OM-A requirements ClearToGo cannot compute, shown to the dispatcher to confirm."""
import json
import os

import pytest

from setupbuilder import ctg_rules as cr
from tests.test_sb_ctg_rules import _ctg, _fictional


def test_typed_reminders_are_read_and_wrong_cells_listed():
    rem, probs = cr.parse_reminder({"text": "  Check  the  de-icing  arrangement ", "ref": "8.2.4, p.310",
                                    "airports": "xdma; XDMB", "roles": "Dest, take-off alternate",
                                    "aircraft": "xy10", "edto_only": "yes"})
    assert probs == []
    assert rem == {"text": "Check the de-icing arrangement", "ref": "8.2.4, p.310", "airports": ["XDMA", "XDMB"],
                   "countries": [], "aircraft": ["XY10"], "roles": ["DESTINATION", "TAKEOFF_ALTERNATE"],
                   "edto_only": True}
    assert cr.parse_reminder(cr.reminder_cells(rem))[0] == rem  # typed back the same
    assert "destination / take-off alternate at XDMA, XDMB, XY10 only, EDTO flights only" in cr.reminder_scope(rem)
    assert cr.reminder_scope({"text": "x"}) == "Shown: once per flight"
    _r, probs = cr.parse_reminder({"text": "", "airports": "XD", "roles": "gate", "edto_only": "maybe"})
    assert len(probs) == 4  # role, ICAO, EDTO answer, empty text: never guessed


def test_reminders_go_in_the_rules_file_and_clearToGo_accepts_them():
    p = _fictional()
    p["reminders"] = [{"text": "Crew briefing for special airport", "ref": "8.1.2, p.201", "airports": ["XDMA"],
                       "countries": [], "roles": [], "aircraft": ["XY10"], "edto_only": False},
                      {"text": "Whole-flight reminder", "ref": "", "airports": [], "countries": [], "roles": [],
                       "aircraft": ["AB99"], "edto_only": False}]
    probs = cr.problems(p)
    assert "Reminder 2: the OM-A section is missing." in probs
    assert "Reminder 2: aircraft type AB99 is not in step 2." in probs
    p["reminders"][1].update(ref="3.1", aircraft=[])
    assert cr.problems(p) == []
    pack = cr.export_pack(p)
    by = {r["rule_id"]: r for r in pack["rules"]}
    r1 = by["OMA-REM-001"]
    assert r1["section"] == "8.1.2" and "PDF p.201" in r1["notes"] and r1["verification_status"] == "DRAFT"
    assert r1["parameters"]["airports"] == ["XDMA"] and r1["aircraft_types"] == ["XY10"]
    assert by["OMA-REM-002"]["aircraft_types"] == ["ALL"]
    back = cr.project_from_pack(json.loads(json.dumps(pack)), "Fictional Air")
    assert [r["text"] for r in back["reminders"]] == ["Crew briefing for special airport", "Whole-flight reminder"]
    assert back["reminders"][0]["ref"].startswith("8.1.2") and "201" in back["reminders"][0]["ref"]
    _ctg()
    from cleartogo.rules import oma_pack
    parsed = {r.rule_id: r for r in oma_pack.parse_pack(json.loads(json.dumps(pack))).rules}
    assert parsed["OMA-REM-001"].parameters["airports"] == ["XDMA"]
    cr.clean_reminders(p)
    assert p["reminders"] == [] and not any(r.startswith("OMA-REM-") for r in
                                            (x["rule_id"] for x in cr.export_pack(p)["rules"]))


def test_reminders_step_in_the_program(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QTableWidgetItem
    from setupbuilder.rules_page import RulesPage
    app = QApplication.instance() or QApplication([])  # noqa: F841
    cr.save(_fictional(), tmp_path)
    page = RulesPage(None, folder=tmp_path)
    page.reload_projects(select="Fictional Air")
    row = next(i for i in range(page.steps.count()) if page.steps.item(i).data(0x0100) == "reminders")
    page.steps.setCurrentRow(row)
    page._rem_row({})
    t = page.rem_table
    for col, text in enumerate(["Check the parking stand", "8.3, p.44", "XDMA", "", "Destination", "", ""]):
        t.setItem(0, col, QTableWidgetItem(text))
    assert page.project["reminders"][0]["roles"] == ["DESTINATION"]
    assert "destination at XDMA" in page.rem_msg.text()
    t.setItem(0, 4, QTableWidgetItem("gate"))
    assert "not an airport role" in page.rem_msg.text()


def test_reminders_travel_in_the_data_sheet(tmp_path):
    from openpyxl import load_workbook
    from setupbuilder import ctg_sheet
    p = _fictional()
    out = tmp_path / "sheet.xlsx"
    ctg_sheet.export_sheet(p, out)
    wb = load_workbook(out)
    ws = wb[ctg_sheet.REM_SHEET]
    for col, v in enumerate(["Daylight operations only", "8.1.3, p.210", "XDMA", "", "Destination, alternate",
                             "", "No"], start=1):
        ws.cell(2, col, v)
    for col, v in enumerate(["Bad one", "", "XD", "", "gate", "", ""], start=1):
        ws.cell(3, col, v)
    wb.save(out)
    res = ctg_sheet.import_sheet(p, out)
    assert res["reminders"] == 2
    assert p["reminders"][0] == {"text": "Daylight operations only", "ref": "8.1.3, p.210", "airports": ["XDMA"],
                                 "countries": [], "aircraft": [], "roles": ["DESTINATION", "DESTINATION_ALTERNATE"],
                                 "edto_only": False}
    assert any("Reminders row 3" in x and "ICAO" in x for x in res["problems"])
    assert any("Reminders row 3" in x and "'gate'" in x for x in res["problems"])
    ctg_sheet.export_sheet(p, out)  # exported again: the reminders are in it
    assert load_workbook(out)[ctg_sheet.REM_SHEET].cell(2, 1).value == "Daylight operations only"
    keep = list(p["reminders"])
    ws = (wb := load_workbook(out))[ctg_sheet.REM_SHEET]
    for r in range(2, 6):
        for c in range(1, 8):
            ws.cell(r, c).value = None
    wb.save(out)
    ctg_sheet.import_sheet(p, out)
    assert p["reminders"] == keep  # an empty sheet changes nothing
