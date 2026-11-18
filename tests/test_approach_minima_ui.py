"""Approach Minima Database page and its use in the EDTO table (headless). Fictional airport / minima only."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _enter_ils(page, dh="200", rvr="550"):
    from dispatch_assistant.ui.pages.approach_db import C_DH, C_RVR
    page._new_chart()
    page.c_rwy.setText("27")
    page.c_type.setCurrentText("ILS")
    page.c_ref.setText("11-1")
    page.c_date.setText("01 JAN 26")
    page.c_light.setCurrentIndex(page.c_light.findData("HI"))
    page.c_als.setCurrentIndex(page.c_als.findData("FULL"))
    page.min_table.item(2, C_DH).setText(dh)  # row 2 = CAT C
    page.min_table.item(2, C_RVR).setText(rvr)


def test_approach_minima_page_and_edto_selection(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.core.enums import CheckCategory
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.pages import approach_db as adb
    from dispatch_assistant.ui.pages import flight_assessment as fa_mod
    from dispatch_assistant.ui.pages.flight_assessment import C_APP, C_DH, C_MIN, C_VIS
    from dispatch_assistant.ui.services import Services

    warnings = []
    monkeypatch.setattr(adb.QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    monkeypatch.setattr(fa_mod.QMessageBox, "information", lambda *a, **k: None)
    services = Services(tmp_path / "apdb.db")
    win = MainWindow(services)
    win.navigate("Approach Minima")
    page = win.page("Approach Minima")

    # airport with region -> default units
    page._new_airport()
    page.icao.setText("XEDA")
    page.name.setText("TEST FIELD (FICTIONAL)")
    page.country.setText("Testland")
    page.region.setCurrentText("United States")
    assert (page.vis_unit.currentText(), page.rvr_unit.currentText()) == ("SM", "FT")
    page.region.setCurrentText("Europe")
    assert (page.vis_unit.currentText(), page.rvr_unit.currentText()) == ("M", "M")
    page.rvr_unit.setCurrentText("FT")  # region is a default only - any unit may be chosen
    page.rvr_unit.setCurrentText("M")
    assert page.save_airport()
    assert "XEDA" in [page.ap_table.item(r, 0).text() for r in range(page.ap_table.rowCount())]

    # invalid entry is rejected and nothing is saved
    _enter_ils(page, dh="abc")
    assert page.save_chart() is None and warnings
    # valid ILS RWY 27, CAT C: DH 200, RVR 550 m
    _enter_ils(page)
    cid = page.save_chart()
    assert cid and page.ch_table.rowCount() == 1
    a = services.repo.get_airport("XEDA")
    m = a.charts[0].minima_for("C")
    assert (a.ops_region, m.dh_ft, m.rvr_value, m.rvr_unit) == ("EUROPE", 200, "550", "M")
    assert a.charts[0].verification_due
    page.load_chart(a.charts[0])
    page._mark_verified()
    assert not services.repo.get_airport("XEDA").charts[0].verification_due
    # filters
    page.search.setText("ZZZZ")
    assert page.ap_table.rowCount() == 0
    page.search.setText("XED")
    assert page.ap_table.rowCount() == 1

    # EDTO table: saved approach offered and selected, minima filled from the database
    p = win.page("Flight Assessment")
    win.navigate("Flight Assessment")
    p.dep.setCurrentText("LLBG")
    p.dest.setCurrentText("KJFK")
    # times relative to now (a fixed date goes stale: the engine compares with the real clock)
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=14)
    e1, e2 = std + timedelta(hours=5), std + timedelta(hours=7)
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.registration.setText("4X-BAK")
    from PySide6.QtCore import Qt
    p.aircraft.setCurrentIndex(p.aircraft.findText("A330", Qt.MatchFlag.MatchContains))
    p.edto.setChecked(True)
    p.edto_time.setValue(110)
    p.edto_alt.setCurrentText("XEDA")
    p.edto_early.setText(f"{e1:%H%M}")
    p.edto_late.setText(f"{e2:%H%M}")
    p._add_edto_alt()
    t = p.edto_table
    assert t.cellWidget(0, C_APP).currentText().startswith("ILS RWY 27")
    assert t.item(0, C_DH).text() == "200" and t.item(0, C_VIS).text() == "RVR 550 M"
    assert t.item(0, C_MIN).text() == "400/R1350"
    info = p.edto_info.toPlainText()
    assert "Region: Europe" in info and "TAF visibility >= 900 m" in info and "published CAT C: DH 200 ft" in info
    f = p._collect_flight()
    snap = f.edto_alternate_minima["XEDA"]
    assert snap["chart_id"] == cid and snap["vis_kind"] == "RVR" and snap["lighting_class"] == "HI"

    # assessment: TAF visibility 900 m x 1.5 = RVR 1350 m -> meets; 800 m -> NO-GO
    for vis, expect in (("0900", "GO for EDTO"), ("0800", "NO-GO for EDTO")):
        v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
        taf = f"TAF XEDA {v0:%d%H%M}Z {v0:%d%H}/{v1:%d%H} 27008KT {vis} BR BKN010="
        p.data["XEDA"] = {"metar": "", "taf": taf,
                          "notam": "NIL"}
        p.current_icao = None
        p.run_assessment()
        e = next(c for c in p.last_assessment.flight_checks if c.category == CheckCategory.EDTO)
        assert e.reasons[0].startswith(expect), e.reasons
        assert any(r.startswith("XEDA checks: Weather") for r in e.reasons)
    win.close()


def test_new_airport_autofill_from_reference(qapp, tmp_path):
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    win = MainWindow(Services(tmp_path / "af.db"))
    page = win.page("Approach Minima")
    page._new_airport()
    page.icao.setText("CYYR")
    page._icao_entered()
    assert page.country.text() == "CA" and "Goose Bay" in page.name.text()
    assert page.region.currentText() == "Canada" and page.vis_unit.currentText() == "SM"
    win.close()
