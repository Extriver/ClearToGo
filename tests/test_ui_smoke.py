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
    from cleartogo.ui.main_window import NAV, MainWindow
    from cleartogo.ui.services import Services
    from cleartogo.ui.theme import STYLESHEET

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
    assert dash.flows.rowCount() == 0 and not dash.empty_lbl.isHidden()  # no saved Dispatch Flow flight
    win.navigate("Reference")  # rules waiting / information required moved here (redesign 2026-12-24)
    ref = win.page("Reference")
    assert ref.required.count() > 0 and "pending OM-A content" in ref.rules_lbl.text()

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
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services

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
    from cleartogo.ui.pages.flight_assessment import C_APP, C_DH, C_MIN, C_RWY, C_VIS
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
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import flight_assessment as fa_mod
    from cleartogo.ui.services import Services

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
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services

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
    from cleartogo.ui.main_window import NAV, MainWindow
    from cleartogo.ui.services import Services
    from cleartogo.ui.theme import STYLESHEET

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
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import flight_assessment as fa_mod
    from cleartogo.ui.services import Services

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
    from cleartogo.ui.app import ICON, app_icon
    assert ICON.exists()
    icon = app_icon()
    assert not icon.isNull()
    sizes = {s.width() for s in icon.availableSizes()}
    assert {16, 32, 48, 256} <= sizes


def test_taskbar_icon_properties_never_raise(qapp):
    """Taskbar icon (operator 2026-12-04): the window carries its app ID / icon / start command so Windows shows
    the real icon instead of a placeholder. Cosmetic: it must never raise; on Windows it should succeed."""
    import sys
    from PySide6.QtWidgets import QWidget
    from cleartogo.ui.app import windows_taskbar_icon
    w = QWidget()
    w.show()
    ok = windows_taskbar_icon(w)
    w.close()
    assert ok is (sys.platform == "win32") or ok is False


def test_weather_page_imports_taf_metar_file(qapp, tmp_path):
    """Weather tab (operator 2026-12-04): TAFs / METARs imported from a text file, added to the box and decoded."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "wx.db"))
    win.navigate("Weather")
    w = win.page("Weather")
    f = tmp_path / "wx.txt"
    f.write_text("METAR XAAA 041050Z 27010KT 9999 FEW030 15/08 Q1015\n"
                 "TAF XAAA 041100Z 0412/0512 27010KT 9999 FEW030\n"
                 "TAF XBBB 041100Z 0412/0512 20008KT 6000 BKN015\n", encoding="utf-8")
    assert w.import_file(str(f)) == (2, 1)
    assert "XBBB" in w.input.toPlainText() and "3 reports decoded" in w.output.toPlainText()
    assert w.import_file(str(f)) == (2, 1)  # a second file is added below the first
    assert w.input.toPlainText().count("TAF XBBB") == 2
    win.close()


def test_fetch_metars_parses_answer_and_never_raises():
    import io
    import json
    from cleartogo.online.taf_fetch import fetch_metars
    seen = []

    def opener(req, timeout):
        seen.append((req.full_url, req.get_header("User-agent")))
        return io.BytesIO(json.dumps([
            {"icaoId": "XAAA", "rawOb": "XAAA 041050Z 27010KT 9999 FEW030 15/08 Q1015", "reportTime": "2026-12-04 10:50"},
            {"icaoId": "XAAA", "rawOb": "XAAA 041020Z 27012KT 9999 FEW030 15/08 Q1015", "reportTime": "2026-12-04 10:20"},
            {"icaoId": "XBBB", "rawOb": "XBBB 041100Z 20008KT 6000 BKN015 12/10 Q1009", "metarType": "SPECI",
             "reportTime": "2026-12-04 11:00"},
        ]).encode())
    r = fetch_metars(["xaaa", "XBBB", "XCCC", "bad"], opener=opener)
    assert r.metars["XAAA"].startswith("METAR XAAA 041050Z") and r.metars["XBBB"].startswith("SPECI XBBB")
    assert r.missing == ["XCCC"] and not r.errors
    assert "ids=XAAA%2CXBBB%2CXCCC" in seen[0][0] and seen[0][1] == "ClearToGo/1.0"  # codes + generic name only

    def broken(req, timeout):
        raise OSError("offline")
    assert "offline" in fetch_metars(["XAAA"], opener=broken).errors[0]


def test_weather_page_downloads_taf_metar_online(qapp, tmp_path, monkeypatch):
    """Weather tab (operator 2026-12-04, OPR-WXD-001): latest TAF / METAR downloaded, added with a source line and
    decoded; problems are reported, nothing is invented."""
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from PySide6.QtWidgets import QMessageBox
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    now = datetime(2026, 12, 4, 11, 5, tzinfo=UTC)

    def tafs(codes, url, timeout_s):
        return SimpleNamespace(tafs={"XAAA": "TAF XAAA 041100Z 0412/0512 27010KT 9999 FEW030="}, fetched_at=now,
                               source=url, errors=[], missing=[c for c in codes if c != "XAAA"])

    def metars(codes, url, timeout_s):
        return SimpleNamespace(metars={c: f"METAR {c} 041050Z 27010KT 9999 FEW030 15/08 Q1015=" for c in codes},
                               fetched_at=now, source=url, errors=[], missing=[])
    win = MainWindow(Services(tmp_path / "wxo.db"))
    win.navigate("Weather")
    w = win.page("Weather")
    w.codes.setText("xaaa, XBBB")
    added, problems = w.download(taf_fetcher=tafs, metar_fetcher=metars)
    assert len(added) == 3 and problems == ["No TAF online for XBBB."] and warnings
    text = w.input.toPlainText()
    assert "-- TAF downloaded online (aviationweather.gov) 041105Z --" in text and "METAR XBBB" in text
    assert "3 reports decoded" in w.output.toPlainText()
    w.get_taf.setChecked(False)  # METAR only
    added, problems = w.download(taf_fetcher=tafs, metar_fetcher=metars)
    assert len(added) == 2 and not problems
    win.close()


def test_installed_taskbar_id_matches_the_installer_shortcut(monkeypatch, tmp_path):
    """Taskbar icon on a new computer (operator 2026-12-09): the installed program must carry the AppUserModelID of
    Velopack's Start menu shortcut ('velopack.' + pack id), else Windows shows a placeholder icon."""
    import re
    import sys
    from pathlib import Path
    from cleartogo.ui import app
    build = (Path(__file__).resolve().parent.parent / "packaging" / "build.ps1").read_text(encoding="utf-8")
    pack_id = re.search(r"vpk pack --packId (\S+)", build).group(1)
    assert app.taskbar_app_id() == app.APP_ID  # run from the source
    current = tmp_path / "ClearToGo" / "current"
    current.mkdir(parents=True)
    (tmp_path / "ClearToGo" / "ClearToGo.exe").write_bytes(b"")  # Velopack's launcher
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(current / "ClearToGo.exe"))
    assert app.taskbar_app_id() == f"velopack.{pack_id}"
    values = dict(app._relaunch_values())
    assert values[5] == f"velopack.{pack_id}"
    assert values[2] == f'"{tmp_path / "ClearToGo" / "ClearToGo.exe"}"'  # pinned: starts through the launcher
    assert values[3] == f"{current / 'ClearToGo.exe'},0"


def test_ceiling_tile_shows_the_dh_when_the_planning_minimum_has_no_ceiling(qapp):
    """Operator 2026-12-24: precision approach at a destination outside USA / Canada (planning minimum RVR / VIS
    only, OMA-10.1.5.4-02) - the ceiling tile shows the DH / MDH of the approach, never 'no ceiling'."""
    from types import SimpleNamespace
    from cleartogo.core.enums import Status
    from cleartogo.ui.route_board import gauges_for, landing_height
    calc = [{"approach": "ILS RWY 12 (CAT C)", "landing": [200, 550],
             "steps": [{"layer": "PUBLISHED", "text": "ILS RWY 12 (CAT C): DH 200 ft, RVR 550 m"}]}]
    a = SimpleNamespace(flags={"minima_calc": calc,
                               "planning_min": {"ceiling_ft": 0, "vis_m": 1500, "approaches": ["ILS RWY 12 (CAT C)"]},
                               "forecast_worst": {"all": [9999, None]}})
    row = SimpleNamespace(assessment=a, role="DEST", wx_status=Status.VALID)
    assert landing_height(a) == (200, "DH")
    ceiling = gauges_for(row)[0]
    from PySide6.QtWidgets import QLabel
    texts = " ".join(w.text() for w in ceiling.findChildren(QLabel))
    assert ceiling.label == "Ceiling" and ceiling.required == 200 and ceiling.meets is True
    assert "DH 200 ft" in texts and "no BKN/OVC" in texts and "no ceiling" not in texts
    a.flags["forecast_worst"] = {"all": [9999, 100]}  # OVC 100 ft below the DH: shown, no effect (Q57)
    low = gauges_for(row)[0]
    assert low.meets is None and "no effect (precision approach)" in low.margin and low.tile_status == Status.VALID
    calc[0]["approach"], calc[0]["steps"][0]["text"] = "VOR RWY 30 (CAT C)", "VOR RWY 30 (CAT C): 600 ft, 2000 m"
    a.flags["planning_min"]["approaches"] = ["VOR RWY 30 (CAT C)"]
    assert landing_height(a) == (200, "MDH")


def test_temperature_chart_shows_the_temperature_under_the_mouse():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from cleartogo.ui.temp_timeline import TempTimeline
    QApplication.instance() or QApplication([])
    t0 = datetime(2026, 12, 25, 0, tzinfo=timezone.utc)
    res = SimpleNamespace(series=[(t0 + timedelta(hours=h), 15.0 - h) for h in range(13)], points=[],
                          landing_time=t0 + timedelta(hours=10), limits=(10.0, 5.0), oat_c=5.0)
    w = TempTimeline()
    w.resize(800, 220)
    w.set_result(res)
    assert w.value_at(t0 + timedelta(hours=2, minutes=30)) == 12.5        # between two hourly values
    w.grab()                                                               # paint once: the chart geometry
    area, a, b = w._geo
    x = area.left() + area.width() * ((t0 + timedelta(hours=4)) - a) / (b - a)
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(x, 100), QPointF(x, 100), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    w.mouseMoveEvent(ev)
    tip = w.hover_text()
    assert tip.startswith("04") and "11.0 °C (model)" in tip, tip
    w.grab()                                                               # draws the readout without error
    w.leaveEvent(None)
    assert w.hover_text() is None
