"""Flight package EDTO page ('CRITICAL FUEL SCENARIO') -> step 3 airports and windows (operator 2026-12-24).
FICTIONAL page in the same layout (made-up point, figures and the X*** demo airport)."""

import pytest
from PySide6 import QtWidgets

from cleartogo.parsers.edto_page import parse_edto_page


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PAGE = """$B
CRITICAL FUEL SCENARIO        APPL RULE ETOPS 60/180 TAS 400/400
XYZXYZ 60MIN N55 10.0/W030 00.5
ALTN  GCD   FL   WIND    TMP   RF/SRP    MINF    TME     WX WNDW
BIKF  300   100  090/010 M10    30000    9000   1.05   0500-0700
XDMB  800   100  300/030 M20    12000   18000   2.30   0610-0915
RMK MINF INCL APU / ENG ANTI ICE 3.0 PC
B
"""


def test_page_is_read():
    p = parse_edto_page("OFP page 1 ...\n\n" + PAGE + "\nNOTAMS ...")   # found inside a whole package
    assert (p.threshold_min, p.max_diversion_min, p.tas) == (60, 180, "400/400")
    assert p.points == ["XYZXYZ 60MIN N55 10.0/W030 00.5"]
    assert [(a.icao, a.window_from, a.window_to) for a in p.airports] == [("BIKF", "0500", "0700"),
                                                                         ("XDMB", "0610", "0915")]
    assert p.airports[1].minf == 18000 and p.airports[1].temp == "M20" and p.airports[1].time == "2.30"
    assert p.remarks == ["MINF INCL APU / ENG ANTI ICE 3.0 PC"] and p.problems == []


def test_unreadable_lines_are_reported_never_guessed():
    bad = PAGE.replace("0610-0915", "0610-2575").replace("BIKF  300", "BIKF  3O0")
    p = parse_edto_page(bad)
    assert p.airports == []
    assert any("airport line not read: BIKF" in x for x in p.problems)
    assert any("not a valid time" in x for x in p.problems)
    assert parse_edto_page("no such page").problems == ["no 'CRITICAL FUEL SCENARIO' block found"]


def test_same_airport_with_two_windows_is_flagged():
    two = PAGE + PAGE.replace("0500-0700", "0530-0730")
    p = parse_edto_page(two)
    assert [a.icao for a in p.airports] == ["BIKF", "XDMB"]
    assert any("BIKF appears twice with different windows" in x for x in p.problems)


def test_import_fills_step_3_and_replaces_windows(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)      # BIKF and CYYR already listed with other windows
    f = tmp_path / "package.txt"
    f.write_text(PAGE, encoding="utf-8")
    problems = p.import_edto_page(path=str(f))
    rows = {r[0]: r for r in p._edto_rows(raw=True)}
    assert rows["BIKF"][2:] == ("0500", "0700")                 # window replaced
    assert rows["XDMB"] == ("XDMB", "EDTO 180", "0610", "0915")  # added, type from the rule
    assert "CYYR" in rows                                       # other airports stay
    note = p.edto_page_note.text()
    assert not p.edto_page_note.isHidden() and "package.txt" in note and "XYZXYZ 60MIN" in note
    assert "MINF 18000" in note and "EDTO 60/180 min" in note
    assert isinstance(problems, list)
    # saved with the flight and cleared by 'Clear all'
    assert p.flow_state()["edto_page_note"] == note
    p.clear_edto()
    assert p.edto_page_note.isHidden() and p._edto_rows() == []
    win.close()


def test_rule_120_gives_edto_120(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    p.clear_edto()
    p.import_edto_page(text=PAGE.replace("60/180", "60/120"))
    assert {r[1] for r in p._edto_rows(raw=True)} == {"EDTO"}
    win.close()
