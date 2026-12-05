"""60-min en-route airports (not EDTO) in step 3 (operator 2026-12-05): type drop-down in each row, flight plan RALT
airports typed from the route, and 'Suggest 60-min airports...'."""

from datetime import datetime, timedelta, timezone

import pytest

from dispatch_assistant.core.enums import Status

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


def _approve(p, codes):
    from dispatch_assistant.data.approval_list import ApprovalEntry, validate
    p.services.repo.store_approval_list("A330", validate([ApprovalEntry(i, c, "") for i, c in enumerate(codes, 1)]),
                                        "T", "x", "0")


def test_type_can_be_changed_in_the_row_and_is_kept(page):
    p = page
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("EDTO"))
    p.edto_in.setText("BIKF"); p.edto_from.setText("0500"); p.edto_to.setText("0700")
    p._add_edto()
    assert p._edto_rows() == [("BIKF", "EDTO", "0500", "0700")]
    combo = p.edto_table.cellWidget(0, 1)
    combo.setCurrentIndex(combo.findData("60 MIN"))
    assert p._edto_rows() == [("BIKF", "60 MIN", "0500", "0700")]
    assert ("BIKF", "60 MIN") in p._flight_airports()  # approach table follows the type
    fl, _ = p.build_flight()
    assert fl.enroute_alternates == ["BIKF"] and fl.edto_alternates == [] and "BIKF" in fl.enroute_alternate_windows
    st = p.flow_state()
    p.services.repo.get_flow = lambda _fid: st  # reopened from the Dashboard
    assert p.load_flow(1, calculate=False)
    assert p._edto_rows() == [("BIKF", "60 MIN", "0500", "0700")]
    assert p.edto_table.cellWidget(0, 1).currentData() == "60 MIN"


AFP_LAND = "(FPL-ISR301-IS\n-A332/H-S/C\n-LLBG0800\n-N0459F340 DCT\n-LGAV0150 LGTS\n-DOF/261117 RALT/LCLK LGRP)"
AFP_ATLANTIC = ("(FPL-ISR971-IS\n-A332/H-S/C\n-LLBG2230\n-N0459F340 DAFNA DCT 60N020W DCT BOS\n"
                "-KJFK1139 KBOS\n-DOF/261117 RALT/BIKF CYYT)")


def test_flight_plan_ralt_typed_from_the_route(page):
    p = page
    # no authorised list: the EDTO part cannot be worked out -> EDTO (stricter), with the reason
    p.afp.setPlainText(AFP_LAND)
    assert p.fill_from_afp() == []
    assert [r[1] for r in p._edto_rows()] == ["EDTO", "EDTO"]
    assert "not checked" in p.afp_note.text()
    # route over land, everywhere within 60 min of an authorised airport -> 60 min (not EDTO)
    _approve(p, ["LLBG", "LCLK", "LGRP", "LGAV", "LGTS"])
    p.edto_table.setRowCount(0)
    assert p.fill_from_afp() == []
    assert p._edto_rows() == [("LCLK", "60 MIN", "", ""), ("LGRP", "60 MIN", "", "")]
    assert "set as 60 min (not EDTO)" in p.afp_note.text() and "60-min WX windows" in p.afp_note.text()
    # North Atlantic: the route has an EDTO part -> EDTO
    p.edto_table.setRowCount(0)
    p.afp.setPlainText(AFP_ATLANTIC)
    assert p.fill_from_afp() == []
    assert [r[1] for r in p._edto_rows()] == ["EDTO", "EDTO"]
    assert "has an EDTO part" in p.afp_note.text()


def test_calculate_suggests_60min_airports_and_keeps_the_type(page):
    """A 60-min airport below minima after Calculate opens 'Suggest 60-min airports' (60 min distance of the route);
    the chosen one takes its row as a 60-min airport with its WX window."""
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.core.models import AirportInfo, ApproachChart, ChartMinima
    p = page
    s = p.services
    s.repo.save_airport_header(AirportInfo("LGRP", "LGRP"))
    s.repo.save_chart(ApproachChart("LGRP", "07", "ILS", "CAT I", approach_lighting="FULL", chart_ref="TEST",
                                    minima=[ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")]))
    _approve(p, ["LGRP", "LCLK", "LCPH", "LGAV", "LGIR"])
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=4)
    p.dep.setText("LLBG"); p.dest.setText("LGAV")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("60 MIN"))
    p.edto_in.setText("LGRP"); p.edto_from.setText(f"{std:%H%M}"); p.edto_to.setText(f"{sta:%H%M}")
    p._add_edto()
    p._refresh_airports()
    r = next(i for i in range(p.ap_table.rowCount()) if p.ap_table.item(i, 0).text() == "LGRP")
    p.ap_table.cellWidget(r, 2).setCurrentIndex(1)
    vt = f"{now - timedelta(hours=1):%d%H}/{now + timedelta(hours=27):%d%H}"
    p.wx.setPlainText(f"TAF LGRP {now - timedelta(hours=1):%d%H%M}Z {vt} 09018KT 0200 FG VV001=")
    p.run()
    lgrp = next(x for x in p.rows if x.icao == "LGRP")
    assert lgrp.role == "60 MIN" and lgrp.status == Status.INVALID
    dlg = p._suggest_dlg
    assert dlg.roles == ("60 MIN",) and dlg.replace == ("LGRP",) and "60-min airport" in dlg.info.text()
    assert dlg.windowTitle() == "Suggest 60-min airports"
    codes = [x.candidate.icao for x in dlg.checked]
    assert "LGRP" not in codes and codes and all(x.candidate.role == "60 MIN" for x in dlg.checked)
    assert all(x.status != Status.VALID for x in dlg.checked)  # nothing downloaded in tests
    # result panel button
    p.select_airport(next(i for i, x in enumerate(p.rows) if x.icao == "LGRP"))
    assert p.d_find.text() == "Find a new 60-min airport..."
    p.d_find.click()
    d2 = p._suggest_dlg
    assert d2.roles == ("60 MIN",) and "Replace 60-min airport LGRP" in d2.info.text()
    d2.show_all.setChecked(True)
    pick = d2.suggestions[0].candidate.icao
    d2.table.selectRow(0)
    assert d2.add_selected() == [f"{pick} (replaces LGRP, its WX window kept)"]
    assert p._edto_rows() == [(pick, "60 MIN", f"{std:%H%M}", f"{sta:%H%M}")]


def test_suggest_60min_button_adds_as_60min(page, monkeypatch):
    from dispatch_assistant.engine.edto_suggest import Candidate, Suggestion
    from dispatch_assistant.ui.edto_suggest_dialog import add_to_flow
    p = page
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("EDTO"))
    s = Suggestion(Candidate("LCLK", "", 34.9, 33.6, 20, role="60 MIN"), Status.CONDITIONAL, Status.CONDITIONAL, "x")
    assert add_to_flow(p, [s], None) == ["LCLK"]
    assert p._edto_rows() == [("LCLK", "60 MIN", "", "")]
    assert p.edto_kind.currentData() == "EDTO"  # the dispatcher's choice in the add row is restored
    assert p.suggest60_btn.text() == "Suggest 60-min airports..."
