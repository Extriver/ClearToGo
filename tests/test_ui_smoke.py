"""Headless UI smoke test: builds the main window, visits every page and runs the demo workflow."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app


def test_main_workflow(qapp, tmp_path):
    from dispatch_assistant.ui.main_window import NAV, MainWindow
    from dispatch_assistant.ui.services import Services
    from dispatch_assistant.ui.theme import STYLESHEET

    qapp.setStyleSheet(STYLESHEET)
    services = Services(tmp_path / "ui.db")
    win = MainWindow(services)
    win.show()
    for name, _ in NAV:
        win.navigate(name)
        qapp.processEvents()

    page = win.page("Flight Assessment")
    win.navigate("Flight Assessment")
    page.load_demo()
    assert page.flight_no.text() == "DMO101"
    assert page.data_airport.count() == 4
    page.run_assessment()
    fa = page.last_assessment
    assert fa is not None and len(fa.airports) == 4
    assert page.tree.topLevelItemCount() == 5
    assert "DMO101" in page.browser.toPlainText()

    win.navigate("Dashboard")
    dash = win.page("Dashboard")
    assert dash.recent.rowCount() == 1
    assert dash.attention.count() > 0 and dash.attention.itemWidget(dash.attention.item(0)) is not None

    win.navigate("Assessment History")
    hist = win.page("Assessment History")
    assert hist.table.rowCount() == 1

    # NOTAM and weather tools
    win.navigate("NOTAM Analysis")
    npage = win.page("NOTAM Analysis")
    npage.input.setPlainText("A0001/26 NOTAMN\nQ) XDZZ/QMRLC/IV/NBO/A/000/999/\nA) XDMA B) 2601010000 C) PERM\n"
                             "E) RWY 09/27 CLSD")
    npage.analyse()
    assert npage.table.rowCount() == 1

    win.navigate("Weather")
    w = win.page("Weather")
    w.input.setPlainText("METAR XDMA 161150Z 25008KT 9999 FEW030 18/09 Q1015")
    w.decode()
    assert "Wind" in w.output.toPlainText()
    win.close()


def sel(t, row, cat):
    combo = t.cellWidget(row, 3)
    combo.setCurrentIndex(combo.findData(f"manual:{cat}"))


def test_edto_alternate_entry(qapp, tmp_path):
    from datetime import datetime, timezone
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services

    win = MainWindow(Services(tmp_path / "edto.db"))
    p = win.page("Flight Assessment")
    p.std.setDateTime(QDateTime(QDate(2026, 11, 16), QTime(22, 0)))
    p.sta.setDateTime(QDateTime(QDate(2026, 11, 17), QTime(4, 0)))
    p.edto.setChecked(True)
    p.edto_alt.setCurrentText("BIKF")
    p.edto_early.setText("2330")
    p.edto_late.setText("0115")  # after midnight
    p._add_edto_alt()
    f = p._collect_flight()
    assert f.edto_alternates == ["BIKF"] and f.edto_alternate_windows == {"BIKF": [90, 195]}
    from dispatch_assistant.ui.pages.flight_assessment import C_APP, C_DH, C_MIN, C_RWY, C_VIS
    t = p.edto_table
    assert t.item(0, 1).text() == "2330" and t.item(0, 2).text() == "0115"
    assert t.item(0, C_MIN).text() == "-"
    # minima typed in the table -> EDTO minima calculated with the OM-A increment
    sel(t, 0, "NPA")
    t.item(0, C_RWY).setText("26")
    t.item(0, C_DH).setText("400")
    t.item(0, C_VIS).setText("1600")
    assert t.item(0, C_MIN).text() == "800/3100"
    sel(t, 0, "CAT I")
    # manual entry, lighting class not entered -> lights serviceable, full facilities (OPR-LGT-001): CAT I floor
    # 800 m + 4 x 200 m (DH 400 = 4 x 50 ft above 200 ft, note 4) = 1600 m = published 1600 m, then EDTO + 800 m
    assert t.item(0, C_MIN).text() == "600/2400"
    sel(t, 0, "CIRCLING")  # Israir circling first: MDH 1000 + 500 ft, 5000 m; then EDTO + 400 ft / + 1500 m
    assert t.item(0, C_MIN).text() == "1900/6500"
    sel(t, 0, "NPA")
    f = p._collect_flight()
    m = f.edto_alternate_minima["BIKF"]
    assert (m["approach"], m["runway"], m["min_ft"], m["vis_m"], m["vis_kind"]) == ("NPA", "26", 400, 1600, "VIS")
    # second alternate, window edited directly in the table
    p.edto_alt.setCurrentText("CYYR")
    p._add_edto_alt()
    t.item(1, 1).setText("0000")
    t.item(1, 2).setText("0200")
    assert p._collect_flight().edto_alternate_windows["CYYR"] == [120, 240]
    t.selectRow(1)
    p._remove_edto_alt()
    assert t.rowCount() == 1
    win.close()


def test_paste_briefing_distributes(qapp, tmp_path, monkeypatch):
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.pages import flight_assessment as fa_mod
    from dispatch_assistant.ui.services import Services

    monkeypatch.setattr(fa_mod.QMessageBox, "information", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "brief.db"))
    p = win.page("Flight Assessment")
    p.dep.setCurrentText("LLBG")
    p.dest.setCurrentText("LCLK")
    text = ("METAR LLBG 161150Z 29012KT 9999 FEW030 22/12 Q1014 NOSIG=\n"
            "TAF LCLK 161100Z 1612/1712 24010KT 9999 SCT025=\n\n"
            "B0010/26 NOTAMN\nQ) LCCC/QICAS/I/NBO/A/000/999/\nA) LCLK B) 2611150000 C) 2611250000\nE) ILS RWY 22 U/S")
    msg = p.apply_briefing(text)
    assert "LLBG: METAR" in msg and "LCLK: TAF, NOTAM" in msg
    assert p.data["LLBG"]["metar"].startswith("METAR LLBG")
    assert "ILS RWY 22" in p.data["LCLK"]["notam"] and p.data["LCLK"]["metar"] == ""
    win.close()


def test_std_sta_and_auto_alternate_window(qapp, tmp_path):
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services

    win = MainWindow(Services(tmp_path / "alt.db"))
    p = win.page("Flight Assessment")
    p.std.setDateTime(QDateTime(QDate(2026, 11, 16), QTime(10, 0)))
    p.sta.setDateTime(QDateTime(QDate(2026, 11, 16), QTime(22, 0)))
    p.alt_combo.setCurrentText("KBOS")
    p._add_alternate()
    # no estimates: schedule used, ETD/ETA mirror STD/STA, ALTN window = STA +/- 1 h
    f = p._collect_flight()
    assert f.times_basis == "STD/STA" and f.eta.hour == 22 and f.std.hour == 10
    assert "validity 2100Z - 2300Z" in p.alt_list.item(0).text() and "STA" in p.alt_list.item(0).text()
    # ETD/ETA entered: they take over and the ALTN window follows the ETA
    p.use_est.setChecked(True)
    p.eta.setDateTime(QDateTime(QDate(2026, 11, 16), QTime(22, 30)))
    f = p._collect_flight()
    assert f.times_basis == "ETD/ETA" and f.eta.minute == 30 and f.sta.minute == 0
    assert "validity 2130Z - 2330Z" in p.alt_list.item(0).text()
    win.close()


def test_layout_fits_scaled_screens(qapp, tmp_path):
    """Window must fit ~1280 px logical width (1920 px at 150 % scaling); form never scrolls sideways."""
    from PySide6.QtWidgets import QScrollArea
    from dispatch_assistant.ui.main_window import NAV, MainWindow
    from dispatch_assistant.ui.services import Services
    from dispatch_assistant.ui.theme import STYLESHEET

    qapp.setStyle("Fusion")  # same style as the application (ui/app.py)
    qapp.setStyleSheet(STYLESHEET)
    win = MainWindow(Services(tmp_path / "lay.db"))
    win.show()
    p = win.page("Flight Assessment")
    p.load_demo()
    p.edto.setChecked(True)
    for name, _ in NAV:
        win.navigate(name)
        qapp.processEvents()
        assert win.minimumSizeHint().width() <= 1240, name
    win.navigate("Flight Assessment")
    sa = p.findChild(QScrollArea)
    sa.horizontalScrollBar().setValue(50)
    assert sa.horizontalScrollBar().value() == 0
    win.close()


def test_several_tafs_in_one_box_are_redistributed(qapp, tmp_path, monkeypatch):
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.pages import flight_assessment as fa_mod
    from dispatch_assistant.ui.services import Services

    monkeypatch.setattr(fa_mod.QMessageBox, "information", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "red.db"))
    p = win.page("Flight Assessment")
    p.dep.setCurrentText("LLBG")
    p.dest.setCurrentText("LCLK")
    p.alt_combo.setCurrentText("LGAV")
    p._add_alternate()
    p.data_airport.setCurrentText("LLBG")
    p.taf_edit.setPlainText("TAF LLBG 161100Z 1612/1718 29010KT 9999 FEW030=\n"
                            "TAF LCLK 161100Z 1612/1712 24010KT 9999 SCT025=\n"
                            "TAF LGAV 161100Z 1612/1718 03012KT CAVOK=")
    notes = p.redistribute_weather()
    assert notes and p.data["LLBG"]["taf"].startswith("TAF LLBG")
    assert p.data["LCLK"]["taf"].startswith("TAF LCLK") and p.data["LGAV"]["taf"].startswith("TAF LGAV")
    assert p.redistribute_weather() == []  # already sorted - nothing to do

    w = win.page("Weather")
    w.input.setPlainText("TAF LLBG 161100Z 1612/1718 29010KT 9999 FEW030=\nMETAR LGAV 161150Z 03012KT CAVOK 18/05 Q1020=")
    w.decode()
    assert "2 reports decoded" in w.output.toPlainText()
    win.close()


def test_application_icon():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    from dispatch_assistant.ui.app import ICON, app_icon
    assert ICON.exists()
    icon = app_icon()
    assert not icon.isNull()
    sizes = {s.width() for s in icon.availableSizes()}
    assert {16, 32, 48, 256} <= sizes
