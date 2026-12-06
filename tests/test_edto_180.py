"""EDTO 180 min for 4X-ABI, 4X-BAK, 4X-BAL (operator statement 2026-12-06, OPR-EDTO180-001): step 3 offers EDTO 120,
EDTO 180 and 60 min for them; every other aircraft EDTO 120 and 60 min."""

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def page(tmp_path, monkeypatch):
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.pages import dispatch_flow as df
    from dispatch_assistant.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "e.db"))
    yield win.page("Dispatch Flow")
    win.close()


def _choices(combo):
    return [combo.itemData(i) for i in range(combo.count())]


def _set_reg(p, reg):
    p.reg.setText(reg)
    p._reg_entered()


def test_choices_follow_the_registration(page):
    p = page
    for reg in ("4X-BAK", "4X-BAL", "4X-ABI"):
        _set_reg(p, reg)
        assert _choices(p.edto_kind) == ["EDTO", "EDTO 180", "60 MIN"], reg
    for reg in ("4X-ABS", "4X-ABF", ""):
        _set_reg(p, reg)
        assert _choices(p.edto_kind) == ["EDTO", "60 MIN"], reg


def test_180_row_is_planned_saved_and_flagged_when_not_approved(page):
    p = page
    _set_reg(p, "4X-BAK")
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("EDTO 180"))
    p.edto_in.setText("BIKF"); p.edto_from.setText("0500"); p.edto_to.setText("0700")
    p._add_edto()
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("EDTO"))
    p.edto_in.setText("CYQX"); p.edto_from.setText("0600"); p.edto_to.setText("0800")
    p._add_edto()
    assert p._edto_rows() == [("BIKF", "EDTO", "0500", "0700"), ("CYQX", "EDTO", "0600", "0800")]
    assert p._edto_rows(raw=True)[0][1] == "EDTO 180" and p._edto_minutes() == {"BIKF": 180, "CYQX": 120}
    fl, _ = p.build_flight()
    assert fl.edto_alternates == ["BIKF", "CYQX"] and fl.edto_alternate_minutes == {"BIKF": 180, "CYQX": 120}
    assert p.main.page("EDTO Map").ea_minutes() == 180  # EA circles follow the flight
    # kept with the flight
    st = p.flow_state()
    p.services.repo.get_flow = lambda _fid: st
    assert p.load_flow(1, calculate=False)
    assert p._edto_rows(raw=True)[0][1] == "EDTO 180" and p.edto_table.cellWidget(0, 1).currentData() == "EDTO 180"
    # another aircraft: the 180 choice is not changed silently - marked, and the EDTO check refuses it
    _set_reg(p, "4X-ABS")
    combo = p.edto_table.cellWidget(0, 1)
    assert combo.currentData() == "EDTO 180" and "NOT approved" in combo.currentText()
    assert _choices(p.edto_kind) == ["EDTO", "60 MIN"]
    from dispatch_assistant.engine.flight_engine import _check_edto
    fl, _ = p.build_flight()
    fl.edto_diversion_time_min = 100
    ac = p.services.repo.get_aircraft(fl.aircraft_type)
    r = _check_edto(fl, ac, p.services.repo.load_ruleset(), [])
    assert any("approved for 120 min only" in x for x in r.reasons)
