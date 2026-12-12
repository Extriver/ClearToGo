"""Security test 2026-12-11: hostile cells in a returned data sheet and damaged rules files. Fictional airline."""

import pytest
from openpyxl import load_workbook

from setupbuilder import ctg_rules as cr
from setupbuilder import ctg_sheet as cs


def _project() -> dict:
    p = cr.new_project("Fictional Air")
    p["fleet"] = [{"family": "XY10", "code": "", "name": "", "engine_count": None, "approach_category": "",
                   "min_runway_width_m": None, "registrations": []}]
    return p


def test_text_starting_with_equals_is_never_exported_as_a_formula(tmp_path):
    p = _project()
    evil = '=HYPERLINK("http://example.invalid/x","Click")'
    p["reminders"] = [{"text": evil, "ref": "", "airports": [], "countries": [], "roles": [], "aircraft": [],
                       "edto_only": False}]
    f = tmp_path / "sheet.xlsx"
    cs.export_sheet(p, f)
    ws = load_workbook(f)[cs.REM_SHEET]
    cell = next(c for row in ws.iter_rows() for c in row if c.value == evil)
    assert cell.data_type == "s"
    # and it round-trips as text
    q = _project()
    cs.import_sheet(q, f)
    assert q["reminders"][0]["text"] == evil


def test_a_registration_must_look_like_one(tmp_path):
    f = tmp_path / "sheet.xlsx"
    cs.export_sheet(_project(), f)
    wb = load_workbook(f)
    ac = wb["3 Aircraft"]
    ac.cell(2, 1).value, ac.cell(2, 2).value = "=cmd|' /C calc'!A0", "XY10"
    ac.cell(2, 1).data_type = "s"  # typed as text by the airline (a formula would arrive empty: data_only)
    ac.cell(3, 1).value, ac.cell(3, 2).value = "ZZ-AAA", "XY10"
    wb.save(f)
    p = _project()
    res = cs.import_sheet(p, f)
    assert any("is not a registration" in x for x in res["problems"])
    assert p["fleet"][0]["registrations"] == ["ZZ-AAA"]


@pytest.mark.parametrize("data", [
    {"format": cr.PACK_FORMAT, "aircraft": [5]},
    {"format": cr.PACK_FORMAT, "rules": [{"rule_id": "OMA-REM-001", "parameters": [1]}]},
    {"format": cr.PACK_FORMAT, "rules": [{"rule_id": "OMA-2.3.3-01", "parameters": {"XY1A": 5}}],
     "aircraft": [{"code": "XY10", "oma_family": "XY1A"}]},
])
def test_a_damaged_rules_file_is_refused_with_a_message(data):
    with pytest.raises(ValueError, match="damaged"):
        cr.project_from_pack(data, "Fictional Air")
