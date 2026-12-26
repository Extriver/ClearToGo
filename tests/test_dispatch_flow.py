"""Dispatch Flow (headless): flight -> alternates -> EDTO -> paste weather -> approaches -> one line per airport.

Approach minima here are FICTIONAL test values (not operational data); ICAO codes are real only for the
country lookup (USA / Canada / CAAI table selection).
"""

import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture(autouse=True)
def captain_chosen(request, monkeypatch):
    """The captain is a required choice (Q37). In these tests the dispatcher picks 'Experienced' whenever the form
    is empty, except in the test that checks the choice itself (marker 'captain_not_chosen')."""
    if request.node.get_closest_marker("captain_not_chosen"):
        return
    from cleartogo.ui.pages.dispatch_flow import DispatchFlowPage
    orig = DispatchFlowPage.build_flight

    def build(self):
        if not self.captain.currentData():
            self.captain.setCurrentIndex(self.captain.findData("EXPERIENCED"))
        return orig(self)
    monkeypatch.setattr(DispatchFlowPage, "build_flight", build)


def _chart(icao, rwy, typ, oma, h, vis_value="", vis_unit="", rvr_value="", rvr_unit="", lights="FULL", hi="HI"):
    from cleartogo.core.models import ApproachChart, ChartMinima
    prec = oma in ("CAT I", "CAT II", "CAT III")
    return ApproachChart(icao, rwy, typ, oma, approach_lighting=lights, lighting_class=hi, chart_ref="TEST",
                         minima=[ChartMinima("C", dh_ft=h if prec else None, mdh_ft=None if prec else h,
                                             vis_value=vis_value, vis_unit=vis_unit, rvr_value=rvr_value,
                                             rvr_unit=rvr_unit)])


def test_dispatch_flow_end_to_end(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.enums import Status
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "flow.db")
    repo = services.repo
    for code in ("KJFK", "KBOS", "BIKF", "CYYR"):
        repo.save_airport_header(AirportInfo(code, code))  # country from the reference list
    repo.save_chart(_chart("KJFK", "04R", "ILS", "CAT I", 200, rvr_value="1800", rvr_unit="FT"))
    repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    repo.save_chart(_chart("BIKF", "01", "ILS", "CAT I", 200, rvr_value="550", rvr_unit="M"))
    repo.save_chart(_chart("CYYR", "08", "ILS", "CAT I", 200, rvr_value="2600", rvr_unit="FT"))

    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    win.navigate("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=13)
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p.alt_in.setText("KBOS")
    p._add_alt()
    p.edto_kind.setCurrentIndex(0)  # EDTO (120 min)
    e1, e2 = std + timedelta(hours=5), std + timedelta(hours=7)
    for code, a, b in (("BIKF", e1, e1 + timedelta(hours=2)), ("CYYR", e2, e2 + timedelta(hours=2))):
        p.edto_in.setText(code)
        p.edto_from.setText(f"{a:%H%M}")
        p.edto_to.setText(f"{b:%H%M}")
        p._add_edto()
    p._refresh_airports()
    assert [p.ap_table.item(r, 0).text() for r in range(p.ap_table.rowCount())] == ["KJFK", "KBOS", "BIKF", "CYYR"]
    for r in range(p.ap_table.rowCount()):  # pick the saved approach for each airport
        combo = p.ap_table.cellWidget(r, 2)
        combo.setCurrentIndex(1)
        assert combo.currentText().startswith("ILS RWY")

    v0 = now - timedelta(hours=1)
    v1 = now + timedelta(hours=27)
    vt = f"{v0:%d%H}/{v1:%d%H}"
    issued = f"{now - timedelta(hours=1):%d%H%M}Z"
    p.wx.setPlainText(
        f"METAR LLBG {now:%d%H%M}Z 29010KT 9999 FEW030 22/12 Q1014 NOSIG=\n"
        f"TAF LLBG {issued} {vt} 29010KT 9999 FEW030=\n"
        f"TAF KJFK {issued} {vt} 04010KT P6SM BKN008=\n"
        f"TAF KBOS {issued} {vt} 04012KT 1SM BR OVC004=\n"
        f"BIKF -KEF - KEFLAVIK\n01/19  10020 10/28  10056\nFT {issued}  {vt} 09018KT 9999 FEW040=\n\n"
        f"CYYR -YYR - GOOSE BAY\n08/26  11052 15/33  9584\nFT {issued}  {vt} 28008KT P6SM SCT020 BKN030=\n")
    p.run()
    rows = {(r.icao, r.role): r for r in p.rows}
    assert set(rows) == {("LLBG", "DEP"), ("KJFK", "DEST"), ("KBOS", "ALTN"), ("BIKF", "EDTO"), ("CYYR", "EDTO")}
    # departure: take-off minima only
    assert rows[("LLBG", "DEP")].status in (Status.VALID, Status.CONDITIONAL)
    # KBOS: USA table one facility: 200+400 = 600 ft, 1/2 SM (805 m) + 1600 = 2405 m VIS; TAF 1SM OVC004 -> NOT
    kbos = rows[("KBOS", "ALTN")]
    assert kbos.status == Status.INVALID and "600 ft" in kbos.final_minima
    # weather and the rest are reported separately: the TAF is the problem, not the airport
    assert kbos.wx_status == Status.INVALID and kbos.wx_result == "WX BELOW MINIMA"
    assert kbos.other_status in (Status.VALID, Status.CONDITIONAL) and kbos.other_result.startswith("OK")
    # route board: cards in route order (DEP, en-route by window, DEST, ALTN); KBOS card says NOT SUITABLE
    assert [c.row.icao for c in p.cards] == ["LLBG", "BIKF", "CYYR", "KJFK", "KBOS"]
    kb = next(c for c in p.cards if c.row.icao == "KBOS")
    assert kb.chip.text() == "NOT SUITABLE"
    # the board opens on the first airport with an issue: KBOS, with gauges and the reason
    assert p.rows[p.sel].icao == "KBOS" and p.gauge_box.count() == 2
    assert "below" in p.d_action.text().lower()
    # result panel 'Result 1 + checklist' (operator 2026-12-04): failed weather first, a value tile below its
    # requirement with the margin, the steps of the minimum, the airports on the route timeline
    assert p.check_items[0]["level"] == "fail" and p.check_items[0]["name"] == "Weather"
    tiles = [p.gauge_box.itemAt(k).widget() for k in range(2)]
    assert any(t.meets is False and t.margin.startswith("short") for t in tiles)
    assert p.ladder_box.count() >= 4 and not p.check_panel.isHidden()
    assert len(p.timeline._bars) == 5 and p.timeline.sel == p.sel
    k, rect = next((k, r) for k, r in p.timeline._bars if p.rows[k].icao == "BIKF")
    assert p.timeline.bar_at(rect.center()) == k
    p.timeline.clicked.emit(k)  # clicking a bar opens that airport
    assert p.rows[p.sel].icao == "BIKF"
    p.set_route_view("table", save=False)
    assert p.route_stack.currentIndex() == 1 and p.view_table.isChecked()
    p.set_route_view("timeline", save=False)
    assert p.route_stack.currentIndex() == 0 and p.info_tabs.tabText(p._tab_i("calculation")) == "Calculation"
    # departure: take-off tile, chart button, no 'Change approach' (only the take-off minimum is checked)
    p.select_airport(0)
    assert p.rows[0].role == "DEP" and p.gauge_box.count() == 1
    assert p.gauge_box.itemAt(0).widget().meets is True
    assert not p.d_chart.isHidden() and p.d_use.isHidden() and "only the take-off minimum" in p.d_sub.text()
    names = {i["name"]: i["level"] for i in p.check_items}
    assert names.get("Take-off minimum") == "ok" and p.check_box.count() == len(p.check_items)  # passed shown too
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "KBOS"))
    # CYYR (Canadian EDTO airport): chart DH 200 / RVR 2600 FT (792 m) -> EDTO 400 ft / 1592 m, then the Canada sheet
    # on top (operator 2026-12-16): one precision + 300 ft / + 1 SM = 700 ft / 3201 m, not below 600 ft / 2 SM
    # (3219 m) -> 700 ft / VIS 3219 m; TAF P6SM BKN030 -> OK
    cyyr = rows[("CYYR", "EDTO")]
    assert cyyr.status in (Status.VALID, Status.CONDITIONAL), cyyr.why
    assert cyyr.final_minima.startswith("700 ft / VIS 3219 m") and "EDTO + Canada" in cyyr.final_minima
    assert rows[("BIKF", "EDTO")].status in (Status.VALID, Status.CONDITIONAL), rows[("BIKF", "EDTO")].why
    # irrelevant checks do not appear as reasons (airport data, commander, regulatory, authorisation list)
    for r in p.rows:
        text = " ".join(r.why + r.conditions)
        for noise in ("Commander", "Regulatory", "authorised airports list", "not in the airport database",
                      "Operating hours"):
            assert noise not in text, (r.icao, text)
    # headline = worst airport result (redesign 2026-12-24); the EDTO verdict stays next to it
    assert p.verdict_lbl.text() == "NO-GO" and "EDTO: GO" in p.summary.text() and "1 not suitable" in p.summary.text()
    assert p.verdict_bar.todo_box.count() >= 1 and p.flight_tl.tl.lanes
    # NO-GO: only the NOT SUITABLE cards are open; the CHECK items are folded under 'Also: ...' (operator 2026-12-25)
    from PySide6.QtWidgets import QFrame, QLabel
    box = p.verdict_bar.todo_box
    open_cards = [box.itemAt(i).widget() for i in range(box.count())
                  if isinstance(box.itemAt(i).widget(), QFrame) and box.itemAt(i).widget().objectName() == "TodoCard"]
    assert open_cards and all("NOT SUITABLE" in " ".join(lb.text() for lb in c.findChildren(QLabel))
                              for c in open_cards)
    # the other airports: the 'To review before dispatch' checklist under the box; 'Reviewed' = 'Checked' on all
    assert not p.review_frame.isHidden() and p.review_ticks
    key, cb = next(iter(p.review_ticks.items()))
    cb.setChecked(True)
    icao, role = key.split("|")
    r = next(x for x in p.rows if (x.icao, x.role) == (icao, role))
    assert r.acknowledged and not [c for c in r.conditions if c not in r.acknowledged], r.conditions
    assert p.review_ticks[key].isChecked()                    # the redrawn line stays ticked
    p.review_ticks[key].setChecked(False)
    r = next(x for x in p.rows if (x.icao, x.role) == (icao, role))
    assert not r.acknowledged
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "CYYR"))
    assert "How the minimum was built" in p.detail.toPlainText() and p.cards[p.sel].selected
    win.close()


def test_enter_approach_in_flow_is_saved(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    services = Services(tmp_path / "flow2.db")
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dest.setText("CYYR")
    p._refresh_airports()
    p.ap_table.selectRow(0)

    def fake_exec(dlg):
        dlg.rwy.setText("08")
        dlg.type.setCurrentText("ILS")
        dlg.height.setText("200")
        dlg.set_minimum_text("RVR 2600FT")
        dlg.lights.setCurrentIndex(dlg.lights.findData("FULL"))
        dlg._ok()
        return True
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", fake_exec)
    p._enter_approach()
    a = services.repo.get_airport("CYYR")
    assert a.region == "CANADA" and len(a.charts) == 1
    m = a.charts[0].minima_for("C")
    assert (m.dh_ft, m.rvr_value, m.rvr_unit) == (200, "2600", "FT")
    assert p.ap_table.cellWidget(0, 2).currentText().startswith("ILS RWY 08")
    win.close()


def test_enter_approach_as_printed_us_canada(qapp, tmp_path, monkeypatch):
    """Canadian airport: 'DA 213 (200)' -> DH 200 (DA kept); 'RVR 26 or 1/2' -> RVR 2600 FT + VIS 1/2 SM."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    services = Services(tmp_path / "flow3.db")
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dest.setText("CYYR")
    p._refresh_airports()
    p.ap_table.selectRow(0)
    seen = {}

    def fake_exec(dlg):
        dlg.rwy.setText("08")
        dlg.type.setCurrentText("ILS")
        dlg.height.setText("DA 213 (200)")
        dlg.set_minimum_text("RVR 26 or 1/2")
        seen["preview"] = dlg.preview.text()
        dlg._ok()
        return True
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", fake_exec)
    p._enter_approach()
    m = services.repo.get_airport("CYYR").charts[0].minima_for("C")
    assert (m.dh_ft, m.da_ft, m.rvr_value, m.rvr_unit, m.vis_value, m.vis_unit) == (200, 213, "2600", "FT", "1/2", "SM")
    assert "RVR 2600 FT (792 m)" in seen["preview"] and "1/2 SM (805 m)" in seen["preview"]
    win.close()


def test_edit_and_delete_approach_in_flow(qapp, tmp_path, monkeypatch):
    """Step 5: edit the chosen approach (same chart updated, other categories kept), then delete it."""
    from cleartogo.core.models import AirportInfo, ApproachChart, ChartMinima
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    services = Services(tmp_path / "flow4.db")
    repo = services.repo
    repo.save_airport_header(AirportInfo("CYYR", "CYYR"))
    cid = repo.save_chart(ApproachChart("CYYR", "10", "ILS", "CAT I", chart_ref="11-1", minima=[
        ChartMinima("C", dh_ft=300, vis_value="1/2", vis_unit="SM"),
        ChartMinima("D", dh_ft=300, vis_value="3/4", vis_unit="SM")]))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dest.setText("CYYR")
    p._refresh_airports()
    p.ap_table.selectRow(0)
    seen = {}

    def fake_exec(dlg):
        seen["filled"] = (dlg.rwy.text(), dlg.height.text(), (dlg.kind1.currentData(), dlg.val1.text(),
                          dlg.unit1.currentText()), dlg.ref.text(), dlg.windowTitle())
        dlg.rwy.setText("08")
        dlg.set_minimum_text("RVR 26 or 1/2")
        dlg._ok()
        return True
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", fake_exec)
    p._edit_approach()  # 'All saved approaches' with exactly one approach -> that one
    assert seen["filled"] == ("10", "300", ("VIS", "1/2", "SM"), "11-1", "Edit approach - CYYR")
    a = repo.get_airport("CYYR")
    assert len(a.charts) == 1 and a.charts[0].id == cid and a.charts[0].runway == "08"
    c = a.charts[0].minima_for("C")
    assert (c.rvr_value, c.rvr_unit, c.vis_value) == ("2600", "FT", "1/2")
    assert a.charts[0].minima_for("D").vis_value == "3/4"  # category D kept
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a, **k: df.QMessageBox.StandardButton.Yes)
    p.ap_table.selectRow(0)
    p._delete_approach()
    assert repo.get_airport("CYYR").charts == []
    win.close()


def test_runway_not_suitable_for_wind_is_explained(qapp, tmp_path, monkeypatch):
    """CYYR 2026-11-17: only ILS 08, TAF 25015G27KT -> 27 kt tailwind on 08: the row must say so, not 'missing'."""
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "flow5.db")
    services.repo.save_airport_header(AirportInfo("CYYR", "CYYR"))
    services.repo.save_chart(_chart("CYYR", "08", "ILS", "CAT I", 410, rvr_value="2600", rvr_unit="FT"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=13)
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    e = std + timedelta(hours=7)
    p.edto_in.setText("CYYR"); p.edto_from.setText(f"{e:%H%M}"); p.edto_to.setText(f"{e + timedelta(hours=2):%H%M}")
    p._add_edto()
    p._refresh_airports()
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
    p.wx.setPlainText("CYYR -YYR - GOOSE BAY\n08/26  11052 15/33  9584\n"
                      f"FT {v0:%d%H%M}Z  {v0:%d%H}/{v1:%d%H} 25015G27KT P6SM BKN030=\n")
    p.run()
    row = next(r for r in p.rows if r.icao == "CYYR")
    text = " ".join(row.why)
    assert "Runway(s) 08 not suitable (wind)" in text and "TW 27 kt - EXCEEDED" in text, row.why
    assert "approach missing" not in text
    win.close()


def test_registration_selects_aircraft_type(qapp, tmp_path):
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "reg.db"))
    p = win.page("Dispatch Flow")
    p.reg.setText("4X-BAK"); p._reg_entered()
    p._reg_entered()
    assert p.aircraft.currentData() == "A330"
    p.reg.setText("4X-ABI")
    p._reg_entered()
    assert p.aircraft.currentData() == "A320"
    win.close()


def test_flow_uses_taf_only(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.enums import Status
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "taf.db"))
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    std = now + timedelta(minutes=30)  # near-term departure: normally a current METAR would be required
    sta = std + timedelta(hours=4)
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, std.minute)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, sta.minute)))
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=23)
    # METAR reports fog / RVR 100 m - must be ignored; the TAF is good
    p.wx.setPlainText(f"METAR LLBG {now:%d%H%M}Z 00000KT 0100 R12/0100 FG VV001 10/10 Q1014=\n"
                      f"TAF LLBG {now - timedelta(hours=1):%d%H%M}Z {v0:%d%H}/{v1:%d%H} 29010KT 9999 FEW030=")
    p.run()
    dep = next(r for r in p.rows if r.role == "DEP")
    assert dep.status in (Status.VALID, Status.CONDITIONAL), dep.why
    assert dep.assessment.metar_raw == ""
    for r in p.rows:
        assert "METAR" not in " ".join(r.why + r.conditions), r.why
    win.close()


def test_flow_shows_converted_minima_without_taf(qapp, tmp_path, monkeypatch):
    from cleartogo.core.enums import Status
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "notaf.db")
    for code in ("KBOS", "CYYR"):
        services.repo.save_airport_header(AirportInfo(code, code))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    services.repo.save_chart(_chart("CYYR", "08", "ILS", "CAT I", 200, rvr_value="2600", rvr_unit="FT"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    for c in ("KBOS", "CYYR"):
        p.alt_in.setText(c)
        p._add_alt()
    p.run()  # no TAF pasted at all
    rows = {r.icao: r for r in p.rows}
    # USA: 200 + 400 = 600 ft; 1/2 SM (805 m) + 1600 m = 2405 m visibility
    assert rows["KBOS"].final_minima == "600 ft / VIS 2414 m (USA table)"  # + 1 SM = 1609 m (USA / Canada sheet)
    # Canada one precision: max(600, 200 + 300) = 600 ft; max(2 SM 3219 m, 792 + 1609 = 2401) = 3219 m
    assert rows["CYYR"].final_minima == "600 ft / VIS 3219 m (Canada table)"
    assert rows["KBOS"].result == "INSUFFICIENT DATA" and any("TAF" in w for w in rows["KBOS"].why)
    assert rows["KBOS"].wx_result == "WX NOT ASSESSED" and rows["KBOS"].other_status != Status.UNKNOWN
    win.close()


def test_new_flight_clears_everything(qapp, tmp_path, monkeypatch):
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "new.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.reg.setText("4X-BAK")
    p.alt_in.setText("KBOS")
    p._add_alt()
    p.wx.setPlainText("TAF LLBG 161100Z 1612/1718 29010KT 9999 FEW030=")
    p.run()
    assert p.rows and p.last is not None
    # 'No' keeps the flight
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a, **k: df.QMessageBox.StandardButton.No)
    p.new_flight()
    assert p.dep.text() == "LLBG" and p.rows
    # 'Yes' clears inputs and results
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a, **k: df.QMessageBox.StandardButton.Yes)
    p.new_flight()
    assert (p.dep.text(), p.dest.text(), p.reg.text(), p.wx.toPlainText()) == ("", "", "", "")
    assert p.alt_list.count() == 0 and p.edto_table.rowCount() == 0 and p.ap_table.rowCount() == 0
    assert p.rows == [] and p.last is None and p.route_lbl.text() == "Dispatch Flow"
    assert p.route_strip.isHidden() and p.ac_card.isHidden() and p.route_strip.dep == ""
    assert len(services.repo.get_airport("KBOS").charts) == 1  # saved approaches are kept
    win.close()


def test_flights_are_saved_and_reopened_from_dashboard(qapp, tmp_path, monkeypatch):
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dashboard as dash_mod
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a, **k: df.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(dash_mod.QMessageBox, "question", lambda *a, **k: dash_mod.QMessageBox.StandardButton.Yes)
    services = Services(tmp_path / "saved.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    cid = services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    from PySide6.QtCore import QDateTime

    def tomorrow():  # active list: flights go to the archive once their STA has passed (operator 2026-12-24)
        p.std.setDateTime(QDateTime.currentDateTimeUtc().addDays(1))
        p.sta.setDateTime(QDateTime.currentDateTimeUtc().addDays(1).addSecs(3 * 3600))

    # flight 1
    tomorrow()
    p.flight_no.setText("6H101")
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    p.alt_in.setText("KBOS")
    p._add_alt()
    combo = p.ap_table.cellWidget(1, 2)  # KBOS row
    combo.setCurrentIndex(combo.findData(f"chart:{cid}"))
    p.wx.setPlainText("TAF KBOS 161100Z 1612/1718 04012KT 1SM BR OVC004=")
    p.run()
    first = p.flow_id
    assert first is not None

    # new flight: flight 1 stays saved, flight 2 saved separately
    p.new_flight()
    assert p.flow_id is None and p.dep.text() == ""
    tomorrow()
    p.flight_no.setText("6H202")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.run()
    assert p.flow_id not in (None, first)
    flows = services.repo.list_flows()
    assert {f["flight_number"] for f in flows} == {"6H101", "6H202"}

    # dashboard lists both; reopen flight 1 -> inputs restored, approach selection restored
    win.navigate("Dashboard")
    d = win.page("Dashboard")
    rows = {d.flows.item(r, 1).text(): r for r in range(d.flows.rowCount())}
    assert set(rows) == {"6H101", "6H202"}
    d.flows.selectRow(rows["6H101"])
    d.open_flow()
    assert p.flow_id == first and p.flight_no.text() == "6H101" and p.dest.text() == "KJFK"
    assert p._alternates() == ["KBOS"] and "KBOS" in p.wx.toPlainText()
    assert p.ap_table.cellWidget(1, 2).currentData() == f"chart:{cid}"
    # edit + recalculate updates the same saved flight (no duplicate)
    p.dest.setText("KEWR")
    p._refresh_airports()
    p.run()
    flows = services.repo.list_flows()
    assert len(flows) == 2 and any(f["route"] == "LLBG-KEWR" and f["id"] == first for f in flows)

    # delete from the dashboard
    win.navigate("Dashboard")
    rows = {d.flows.item(r, 1).text(): r for r in range(d.flows.rowCount())}
    d.flows.selectRow(rows["6H202"])
    d._delete_flow()
    assert [f["flight_number"] for f in services.repo.list_flows()] == ["6H101"]
    win.close()


def test_separate_taf_and_notam_boxes(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "boxes.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    now = datetime.now(timezone.utc)
    p.wx.setPlainText("TAF KBOS 161100Z 1612/1718 04012KT P6SM BKN030=")
    p.notam_box.setPlainText(f"A0001/26 NOTAMN\nQ) KZBW/QICAS/I/NBO/A/000/999/\nA) KBOS "
                             f"B) {now - timedelta(days=1):%y%m%d%H%M} C) {now + timedelta(days=5):%y%m%d%H%M}\n"
                             "E) ILS RWY 04R U/S")
    fl, _ = p.build_flight()
    inputs = p.build_inputs(fl)
    assert "ILS RWY 04R U/S" in inputs["KBOS"].notam_raw and "TAF" not in inputs["KBOS"].notam_raw
    assert inputs["KBOS"].taf_raw.startswith("TAF KBOS") and "NOTAMN" not in inputs["KBOS"].taf_raw
    # NIL in the NOTAM box = checked, none exist (for every airport)
    p.notam_box.setPlainText("NIL")
    assert p.build_inputs(fl)["LLBG"].notam_raw == "NIL"
    # both boxes are saved with the flight and restored when reopened
    p.notam_box.setPlainText("A0002/26 NOTAMN\nA) KBOS B) 2611160000 C) PERM\nE) TWY B CLSD")
    p.run()
    fid = p.flow_id
    p.new_flight(confirm=False, open_drawer=False)
    assert p.notam_box.toPlainText() == ""
    p.load_flow(fid, calculate=False)
    assert "TWY B CLSD" in p.notam_box.toPlainText() and p.wx.toPlainText().startswith("TAF KBOS")
    win.close()


def test_import_notams_from_txt(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    notams = ("A0001/26 NOTAMN\r\nQ) KZBW/QICAS/I/NBO/A/000/999/\r\nA) KBOS B) 2611160000 C) 2611250000\r\n"
              "E) ILS RWY 04R U/S\r\n\r\nB0002/26 NOTAMN\r\nQ) CZUL/QMXLC/IV/M/A/000/999/\r\nA) CYYR "
              "B) 2611160000 C) PERM\r\nE) TWY C CLSD \u2013 WIP\r\n")
    f1 = tmp_path / "notams_utf8.txt"
    f1.write_bytes(notams.encode("utf-8-sig"))  # UTF-8 with BOM, Windows line ends
    f2 = tmp_path / "notams_ansi.txt"
    f2.write_bytes("C0003/26 NOTAMN\nA) KJFK B) 2611160000 C) PERM\nE) RWY 13L/31R CLSD \u2013 WIP".encode("cp1252"))
    win = MainWindow(Services(tmp_path / "imp.db"))
    p = win.page("Dispatch Flow")
    assert p.import_notam_file(str(f1)) == 2
    assert p.notam_box.toPlainText().startswith("A0001/26 NOTAMN") and "\r" not in p.notam_box.toPlainText()
    assert p.import_notam_file(str(f2)) == 1  # appended
    text = p.notam_box.toPlainText()
    assert "ILS RWY 04R U/S" in text and "RWY 13L/31R CLSD \u2013 WIP" in text
    # the button path (file dialog) uses the same import
    monkeypatch.setattr(df.QFileDialog, "getOpenFileName", lambda *a, **k: (str(f2), ""))
    p.notam_box.clear()
    p._import_notams()
    assert p.notam_box.toPlainText().startswith("C0003/26")
    # imported NOTAMs reach their airports
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    fl, _ = p.build_flight()
    assert "RWY 13L/31R CLSD" in p.build_inputs(fl)["KJFK"].notam_raw
    win.close()


def test_destination_appears_in_approach_table_while_typing(qapp, tmp_path):
    from PySide6.QtTest import QTest
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "dest.db"))
    win.show()
    p = win.page("Dispatch Flow")
    p.open_drawer(p.dep)
    QTest.keyClicks(p.dest, "KJFK")  # focus stays in the field (no editingFinished)
    assert [p.ap_table.item(r, 0).text() for r in range(p.ap_table.rowCount())] == ["KJFK"]
    assert p.ap_table.item(0, 1).text() == "DEST"
    p.dest.clear()
    assert p.ap_table.rowCount() == 0
    p.dest.setText("LCLK")  # e.g. set programmatically
    assert p.ap_table.item(0, 0).text() == "LCLK"
    win.close()


def test_taf_under_calculation_marks_window_groups():
    from datetime import datetime, timezone
    from cleartogo.engine.taf_view import taf_window_view
    taf = ("TAF LPLA 171101Z 1712/1812 28010KT 9999 FEW015 SCT025 TEMPO 1712/1716 6000 -RA SCT015 BKN020 "
           "BECMG 1804/1806 31015KT TEMPO 1804/1812 32018G30KT PROB40 TEMPO 1805/1811 7000 -RA SCT014 BKN022=")
    ws = datetime(2026, 11, 17, 23, 18, tzinfo=timezone.utc)
    we = datetime(2026, 11, 18, 4, 29, tzinfo=timezone.utc)
    v = taf_window_view(taf, ws, we)
    rel = {g["raw"]: g["relevant"] for g in v["groups"]}
    assert rel == {"28010KT 9999 FEW015 SCT025": True, "TEMPO 1712/1716 6000 -RA SCT015 BKN020": False,
                   "BECMG 1804/1806 31015KT": True, "TEMPO 1804/1812 32018G30KT": True,
                   "PROB40 TEMPO 1805/1811 7000 -RA SCT014 BKN022": False}
    assert v["header"] == "TAF LPLA 171101Z 1712/1812" and v["window"] == "17/2318Z-18/0429Z"
    assert v["groups"][0]["period"] == "17/1200Z-18/1200Z"
    # FM groups end at the next FM
    v2 = taf_window_view("TAF KJFK 162030Z 1620/1724 30008KT P6SM FEW240 FM170600 27005KT P6SM SKC "
                         "FM171500 18010KT P6SM BKN030=", datetime(2026, 11, 17, 7, tzinfo=timezone.utc),
                         datetime(2026, 11, 17, 9, tzinfo=timezone.utc))
    assert [(g["kind"], g["period"], g["relevant"]) for g in v2["groups"]] == [
        ("BASE", "16/2000Z-17/0600Z", False), ("FM", "17/0600Z-17/1500Z", True), ("FM", "17/1500Z-18/0000Z", False)]
    assert taf_window_view("", ws, we) is None


def test_taf_shown_in_flow_detail(qapp, tmp_path, monkeypatch):
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "tafv.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    p.wx.setPlainText("TAF KBOS 161100Z 1612/1718 04012KT P6SM BKN030 TEMPO 1614/1618 3SM BR=")
    p.run()
    i = next(n for n, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(i)
    html = p.taf_view.toPlainText()  # centre panel, under the ceiling / visibility gauges
    assert "TAF KBOS 161100Z 1612/1718" in html and "highlighted = groups in force" in html
    assert "TAF KBOS" not in p.detail.toPlainText()
    assert "TEMPO 1614/1618 3SM BR" in html
    win.close()


def test_import_pilot_briefing_file(qapp, tmp_path):
    from test_briefing import PILOT_BRIEFING
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    f = tmp_path / "briefing.txt"
    f.write_text(PILOT_BRIEFING, encoding="utf-8")
    win = MainWindow(Services(tmp_path / "pb.db"))
    p = win.page("Dispatch Flow")
    assert p.import_notam_file(str(f)) == 3
    p.dep.setText("KJFK")
    p.dest.setText("LLBG")
    fl, _ = p.build_flight()
    inputs = p.build_inputs(fl)
    assert "RWY 13L/31R CLSD" in inputs["KJFK"].notam_raw and "A) LLBG" in inputs["LLBG"].notam_raw
    win.close()


def test_uninterpreted_notams_listed_for_review(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QUrl
    from datetime import datetime, timedelta, timezone
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "rev.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    now = datetime.now(timezone.utc)
    p.notam_box.setPlainText(f"A0777/26 NOTAMN\nA) LCLK B) {now - timedelta(days=1):%y%m%d%H%M} "
                             f"C) {now + timedelta(days=3):%y%m%d%H%M}\nE) SOMETHING UNUSUAL ABOUT THE APRON SIGNS")
    p.run()
    lclk = next(r for r in p.rows if r.icao == "LCLK")
    assert any(c.startswith("NOTAM A0777/26 to review: SOMETHING UNUSUAL ABOUT THE APRON SIGNS")
               for c in lclk.other_conditions)  # one item per NOTAM (can be ticked 'Checked')
    p.select_airport(p.rows.index(lclk))
    p._notam_link(QUrl("notams:caution"))  # 'Show relevant only' (the tab opens on all NOTAMs, operator 2026-12-25)
    text = p.notam_view.toPlainText()  # CAUTION first; the other NOTAMs are named, never hidden
    assert "CAUTION (0)" in text and "A0777/26" in text and "1 with no automatic check" in text
    p._notam_link(QUrl("notams:all"))  # 'Show all': every NOTAM, one line each (compact list, 2026-12-26)
    text = p.notam_view.toPlainText()
    assert "A0777/26" in text and "TO REVIEW" in text
    p._notam_link(QUrl("toggle:A0777%2F26"))  # click the line: the NOTAM as written and why it is flagged
    text = p.notam_view.toPlainText()
    assert "SOMETHING UNUSUAL ABOUT THE APRON SIGNS" in text and "Why flagged" in text
    win.close()


def test_relevant_notams_under_taf(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QUrl
    from datetime import datetime, timedelta, timezone
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    from cleartogo.engine.notam_view import relevant_notams
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "rn.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    now = datetime.now(timezone.utc)
    b, c = f"{now - timedelta(days=1):%y%m%d%H%M}", f"{now + timedelta(days=3):%y%m%d%H%M}"
    old_b, old_c = f"{now - timedelta(days=3):%y%m%d%H%M}", f"{now - timedelta(days=2):%y%m%d%H%M}"
    p.notam_box.setPlainText("\n\n".join([
        f"A0001/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) RWY 04/22 CLSD",
        f"A0002/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) TWY B CLSD",                       # taxiway - not shown
        f"A0003/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) RWY 22 TORA 2500M LDA 2300M",      # declared distances
        f"A0004/26 NOTAMN\nA) LCLK B) {old_b} C) {old_c}\nE) AD CLSD",                      # expired - not shown
        f"A0005/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) SOMETHING UNUSUAL ABOUT SIGNS",    # not interpreted
        f"A0006/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) IAP LARNACA ILS RWY 22 AMDT 3 MINIMA CHANGED",
    ]))
    p.run()
    lclk = next(r for r in p.rows if r.icao == "LCLK")
    v = relevant_notams(lclk.assessment)
    labels = {it["id"]: it["label"] for it in v["items"]}
    assert labels == {"A0001/26": "RUNWAY CLOSED"}  # handled automatically (runway check)
    # no automatic check -> listed for review with full text and reason (each NOTAM once)
    review = {it["id"]: it["label"] for it in v["review"]}
    assert review == {"A0003/26": "RUNWAY LENGTH / DECLARED DIST", "A0006/26": "APPROACH PROCEDURE",
                      "A0005/26": "NOT INTERPRETED"}
    assert list(review)[0] == "A0003/26" and all(it.get("why") for it in v["review"])
    assert v["hidden"] == 1
    p.select_airport(p.rows.index(lclk))
    # CAUTION NOTAMs: a red caution symbol on the NOTAMs tab (operator 2026-12-26)
    assert not p.info_tabs.tabIcon(p._tab_i("notams")).isNull()
    assert "caution" in p.info_tabs.tabText(p._tab_i("notams"))
    p._notam_link(QUrl("notams:caution"))  # 'Show relevant only' (default = all NOTAMs, operator 2026-12-25)
    text = p.notam_view.toPlainText()  # CAUTION NOTAMs (closure, declared distances...) with text
    assert "CAUTION (2)" in text and "A0001/26" in text and "A0003/26" in text
    for nid in ("A0001%2F26", "A0003%2F26"):                  # compact list: open both lines
        p._notam_link(QUrl(f"toggle:{nid}"))
    text = p.notam_view.toPlainText()
    assert "RWY 04/22 CLSD" in text and "RWY 22 TORA 2500M LDA 2300M" in text
    assert "SOMETHING UNUSUAL ABOUT SIGNS" not in text and "TWY B CLSD" not in text
    assert "4 other NOTAM(s) not marked CAUTION" in text and "A0005/26" in text  # named, never hidden (SYS-002)
    p._notam_link(QUrl("notams:all"))  # 'Show all': every NOTAM, the expired one marked as not in force
    text = p.notam_view.toPlainText()
    assert "NOT IN FORCE" in text
    p._notam_open = set()
    for e in __import__("cleartogo.engine.notam_view", fromlist=["x"]).relevant_notams(p.rows[p.sel].assessment)["all"]:
        p._notam_link(QUrl("toggle:" + e["id"].replace("/", "%2F")))
    text = p.notam_view.toPlainText()
    assert all(s in text for s in ("SOMETHING UNUSUAL ABOUT SIGNS", "AD CLSD"))
    # taxiways are unticked in the default filter (operator 2026-12-25): counted, not listed
    assert "TWY B CLSD" in text and "NO EFFECT" in text  # default: every NOTAM listed, taxiway marked NO EFFECT
    assert "Show relevant only" in text
    win.close()


def test_taf_fm_stays_highlighted_after_becmg():
    from datetime import datetime, timezone
    from cleartogo.engine.taf_view import taf_window_view
    taf = ("TAF CYYT 171140Z 1712/1812 30010KT P6SM BKN015 BKN120 TEMPO 1712/1717 SCT015 BKN120 "
           "BECMG 1712/1714 26012G22KT FM171700 26015G25KT P6SM FEW015 SCT160 BECMG 1719/1721 26020G30KT "
           "FM180800 27020G30KT P6SM FEW020=")
    v = taf_window_view(taf, datetime(2026, 11, 17, 21, 32, tzinfo=timezone.utc),
                        datetime(2026, 11, 18, 2, 5, tzinfo=timezone.utc))
    rel = {g["raw"]: g["relevant"] for g in v["groups"]}
    assert rel["FM171700 26015G25KT P6SM FEW015 SCT160"] is True  # its visibility / cloud still apply
    assert rel["BECMG 1719/1721 26020G30KT"] is True
    assert rel["30010KT P6SM BKN015 BKN120"] is False and rel["BECMG 1712/1714 26012G22KT"] is False
    assert rel["FM180800 27020G30KT P6SM FEW020"] is False


def test_paste_afp_fills_flight_and_times(qapp, tmp_path):
    """Operator 2026-11-18: the AFP fills airports, registration, alternates, RALT EDTO airports and the times:
    STD = off-blocks (item 13, DOF date), STA = STD + total EET (item 16). EDTO WX windows stay empty."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages.dispatch_flow import _from_qdt
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "afp.db"))
    p = win.page("Dispatch Flow")
    p.afp.setPlainText("(FPL-ISR971-IS\n-A332/H-S/C\n-LLBG2230\n-N0459F340 DAFNA DCT 60N020W DCT BOS\n"
                       "-KJFK1139 KBOS\n-DOF/261117 REG/4XBAK RALT/BIKF CYYT)")
    assert p.fill_from_afp() == []
    assert (p.flight_no.text(), p.dep.text(), p.dest.text(), p.reg.text()) == ("ISR971", "LLBG", "KJFK", "4X-BAK")
    assert "A330" in p.aircraft.currentText()
    assert p._alternates() == ["KBOS"]
    assert p._edto_rows() == [("BIKF", "EDTO", "", ""), ("CYYT", "EDTO", "", "")]  # windows left empty
    std, sta = _from_qdt(p.std.dateTime()), _from_qdt(p.sta.dateTime())
    assert (std.year, std.month, std.day, std.hour, std.minute) == (2026, 11, 17, 22, 30)
    assert (sta.year, sta.month, sta.day, sta.hour, sta.minute) == (2026, 11, 18, 10, 9)  # 22:30 + 11:39
    note = p.afp_note.text()
    assert "no taxi time" in note and "EDTO WX windows" in note and "Enter: EDTO WX windows" in note
    assert "ISR971" in win.page("EDTO Map").fpl.toPlainText()  # route handed to the EDTO Map
    p.afp.setPlainText("nothing here")
    assert p.fill_from_afp()
    win.close()


def test_minima_summary_and_full_calculation_link(qapp, tmp_path, monkeypatch):
    """Operator 2026-11-18: plain summary by default, full step-by-step record one click away."""
    from PySide6.QtCore import QDate, QDateTime, QTime, QUrl
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    sv = Services(tmp_path / "sum.db")
    sv.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    sv.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(sv)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=10)
    p.dep.setText("LLBG"); p.dest.setText("KBOS")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p.alt_in.setText("KBOS"); p._add_alt()
    p._refresh_airports()
    for r in range(p.ap_table.rowCount()):
        p.ap_table.cellWidget(r, 2).setCurrentIndex(1)
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
    p.wx.setPlainText(f"TAF KBOS {v0:%d%H%M}Z {v0:%d%H}/{v1:%d%H} 04012KT 1SM BR OVC004=\n")
    p.run()
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.role == "ALTN"))
    html = p.detail.toPlainText()
    assert "How the minimum was built" in html and "1. Chart (Jeppesen)" in html and "USA alternate table" in html
    assert "600 ft" in html and "below" in html and "Show full calculation" in html
    assert "OM-A FLOOR" not in html  # audit jargon only in the full view
    p._detail_link(QUrl("#full"))
    assert "Minima calculation" in p.detail.toPlainText() and "Back to the summary" in p.detail.toPlainText()
    p._detail_link(QUrl("#summary"))
    assert "How the minimum was built" in p.detail.toPlainText()
    win.close()


def test_notam_line_opens_complete_text(qapp, tmp_path, monkeypatch):
    """Operator 2026-11-18: long NOTAMs are cut in the list - 'Read more' opens the whole NOTAM (FICTIONAL NOTAM)."""
    from PySide6.QtCore import QDate, QDateTime, QTime, QUrl
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    sv = Services(tmp_path / "notam.db")
    sv.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    sv.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(sv)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=10)
    p.dep.setText("LLBG"); p.dest.setText("KBOS")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p._refresh_airports()
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
    long_text = "RNAV (RNP) Y RWY 16 APCH: TSTAA-TSTBB TRANSITION NOT AUTH. " + "TEST REMARK WORDS " * 40
    notam = (f"A9999/26 NOTAMN\nQ) KZBW/QPIXX/I/NBO/A/000/999/\nA) KBOS B) 2601010000 C) PERM\nE) {long_text}")
    p.wx.setPlainText(f"TAF KBOS {v0:%d%H%M}Z {v0:%d%H}/{v1:%d%H} 04012KT P6SM BKN030=\n")
    p.notam_box.setPlainText(notam)
    p.run()
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "KBOS"))
    p._notam_link(QUrl("notams:all"))  # not a CAUTION NOTAM -> its text is under 'Show all'
    html = p.notam_view.toHtml()  # NOTAMs tab: compact list (operator 2026-12-26, option A) - no 'Read more'
    assert "A9999/26" in html and "Read more" not in html and "toggle:A9999%2F26" in html
    assert p.notam_view.toPlainText().count("TEST REMARK WORDS") < 40      # closed: one line
    p._notam_link(QUrl("toggle:A9999%2F26"))                               # click the line: opens under it
    text = p.notam_view.toPlainText()
    assert text.count("TEST REMARK WORDS") == 40 and "Decode" in text and "Copy text" in text
    p._notam_link(QUrl("copy:A9999%2F26"))
    assert "Q) KZBW/QPIXX" in df.QApplication.clipboard().text()
    p._notam_link(QUrl("toggle:A9999%2F26"))                               # click again: closed
    assert p.notam_view.toPlainText().count("TEST REMARK WORDS") < 40
    win.close()


def test_short_notam_has_no_read_more_link():
    from cleartogo.reports.html_report import _notam_rows
    short = {"id": "A1/26", "label": "RUNWAY", "validity": "", "possible": False, "text": "RWY 09 CLSD", "cut": False}
    long_ = dict(short, id="A2/26", text="RWY 09 ...", cut=True)
    assert "Read more" not in _notam_rows([short], "x", False)
    assert "Read more - full NOTAM" in _notam_rows([long_], "x", False)


def test_flow_no_demo_aircraft_and_registration_decides_type(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "ac.db")
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    codes = [p.aircraft.itemData(i) for i in range(p.aircraft.count())]
    assert "DMO1" not in codes and "DMO2" not in codes and {"A320", "A330"} <= set(codes)
    # a saved flight with a demo type is corrected from its registration when reopened
    fid = services.repo.save_flow(None, {"flight_no": "ISR971", "dep": "LLBG", "dest": "LCLK", "aircraft": "DMO2",
                                         "reg": "4X-BAL"}, {})
    p.load_flow(fid, calculate=False)
    assert p.aircraft.currentData() == "A330"
    # registration and a different selected type: Calculate uses the fleet type
    p.aircraft.setCurrentIndex(p.aircraft.findData("A320"))
    p.run()
    assert p.last.flight.aircraft_type == "A330"
    win.close()


def test_reasons_box_one_line_and_checks_tab(qapp, tmp_path, monkeypatch):
    from cleartogo.engine.flow import FlowRow, flow_headline
    from cleartogo.core.enums import Status
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    row = FlowRow("CYYT", "EDTO", "-", status=Status.INVALID, other_status=Status.INVALID,
                  other_why=["Runway: No usable runway (closed or below aircraft-type dimensions)."],
                  why=["Not compared - no planning minima:"] + [f"ILS RWY {n} not used" for n in (10, 16, 28, 34)]
                      + ["Runway: No usable runway (closed or below aircraft-type dimensions)."],
                  conditions=["1 NOTAM(s) in force need manual review - see the NOTAMs tab."])
    assert flow_headline(row).startswith("Runway: No usable runway")
    win = MainWindow(Services(tmp_path / "col.db"))
    p = win.page("Dispatch Flow")
    p.rows, p.sel = [row], 0
    p._render_action(row)
    p._fill_info_tabs(row)
    box = p.d_action.text()  # one line only: headline + count
    assert "No usable runway" in box and "7 item(s) - open Checks" in box and "ILS RWY 16 not used" not in box
    assert p.info_tabs.tabText(p._tab_i("checks")) == "Checks (7)"
    assert not p.info_tabs.tabIcon(p._tab_i("checks")).isNull()      # highlighted (operator 2026-12-25)
    checks = p.checks_view.toPlainText()
    assert "ILS RWY 16 not used" in checks and "1 NOTAM(s) in force need manual review" in checks
    p._toggle_action()  # link in the box opens the Checks tab
    assert p.info_tabs.currentWidget() is p.checks_view
    win.close()


def test_approaches_tab_lists_all_with_status(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PySide6.QtCore import QUrl
    from cleartogo.core.models import AirportInfo, ApproachChart, ChartMinima
    from cleartogo.engine.flow import approach_overview
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "apt.db")
    repo = services.repo
    repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))      # best
    repo.save_chart(_chart("KBOS", "22L", "ILS", "CAT I", 250, vis_value="3/4", vis_unit="SM"))      # higher
    repo.save_chart(_chart("KBOS", "33L", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))      # closed
    no_c = repo.save_chart(ApproachChart("KBOS", "15R", "RNAV", "NPA",
                                         minima=[ChartMinima("D", mdh_ft=400, vis_value="1", vis_unit="SM")]))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    p.vref.setText("135")  # USA airport: approach category from Vref (operator sheet) - no item for it
    now = datetime.now(timezone.utc)
    p.wx.setPlainText(f"TAF KBOS {now - timedelta(hours=1):%d%H%M}Z {now - timedelta(hours=1):%d%H}/"
                      f"{now + timedelta(hours=23):%d%H} 04008KT P6SM BKN030=")
    p.notam_box.setPlainText(f"A0001/26 NOTAMN\nA) KBOS B) {now - timedelta(days=1):%y%m%d%H%M} "
                             f"C) {now + timedelta(days=3):%y%m%d%H%M}\nE) RWY 15L/33R CLSD\n\n"
                             f"A0002/26 NOTAMN\nA) KBOS B) {now - timedelta(days=1):%y%m%d%H%M} "
                             f"C) {now + timedelta(days=3):%y%m%d%H%M}\nE) RWY 33L CLSD")
    p.run()
    i = next(n for n, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(i)
    ov = {o["approach"]: o for o in approach_overview(p.rows[i].assessment)}
    assert ov["ILS RWY 04R (CAT C)"]["status"] == "USED"
    assert ov["ILS RWY 22L (CAT C)"]["status"] == "usable"
    assert ov["ILS RWY 33L (CAT C)"]["status"] == "NOT USABLE" and "closed" in ov["ILS RWY 33L (CAT C)"]["reason"]
    text = p.approaches_view.toPlainText()
    assert p.info_tabs.tabText(p._tab_i("approaches")) == "Approaches (2/4)"
    assert "RNAV RWY 15R" in text and "minima missing for this aircraft category" in text
    # 'Edit' link opens that approach
    opened = []
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", lambda dlg: opened.append(dlg) or False)
    p._approach_link(QUrl(f"edit:{no_c}"))
    assert opened and opened[0].rwy.text() == "15R"
    # board 'Edit approach...' with several approaches and none chosen -> asks which one (operator 2026-11-28)
    asked = []
    monkeypatch.setattr(p, "choose_chart", lambda icao, charts, action: asked.append((icao, len(charts))) or None)
    p._approach_for_selected("edit")
    assert asked and asked[0][0] == "KBOS" and asked[0][1] >= 2
    win.close()


def test_click_approach_to_use_it(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PySide6.QtCore import QUrl
    from cleartogo.core.enums import Status
    from cleartogo.core.models import AirportInfo
    from cleartogo.engine.flow import approach_overview
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "use.db")
    repo = services.repo
    repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    best = repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    other = repo.save_chart(_chart("KBOS", "22L", "ILS", "CAT I", 250, vis_value="3/4", vis_unit="SM"))
    closed = repo.save_chart(_chart("KBOS", "33L", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    p.vref.setText("135")  # USA airport: approach category from Vref (operator sheet) - no item for it
    now = datetime.now(timezone.utc)
    p.wx.setPlainText(f"TAF KBOS {now - timedelta(hours=1):%d%H%M}Z {now - timedelta(hours=1):%d%H}/"
                      f"{now + timedelta(hours=23):%d%H} 04008KT P6SM BKN030=")
    p.notam_box.setPlainText(f"A0002/26 NOTAMN\nA) KBOS B) {now - timedelta(days=1):%y%m%d%H%M} "
                             f"C) {now + timedelta(days=3):%y%m%d%H%M}\nE) RWY 33L CLSD")
    p.run()

    def kbos():
        return next(r for r in p.rows if r.icao == "KBOS")

    p.select_airport(p.rows.index(kbos()))
    assert kbos().assessment.flags["planning_min"]["approaches"] == ["ILS RWY 04R (CAT C)"]
    # click ILS 22L -> used for the flight, all approaches still listed
    p._approach_link(QUrl(f"use:{other}"))
    a = kbos().assessment
    assert a.flags["planning_min"]["approaches"] == ["ILS RWY 22L (CAT C)"] and a.flags["planning_min"]["ceiling_ft"] == 250
    ov = {o["approach"]: o for o in approach_overview(a)}
    assert ov["ILS RWY 22L (CAT C)"]["status"] == "USED" and ov["ILS RWY 22L (CAT C)"]["reason"] == "chosen by you"
    assert ov["ILS RWY 04R (CAT C)"]["status"] == "usable" and len(ov) == 3
    txt = p.approaches_view.toPlainText()
    assert "Your choice: ILS RWY 22L (CAT C) (250 ft / 1207 m). Recommended: ILS RWY 04R (CAT C) (200 ft / 805 m)" in txt
    assert p.info_tabs.currentWidget() is p.approaches_view
    # click the closed ILS 33L -> not silently replaced: the result says it cannot be used
    p._approach_link(QUrl(f"use:{closed}"))
    assert kbos().status == Status.UNKNOWN
    assert any("chosen by the dispatcher (ILS RWY 33L" in w for w in kbos().why)
    # back to automatic -> best approach again
    p._approach_link(QUrl("auto"))
    assert kbos().assessment.flags["planning_min"]["approaches"] == ["ILS RWY 04R (CAT C)"]
    assert "Recommended: ILS RWY 04R (CAT C) - lowest minimum" in p.approaches_view.toPlainText()
    # 'Change approach' menu in the result panel (operator 2026-12-04): usable ones selectable, closed one greyed
    acts = {a.text().split("  ")[0]: a for a in p.d_use_menu.actions() if a.text()}
    assert acts["Recommended (automatic: lowest usable minimum)"].isChecked()
    assert acts["ILS RWY 22L (CAT C)"].isEnabled() and not acts["ILS RWY 33L (CAT C)"].isEnabled()
    acts["ILS RWY 22L (CAT C)"].trigger()
    assert kbos().assessment.flags["planning_min"]["approaches"] == ["ILS RWY 22L (CAT C)"]
    acts = {a.text().split("  ")[0]: a for a in p.d_use_menu.actions() if a.text()}
    assert acts["ILS RWY 22L (CAT C)"].isChecked()
    # 'Show chart' in the result panel opens the chart of the approach used (operator 2026-12-04)
    from cleartogo.ui import chart_viewer
    shown = []
    monkeypatch.setattr(chart_viewer, "show_chart", lambda parent, icao, ch=None: shown.append((icao, ch)))
    assert not p.d_chart.isHidden()
    p.d_chart.click()
    assert shown[-1][0] == "KBOS" and shown[-1][1].runway == "22L"
    acts["Recommended (automatic: lowest usable minimum)"].trigger()
    assert kbos().assessment.flags["planning_min"]["approaches"] == ["ILS RWY 04R (CAT C)"]
    win.close()


def test_delete_flight_from_flights_list(qapp, tmp_path, monkeypatch):
    """Operator 2026-12-04: a saved flight can be deleted from the Dispatch Flow flights list."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    services = Services(tmp_path / "del.db")
    a = services.repo.save_flow(None, {"flight_no": "6H101", "dep": "LLBG", "dest": "LCLK"}, {})
    b = services.repo.save_flow(None, {"flight_no": "6H202", "dep": "LLBG", "dest": "LCLK"}, {})
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.refresh_flights()
    item = next(p.flight_list.item(r) for r in range(p.flight_list.count())
                if p.flight_list.item(r).data(df.Qt.ItemDataRole.UserRole) == b)
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a_, **k: df.QMessageBox.StandardButton.No)
    assert not p.delete_listed(item) and len(services.repo.list_flows()) == 2  # answered No: kept
    monkeypatch.setattr(df.QMessageBox, "question", lambda *a_, **k: df.QMessageBox.StandardButton.Yes)
    assert p.delete_listed(item)
    assert [f["id"] for f in services.repo.list_flows()] == [a] and p.flight_list.count() == 1
    win.close()


def test_click_status_shows_calculation(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PySide6.QtCore import QUrl
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(df.QDialog, "exec", lambda dlg: 0)
    services = Services(tmp_path / "why.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    services.repo.save_chart(_chart("KBOS", "33L", "RNAV", "NPA", 250, vis_value="1", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    p.vref.setText("135")  # USA airport: approach category from Vref (operator sheet) - no item for it
    now = datetime.now(timezone.utc)
    p.wx.setPlainText(f"TAF KBOS {now - timedelta(hours=1):%d%H%M}Z {now - timedelta(hours=1):%d%H}/"
                      f"{now + timedelta(hours=23):%d%H} 04008KT P6SM BKN030=")
    p.run()
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "KBOS"))
    listing = p.approaches_view.toPlainText()
    assert "Recommended" in listing and "Company minimum" not in listing  # the list stays simple
    k = next(i for i, o in enumerate(p._ov) if o["approach"].startswith("RNAV RWY 33L"))
    p._approach_link(QUrl(f"why:{k}"))
    detail = p._why_dialog.findChild(df.QTextBrowser).toPlainText()
    assert "How the minimum was built" in detail and "Company minimum" in detail
    assert "MDH raised 250 -> 320 ft" in detail and "OMA-10.1.5.2.3-01" in detail
    win.close()



def test_tick_checked_clears_item_and_updates_status(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PySide6.QtCore import QUrl
    from cleartogo.core.enums import Status
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "ack.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("KBOS")
    p.vref.setText("135")  # USA airport: approach category from Vref (operator sheet) - no item for it
    now = datetime.now(timezone.utc)
    p.wx.setPlainText(f"TAF KBOS {now - timedelta(hours=1):%d%H%M}Z {now - timedelta(hours=1):%d%H}/"
                      f"{now + timedelta(hours=23):%d%H} 04008KT P6SM BKN030=")
    p.notam_box.setPlainText(f"A0777/26 NOTAMN\nA) KBOS B) {now - timedelta(days=1):%y%m%d%H%M} "
                             f"C) {now + timedelta(days=3):%y%m%d%H%M}\nE) SOMETHING UNUSUAL ABOUT SIGNS")
    from PySide6.QtCore import QDate, QDateTime, QTime
    for w, t in ((p.std, now + timedelta(hours=1)), (p.sta, now + timedelta(hours=3))):  # inside the TAF (audit:
        w.setDateTime(QDateTime(QDate(t.year, t.month, t.day), QTime(t.hour, 0)))      # was wall-clock dependent)
    p.run()

    def kbos():
        return next(r for r in p.rows if r.icao == "KBOS")

    p.select_airport(p.rows.index(kbos()))
    # two items: the NOTAM, and (audit 2026-11-20) 'wind not checked' - KBOS has no runway records in this test
    assert kbos().status == Status.CONDITIONAL and len(kbos().conditions) == 2, (kbos().why, kbos().conditions)
    assert "Checked" in p.checks_view.toPlainText()
    k = next(i for i, x in enumerate(kbos().conditions) if x.startswith("NOTAM A0777/26"))
    p._check_link(QUrl(f"ack:{k}"))  # tick 'Checked' on the NOTAM
    assert kbos().status == Status.CONDITIONAL and len(kbos().conditions) == 1  # the wind item is still open
    assert kbos().acknowledged[0].startswith("NOTAM A0777/26")
    p._check_link(QUrl("ack:0"))  # tick the wind item too
    assert kbos().status == Status.VALID and kbos().conditions == []
    assert "Checked by you (2)" in p.checks_view.toPlainText()
    assert p.info_tabs.currentWidget() is p.checks_view
    # saved with the flight and restored when reopened
    fid = p.flow_id
    p.new_flight(confirm=False, open_drawer=False)
    p.load_flow(fid)
    assert kbos().status == Status.VALID and kbos().acknowledged
    # untick -> the item counts again
    p.select_airport(p.rows.index(kbos()))
    p._check_link(QUrl("unack:0"))
    assert kbos().status == Status.CONDITIONAL and len(kbos().conditions) == 1, (kbos().why, kbos().conditions)
    win.close()


def test_not_suitable_reasons_cannot_be_ticked():
    from cleartogo.engine.flow import FlowRow
    from cleartogo.core.enums import Status
    row = FlowRow("KBOS", "ALTN", "-", status=Status.INVALID, why=["TAF BASE: visibility below required"],
                  conditions=[])
    assert row.why and not row.conditions  # only 'to check' (CONDITIONAL) items get a 'Checked' box


def test_window_open_at_departure_is_same_day():
    from datetime import datetime, timezone
    from cleartogo.ui.pages.dispatch_flow import window_times
    etd = datetime(2026, 11, 19, 10, 10, tzinfo=timezone.utc)
    s, e = window_times("0825", "1437", etd)  # departure-area EDTO alternate: open at departure -> today
    assert (s, e) == (datetime(2026, 11, 19, 8, 25, tzinfo=timezone.utc), datetime(2026, 11, 19, 14, 37, tzinfo=timezone.utc))
    s, e = window_times("1159", "1437", etd)  # later today
    assert s.day == 19 and s.hour == 11 and e.hour == 14
    s, e = window_times("0500", "0800", etd)  # closed before departure -> tomorrow
    assert s.day == 20 and e.day == 20
    etd2 = datetime(2026, 11, 16, 22, 0, tzinfo=timezone.utc)
    s, e = window_times("2330", "0115", etd2)  # crosses midnight
    assert (s.day, s.hour, e.day, e.hour) == (16, 23, 17, 1)


def test_explanation_popup(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PySide6.QtCore import QUrl
    from cleartogo.core.models import AirportInfo
    from cleartogo.engine.explain import explain_minimum
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "exp.db")
    services.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    services.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.alt_in.setText("KBOS")
    p._add_alt()
    now = datetime.now(timezone.utc)
    p.wx.setPlainText(f"TAF KBOS {now - timedelta(hours=1):%d%H%M}Z {now - timedelta(hours=1):%d%H}/"
                      f"{now + timedelta(hours=23):%d%H} 04008KT P6SM BKN030=")
    p.run()
    i = next(n for n, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(i)
    assert "Explanation" in p.detail.toPlainText()
    sections = dict(explain_minimum(p.rows[i].assessment))
    assert "the chart gives DH 200 ft, 1/2 SM" in sections["1. Chart"][0]
    plan = " ".join(sections["4. Planning minimum for the destination alternate"])
    assert "USA alternate table" in plan and "600 ft" in plan  # 200 + 400 ft (one facility)
    assert sections["5. Result"][0].startswith("The TAF must show at least: ceiling 600 ft")
    p._detail_link(QUrl("#explain"))
    text = p._explain_dialog.findChild(df.QTextBrowser).toPlainText()
    assert "1. Chart" in text and "4. Planning minimum" in text and "5. Result" in text
    win.close()


def test_afp_kept_with_the_flight(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    win = MainWindow(Services(tmp_path / "afp.db"))
    p = win.page("Dispatch Flow")
    afp = "(FPL-TST001-IS -A332/H-SDE3FGHIJ1RWXY/LB1D1 -LLBG2230 -N0459F340 DCT -LCLK0100 LCPH)"
    p.afp.setPlainText(afp)
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.run()
    fid = p.flow_id
    p.open_drawer()  # 'Edit flight' does not touch the AFP
    assert p.afp.toPlainText() == afp
    p.close_drawer()
    p.new_flight(confirm=False, open_drawer=False)
    assert p.afp.toPlainText() == ""
    p.load_flow(fid, calculate=False)  # reopened from the Dashboard: AFP restored
    assert p.afp.toPlainText() == afp
    win.close()


def _make_pdf(path, pages):
    """Small PDF with one text page per entry (fictional data); None = a page with an image only (scan)."""
    import pymupdf
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text is None:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
            pix.clear_with(200)
            page.insert_image(pymupdf.Rect(50, 50, 300, 300), pixmap=pix)
        else:
            page.insert_text((40, 60), text, fontname="cour", fontsize=9)
    doc.save(str(path))
    doc.close()


def test_import_tafs_and_notams_from_pdf(qapp, tmp_path, monkeypatch):
    pytest.importorskip("pymupdf")
    from cleartogo.parsers.pdf_text import PdfTextError
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    taf = tmp_path / "tafs.pdf"
    _make_pdf(taf, ["TAF KJFK 191720Z 1918/2024 22012KT P6SM FEW040\n  TEMPO 1920/1924 4SM -SHRA BKN020=",
                    "TAF CYYT 191700Z 1918/2018 24015KT P6SM SCT030="])
    notam = tmp_path / "notams.pdf"
    _make_pdf(notam, ["C0003/26 NOTAMN\nA) KJFK B) 2611160000 C) PERM\nE) RWY 13L/31R CLSD"])
    scan = tmp_path / "scan.pdf"
    _make_pdf(scan, [None])
    win = MainWindow(Services(tmp_path / "pdf.db"))
    p = win.page("Dispatch Flow")
    assert p.import_taf_file(str(taf)) == 2  # both pages
    assert "TAF CYYT 191700Z" in p.wx.toPlainText() and "TEMPO 1920/1924" in p.wx.toPlainText()
    assert p.import_notam_file(str(notam)) == 1
    assert "RWY 13L/31R CLSD" in p.notam_box.toPlainText()
    with pytest.raises(PdfTextError):  # scanned PDF: refused, never guessed
        p.import_taf_file(str(scan))
    # button path: the error is shown, the box is unchanged
    before = p.wx.toPlainText()
    shown = []
    monkeypatch.setattr(df.QFileDialog, "getOpenFileName", lambda *a, **k: (str(scan), ""))
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    p._import_tafs()
    assert shown and "no text" in shown[0] and p.wx.toPlainText() == before
    # the imported TAFs and NOTAMs reach their airports
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    fl, _ = p.build_flight()
    inp = p.build_inputs(fl)["KJFK"]
    assert "RWY 13L/31R CLSD" in inp.notam_raw
    win.close()


def test_mouse_wheel_never_changes_a_time(qapp, tmp_path):
    """Scrolling the page over a time field must not change it (operator 2026-11-20)."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "wheel.db"))
    win.resize(1200, 700)
    win.show()
    p = win.page("Dispatch Flow")
    win.navigate("Dispatch Flow")  # reached from the flights board (redesign 2026-12-24)
    p.open_drawer()
    qapp.processEvents()

    def wheel(w):
        pos = QPointF(w.rect().center())
        ev = QWheelEvent(pos, QPointF(w.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, -120),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QtWidgets.QApplication.sendEvent(w, ev)
        qapp.processEvents()

    from PySide6.QtCore import QEvent
    from PySide6.QtTest import QTest
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QDate, QDateTime, QTime
    p.std.setDateTime(QDateTime(QDate(2026, 11, 15), QTime(10, 0)))  # mid-month: 'Up' on the day always changes it
    before = p.std.dateTime()
    win.nav.setFocus()
    wheel(p.std.lineEdit())  # a real wheel arrives at the field's inner text part
    assert p.std.dateTime() == before  # hovering: the time stays
    assert not p.std.hasFocus()  # and the field is not selected by the wheel
    assert p.std.focusPolicy() == Qt.FocusPolicy.StrongFocus and p.wx.focusPolicy() != Qt.FocusPolicy.WheelFocus
    # editable text box not clicked: the wheel scrolls the page around it, the box is not selected
    p.wx.setPlainText(chr(10).join(f"TAF LINE {k}" for k in range(80)))
    p.open_drawer(p.wx)  # the TAF box is on the 'TAF and NOTAM' step
    qapp.processEvents()
    win.nav.setFocus()
    box_bar = p.wx.verticalScrollBar()
    box_bar.setValue(0)
    wheel(p.wx.viewport())
    assert box_bar.value() == 0 and not p.wx.hasFocus()
    p.wx.setFocus()  # clicked into the box: it scrolls its own text
    qapp.processEvents()
    wheel(p.wx.viewport())
    assert box_bar.value() > 0
    p.open_drawer(p.std)  # back to the 'Flight' step
    qapp.processEvents()
    win.nav.setFocus()
    le = p.std.lineEdit()  # even clicked on the day: the wheel does not change it
    QTest.mouseClick(le, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(8, le.height() // 2))
    wheel(p.std)
    assert p.std.dateTime() == before
    QTest.keyClick(le, Qt.Key.Key_Up)  # the keyboard still changes it
    assert p.std.dateTime() != before
    win.close()


def test_pasted_afp_is_drawn_on_edto_map(qapp, tmp_path, monkeypatch):
    from pathlib import Path
    import cleartogo.config as config
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))  # never scan the real Downloads
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path / "data")
    win = MainWindow(Services(tmp_path / "afpmap.db"))
    p, m = win.page("Dispatch Flow"), win.page("EDTO Map")
    afp = ("(FPL-TST001-IS -A332/H-SDE3FGHIJ1RWXY/LB1D1 -LLBG2230 -N0470F340 DCT 57N020W DCT 5530N04000W DCT "
           "-KJFK1158 KBOS -DOF/261119 RALT/BIKF CYYT)")
    p.afp.setPlainText(afp)
    assert p._afp_timer.isActive()  # pasting starts the transfer
    p._afp_timer.timeout.emit()
    assert m.fpl.toPlainText() == afp
    names = [r.name for r in m.canvas.route]
    assert names[0] == "LLBG" and names[-1] == "KJFK" and "57N020W" in names
    assert {c["icao"] for c in m.canvas.circles if c["kind"] == "EA"} == {"BIKF", "CYYT"}
    assert p.dep.text() == ""  # only 'Fill from AFP' fills the flight
    win.close()


def test_check_item_opens_the_notam_highlighted(qapp, tmp_path, monkeypatch):
    """Operator 2026-11-22: a NOTAM in 'To check' links to that NOTAM in the NOTAMs tab, highlighted (FICTIONAL)."""
    from PySide6.QtCore import QDate, QDateTime, QTime, QUrl
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    sv = Services(tmp_path / "chk.db")
    sv.repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    sv.repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    win = MainWindow(sv)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=10)
    p.dep.setText("LLBG"); p.dest.setText("KBOS")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p._refresh_airports()
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
    p.wx.setPlainText(f"TAF KBOS {v0:%d%H%M}Z {v0:%d%H}/{v1:%d%H} 04012KT P6SM BKN030=\n")
    p.notam_box.setPlainText("A9998/26 NOTAMN\nQ) KZBW/QPIXX/I/NBO/A/000/999/\nA) KBOS B) 2601010000 C) PERM\n"
                             "E) RNAV (RNP) Y RWY 16 APCH: TSTAA-TSTBB TRANSITION NOT AUTH")
    p.run()
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "KBOS"))
    row = p.rows[p.sel]
    assert any(c.startswith("NOTAM A9998/26 to review") for c in row.conditions)
    assert "gonotam:A9998%2F26" in p.checks_view.toHtml() and "show NOTAM" in p.checks_view.toPlainText()
    p.info_tabs.setCurrentWidget(p.checks_view)
    p._check_link(QUrl("gonotam:A9998%2F26"))
    # operator 2026-12-13: a pop-up (original + plain language); the Checks tab stays open
    assert p.info_tabs.currentWidget() is p.checks_view
    dlg = p._decoder_dialog
    assert dlg.isVisible() and dlg.current.notam.notam_id == "A9998/26"
    assert "TSTAA-TSTBB TRANSITION NOT AUTH" in dlg.view.toPlainText()  # the original, unchanged
    assert "not authorised" in dlg.view.toPlainText()  # and in plain language
    dlg.close()
    win.close()


def test_audit_notam_and_taf_gaps_reach_the_result(qapp, tmp_path, monkeypatch):
    """Audit 2026-11-22: outages that could not be applied automatically must show on the airport line, and a
    glide-path-only outage leaves the LOC approach (FICTIONAL minima)."""
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.enums import Status
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    sv = Services(tmp_path / "audit.db")
    sv.repo.save_airport_header(AirportInfo("LCLK", "LCLK"))
    sv.repo.save_chart(_chart("LCLK", "22", "ILS", "CAT I", 200, rvr_value="550", rvr_unit="M"))
    sv.repo.save_chart(_chart("LCLK", "22", "LOC", "NPA", 400, vis_value="1200", vis_unit="M"))
    sv.repo.save_chart(_chart("LCLK", "04", "VOR", "NPA", 500, vis_value="1500", vis_unit="M"))
    win = MainWindow(sv)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=3)
    p.dep.setText("LLBG"); p.dest.setText("LCLK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-ABI"); p._reg_entered()
    p._refresh_airports()
    v0, v1 = now - timedelta(hours=1), now + timedelta(hours=27)
    head = f"TAF LCLK {v0:%d%H%M}Z {v0:%d%H}/{v1:%d%H} "
    b, c = f"{now - timedelta(days=1):%y%m%d%H%M}", f"{now + timedelta(days=3):%y%m%d%H%M}"

    def run(notam, taf="22010KT 9999 FEW030"):
        p.wx.setPlainText(head + taf + "=")
        p.notam_box.setPlainText(f"A7001/26 NOTAMN\nA) LCLK B) {b} C) {c}\nE) {notam}" if notam else "NIL")
        p.run()
        return next(r for r in p.rows if r.icao == "LCLK")

    def only_wind_item(row):
        """No runway records in this test (approach database only): since the 2026-11-20 audit the wind is then an
        item to check. Nothing else may be open."""
        return (row.status == Status.CONDITIONAL and len(row.conditions) == 1
                and row.conditions[0].startswith("Wind not checked"))

    for text in ("ILS U/S", "VOR LCA U/S", "RWY 22 ALS LEN REDUCED TO 420M"):
        row = run(text)
        assert row.status == Status.CONDITIONAL, text
        assert any(x.startswith("NOTAM A7001/26 to review") for x in row.conditions), text
    # glide path only: ILS lost, LOC RWY 22 used (400 ft / 1200 m)
    row = run("ILS GP RWY 22 U/S")
    assert only_wind_item(row) and row.approach.startswith("LOC RWY 22") and "400 ft" in row.final_minima
    # REIL without a Q-code: + 400 m on the LOC approach (OM-A 10.1.5.2.3 note 3); the ILS is still the best
    row = run("RWY 22 REIL U/S")
    assert row.approach.startswith("ILS RWY 22") and only_wind_item(row)
    loc = next(c for c in row.assessment.flags["minima_calc"] if c["approach"].startswith("LOC"))
    assert any("+400 m" in s["text"] for s in loc["steps"])
    # cut-off TAF (no cloud group): the LOC ceiling requirement cannot be checked -> not SUITABLE on it
    row = run("ILS RWY 22 U/S", taf="22010KT 3000 BR")
    assert row.status == Status.UNKNOWN and any("ceiling height unknown" in w for w in row.why)
    win.close()


def test_same_package_in_both_boxes_uses_each_notam_once(qapp, tmp_path, monkeypatch):
    """Audit 2026-11-22: the same text in the TAF box and the NOTAM box gives each NOTAM once."""
    from cleartogo.parsers.notam import parse_notams
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "dup.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("LCLK")
    both = ("TAF LCLK 161100Z 1612/1718 04012KT 9999 BKN030=\n\n"
            "A0001/26 NOTAMN\nA) LCLK B) 2611160000 C) PERM\nE) RWY 04/22 CLSD\n\n"
            "A0002/26 NOTAMN\nA) LCLK B) 2611160000 C) PERM\nE) TWY B CLSD")
    p.wx.setPlainText(both)
    p.notam_box.setPlainText(both)
    fl, _ = p.build_flight()
    inp = p.build_inputs(fl)["LCLK"]
    assert [n.notam_id for n in parse_notams(inp.notam_raw)] == ["A0001/26", "A0002/26"]
    assert inp.taf_raw.startswith("TAF LCLK")
    win.close()


@pytest.mark.dispatcher_not_named
def test_dispatcher_name_is_required(qapp, tmp_path, monkeypatch):
    """Operator 2026-12-13: every new flight needs the dispatcher name (Flight step, under Captain). Calculate refuses
    without it; it is saved with the flight, shown in the header and the report; a new flight starts empty again."""
    from cleartogo.reports.html_report import render_html
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    shown = []
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    win = MainWindow(Services(tmp_path / "disp.db"))
    p = win.page("Dispatch Flow")
    assert p.dispatcher.text() == "" and "required" in p.dispatcher_lbl.text() and p.dispatcher.styleSheet()
    p.dep.setText("XDMA")
    p.dest.setText("XDMB")
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.run()
    assert p.last is None and shown and "dispatcher name" in shown[-1].lower()
    assert any("Dispatcher name not entered" in t for its in p.step_issue_list for _, t in its) \
        if hasattr(p, "step_issue_list") else True
    p.dispatcher.setText("  Dana   Levi ")
    assert p.dispatcher_lbl.text() == "Dispatcher" and not p.dispatcher.styleSheet()
    p.run()
    assert p.last is not None and p.last.flight.dispatcher_name == "Dana Levi"
    assert "Dispatcher Dana Levi" in p.sub_lbl.text()
    assert "Dana Levi" in render_html(p.last)
    st = p.flow_state()
    assert st["dispatcher"] == "Dana Levi"
    fid = p.services.repo.save_flow(None, st, {})
    p.new_flight(confirm=False, open_drawer=False)
    assert p.dispatcher.text() == ""  # a new flight: enter the name again
    p.load_flow(fid)
    assert p.dispatcher.text() == "Dana Levi" and p.last is not None
    st.pop("dispatcher")  # a flight saved before 2026-12-13: reopened, not recalculated until named
    fid2 = p.services.repo.save_flow(None, st, {})
    p.load_flow(fid2)
    assert p.dispatcher.text() == "" and p.last is None and p.rows == []
    win.close()


@pytest.mark.captain_not_chosen
def test_captain_is_a_required_choice(qapp, tmp_path, monkeypatch):
    """Q37 (operator 2026-11-21): no default captain - Calculate refuses until Experienced / Inexperienced is chosen;
    an old saved flight with the tick box unticked is reopened without a choice and is not recalculated."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    shown = []
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    win = MainWindow(Services(tmp_path / "cap.db"))
    p = win.page("Dispatch Flow")
    assert p.captain.currentData() == ""
    assert "required" in p.captain_lbl.text() and p.cap_exp.styleSheet()  # highlighted until chosen
    assert not p.cap_exp.isChecked() and not p.cap_inexp.isChecked()
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.run()
    assert p.last is None and shown and "captain" in shown[-1].lower()
    p.captain.setCurrentIndex(p.captain.findData("INEXPERIENCED"))
    assert p.captain_lbl.text() == "Captain" and not p.cap_exp.styleSheet()  # normal once chosen
    assert p.cap_inexp.isChecked() and not p.cap_exp.isChecked()
    p.cap_exp.click()  # the choice cards set the captain
    assert p.captain.currentData() == "EXPERIENCED"
    p.cap_inexp.click()
    assert p.captain.currentData() == "INEXPERIENCED"
    p.run()
    assert p.last is not None and p.last.flight.commander_category == "INEXPERIENCED"
    assert p.flow_state()["captain"] == "INEXPERIENCED"
    # old saved state: tick box unticked -> ambiguous -> no captain, no recalculation
    st = p.flow_state()
    st.pop("captain")
    st["inexperienced"] = False
    fid = p.services.repo.save_flow(None, st, {})
    p.load_flow(fid)
    assert p.captain.currentData() == "" and p.last is None and p.rows == []
    p.new_flight(confirm=False, open_drawer=False)
    assert p.captain.currentData() == ""
    win.close()


def test_rvr_or_visibility_chosen_in_a_drop_down(qapp, monkeypatch):
    """Operator 2026-11-28: '550M' typed for a chart RVR 550 was saved as a VISIBILITY and raised to the OM-A CAT I
    visibility minimum (800 m). The kind is now chosen in a drop-down (no default), with its unit."""
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.pages.dispatch_flow import ApproachEntryDialog
    warned = []
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: warned.append(a[-1]))
    d = ApproachEntryDialog("XAAA", "M")
    d.rwy.setText("19")
    d.type.setCurrentText("ILS")
    d.height.setText("200")
    d.val1.setText("550")
    d._ok()  # kind not chosen -> not saved
    assert d.chart is None and warned
    d.kind1.setCurrentIndex(d.kind1.findData("RVR"))
    assert d.unit1.currentText() == "M" and [d.unit1.itemText(i) for i in range(d.unit1.count())] == ["M", "FT"]
    assert "RVR 550 M" in d.preview.text()
    d._ok()
    m = d.chart.minima_for("C")
    assert (m.rvr_value, m.rvr_unit, m.vis_value) == ("550", "M", "")
    # visibility in statute miles at a US airport, plus an RVR in feet on the second line
    u = ApproachEntryDialog("KXXX", "SM", rvr_unit="FT")
    u.rwy.setText("04")
    u.height.setText("200")
    u.kind1.setCurrentIndex(u.kind1.findData("VIS"))
    assert u.unit1.currentText() == "SM"
    u.val1.setText("1/2")
    u.kind2.setCurrentIndex(u.kind2.findData("RVR"))
    assert u.unit2.currentText() == "FT"
    u.val2.setText("1800")
    u._ok()
    m = u.chart.minima_for("C")
    assert (m.vis_value, m.vis_unit, m.rvr_value, m.rvr_unit) == ("1/2", "SM", "1800", "FT")
    # the same kind twice is refused
    w = ApproachEntryDialog("XAAA", "M")
    w.set_minimum_text("RVR 550M")
    w.kind2.setCurrentIndex(w.kind2.findData("RVR"))
    w.val2.setText("600")
    assert w._minimum() is None


def test_enter_approach_from_panel_opens_the_airport_shown(qapp, tmp_path, monkeypatch):
    """Operator 2026-11-28: 'RVR550' at BIKF was read as FEET - the panel's 'Enter approach...' opened the window for
    the row selected in step 5 (a Canadian airport) when BIKF was not found there. It now always uses the airport
    shown, and the window states the units."""
    from cleartogo.engine.flow import FlowRow
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "units.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("CYYR")  # Canadian: RVR in feet; selected in the step 5 table
    p._refresh_airports()
    p.ap_table.selectRow(next(r for r in range(p.ap_table.rowCount()) if p.ap_table.item(r, 0).text() == "CYYR"))
    p.rows, p.sel = [FlowRow("BIKF", "EDTO", "-")], 0  # BIKF on the board, not in the step 5 table
    opened = []

    def fake_exec(self):
        opened.append((self.icao, self.rvr_unit, self.units.text()))
        return False
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", fake_exec)
    p._approach_for_selected("enter")
    assert opened and opened[0][0] == "BIKF" and opened[0][1] == "M"
    assert "(RVR metres, visibility metres)" in opened[0][2]
    win.close()


def test_edit_with_all_saved_approaches_asks_which_one(qapp, tmp_path, monkeypatch):
    """Operator 2026-11-28: with 'All saved approaches' selected, Edit asks which approach to open (it used to refuse);
    the step 5 table is tall enough for its rows."""
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    from PySide6.QtWidgets import QInputDialog
    services = Services(tmp_path / "pick.db")
    services.repo.save_airport_header(AirportInfo("CYYR", "CYYR", country="CA"))
    services.repo.save_chart(_chart("CYYR", "08", "ILS", "CAT I", 200, rvr_value="2600", rvr_unit="FT"))
    services.repo.save_chart(_chart("CYYR", "26", "RNAV", "NPA", 400, vis_value="1", vis_unit="SM"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dest.setText("CYYR")
    p._refresh_airports()
    assert p.ap_table.minimumHeight() >= 6 * p.ap_table.verticalHeader().defaultSectionSize()
    p.ap_table.selectRow(next(r for r in range(p.ap_table.rowCount()) if p.ap_table.item(r, 0).text() == "CYYR"))
    asked, opened = [], []
    monkeypatch.setattr(QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: (asked.append(a[3]) or (a[3][1], True))))
    monkeypatch.setattr(df.ApproachEntryDialog, "exec", lambda dlg: opened.append(dlg.rwy.text()) or False)
    p._edit_approach()
    assert len(asked[0]) == 2 and opened == ["26"]  # the second approach chosen in the list was opened
    win.close()


def test_step2_and_step3_lists_show_every_airport(qapp, tmp_path):
    """Operator 2026-11-29: 'Edit flight' showed one EDTO airport in a small box - the step 2 / 3 lists are now as
    tall as their rows (no scroll bar), and the Suggest button is on its own line (not cut off)."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "lists.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("KJFK")
    for c in ("BIKF", "CYYR", "CYQX", "EINN", "LPLA"):
        p.edto_in.setText(c); p.edto_from.setText("0100"); p.edto_to.setText("0300"); p._add_edto()
    for c in ("KBOS", "KEWR", "KPHL"):
        p.alt_in.setText(c); p._add_alt()
    t = p.edto_table
    rows_h = sum(t.rowHeight(r) for r in range(t.rowCount()))
    assert t.rowCount() == 5 and t.height() >= t.horizontalHeader().sizeHint().height() + rows_h
    a = p.alt_list
    assert a.height() >= 3 * a.sizeHintForRow(0)
    # reopen (Edit flight): same heights from the saved state
    state = p.flow_state()
    p.new_flight(confirm=False, open_drawer=False)
    assert p.edto_table.rowCount() == 0
    fid = p.services.repo.save_flow(None, state, {})
    p.load_flow(fid, calculate=False)
    assert p.edto_table.rowCount() == 5 and p.edto_table.height() >= rows_h
    win.close()


def test_chart_button_per_approach(qapp, tmp_path, monkeypatch):
    """Step 5: a 'Chart' button next to each approach opens the chart of the chosen approach (operator 2026-12-04)."""
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui import chart_viewer
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    services = Services(tmp_path / "chartbtn.db")
    repo = services.repo
    repo.save_airport_header(AirportInfo("KBOS", "KBOS"))
    repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, rvr_value="1800", rvr_unit="FT"))
    repo.save_chart(_chart("KBOS", "22L", "RNAV", "NPA", 400, vis_value="1", vis_unit="SM"))
    shown = []
    monkeypatch.setattr(chart_viewer, "show_chart", lambda parent, icao, ch=None: shown.append((icao, ch)))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.dest.setText("KBOS")
    p._refresh_airports()
    combo = p.ap_table.cellWidget(0, 2)
    combo.setCurrentIndex(combo.findText("RNAV", flags=__import__("PySide6.QtCore").QtCore.Qt.MatchFlag.MatchStartsWith))
    p.ap_table.cellWidget(0, 3).click()
    assert shown[-1][0] == "KBOS" and shown[-1][1].runway == "22L"
    combo.setCurrentIndex(0)  # 'All saved approaches' before Calculate: the first straight-in approach
    p.ap_table.cellWidget(0, 3).click()
    assert shown[-1][1].runway == "04R"


def test_flight_entry_is_a_step_window(qapp, tmp_path):
    """Redesign 'New flight 1' (operator 2026-12-04): a centred window with one step per section; any step can be
    opened, the step list shows what is complete, the last step reviews the flight and calculates."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    from datetime import UTC, datetime, timedelta
    t0 = datetime.now(UTC) - timedelta(hours=1)  # TAFs valid from an hour ago for 30 h (any day the suite runs)
    t1 = t0 + timedelta(hours=30)
    taf_valid = f"{t0:%d%H}00Z {t0:%d%H}/{t1:%d%H}"
    win = MainWindow(Services(tmp_path / "steps.db"))
    win.resize(1400, 900)
    win.show()
    win.navigate("Dispatch Flow")
    p = win.page("Dispatch Flow")
    p.new_flight(confirm=False)  # a new flight opens on the AFP step
    qapp.processEvents()
    assert p.drawer.isVisible() and p.drawer.parentWidget() is win and p.step_stack.currentIndex() == 0
    assert p.dlg_kind.text() == "NEW FLIGHT" and p.next_btn.text() == "Next: Flight"
    r = p.drawer.geometry()
    assert abs(r.center().x() - win.rect().center().x()) <= 2  # centred over the whole window
    p.open_drawer(p.wx)  # 'Paste TAF / NOTAM' opens the TAF step
    assert p.step_stack.currentIndex() == 4 and p.wx.isVisible()
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    p.wx.setPlainText(f"TAF LCLK {taf_valid} 27010KT 9999 FEW030")
    qapp.processEvents()
    # not reached yet / being edited: no red before the dispatcher got there (operator 2026-12-04)
    assert p.step_list.item(1).data(STEP_DONE_ROLE()) == "todo"
    assert p.step_list.item(4).data(STEP_DONE_ROLE()) == "todo"
    p.go_step(1)
    p.go_step(5)  # Flight and TAF steps left: their problems show now
    qapp.processEvents()
    assert p.step_list.item(1).data(STEP_SUB_ROLE()).startswith("Captain not chosen")  # worst problem first
    assert p.step_list.item(1).data(STEP_DONE_ROLE()) == "error"  # captain not chosen yet
    # a TAF only for LCLK: the departure has none -> red, named; no NOTAM -> also listed
    assert p.step_list.item(4).data(STEP_DONE_ROLE()) == "error"
    assert "No TAF for LLBG" in p.step_list.item(4).data(STEP_SUB_ROLE())
    assert ("warn", "No NOTAM pasted (type NIL if checked and none)") in p.step_issue_list[4]
    p.go_step(6)
    qapp.processEvents()
    assert p.next_btn.text() == "Calculate" and "Before you calculate" in p.review.toPlainText()
    p.cap_exp.click()
    qapp.processEvents()
    # captain chosen; no registration -> amber, not a green tick
    assert p.step_list.item(1).data(STEP_DONE_ROLE()) == "warn"
    assert "Registration missing" in p.step_list.item(1).data(STEP_SUB_ROLE())
    p.sta.setDateTime(p.std.dateTime().addSecs(-3600))  # STA before STD -> red
    qapp.processEvents()
    assert ("error", "STA is not after STD") in p.step_issue_list[1]
    p.sta.setDateTime(p.std.dateTime().addSecs(3 * 3600))
    p.wx.setPlainText(f"TAF LLBG {taf_valid} 27010KT 9999 FEW030\n"
                      f"TAF LCLK {taf_valid} 27010KT 9999 FEW030")
    p.notam_box.setPlainText("NIL")
    qapp.processEvents()
    assert p.step_list.item(4).data(STEP_DONE_ROLE()) in ("ok", "warn")  # warn only if the TAFs miss the times
    assert not any(lv == "error" for lv, _t in p.step_issue_list[4])
    p.next_btn.click()  # Calculate on the last step
    assert p.last is not None and not p.drawer.isVisible()
    win.close()


def STEP_SUB_ROLE():  # noqa: N802 - helpers for the step list roles
    from cleartogo.ui.route_board import STEP_SUB
    return STEP_SUB


def STEP_DONE_ROLE():  # noqa: N802
    from cleartogo.ui.route_board import STEP_DONE
    return STEP_DONE


def test_flight_screen_goes_back_to_the_flights_board(qapp, tmp_path):
    """Redesign 2026-12-24: the flights board replaces the saved flights list beside the flight."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "panel.db"))
    win.resize(1400, 900)
    win.show()
    p = win.page("Dispatch Flow")
    win.navigate("Dispatch Flow")
    p.refresh()
    assert p.flights_panel.isHidden() and win.nav.item(win.nav.currentRow()).text() == "Dashboard"
    p.board_btn.click()
    assert win.current_page_name() == "Dashboard"
    win.close()


def test_flow_checklist_order_and_passed_items():
    """Result panel checklist (operator 2026-12-04): failed first, then not determined, to check, passed."""
    from cleartogo.core.enums import Status
    from cleartogo.engine.flow import FlowRow, flow_checklist
    row = FlowRow("XDST", "DEST", "05 0900Z-1000Z", approach="ILS RWY 13L", final_minima="300 ft / VIS 1500 m (x)")
    row.wx_status, row.wx_why = Status.INVALID, ["TAF FM050900: visibility 800 m below required visibility 1500 m"]
    row.other_items = [(Status.CONDITIONAL, "Wind not checked - no runway data for this airport."),
                       (Status.UNKNOWN, "Approach: minima missing"),
                       (Status.CONDITIONAL, "NOTAM A1/26 to review: RWY 13L ILS GP U/S"),
                       (Status.CONDITIONAL, "NOTAM A2/26 to review: TWY B CLSD")]
    items = flow_checklist(row)
    assert [i["level"] for i in items] == ["fail", "unknown", "check", "check"]
    assert items[0]["name"] == "Weather" and "800 m" in items[0]["text"]
    assert items[1]["name"] == "Approach" and items[2]["name"] == "Wind"
    assert items[3]["name"] == "NOTAMs" and items[3]["text"].startswith("2 NOTAM(s) to review - A1/26, A2/26")
    ok = FlowRow("XDST", "DEST", "-", approach="ILS RWY 13L", final_minima="200 ft / VIS 800 m (x)")
    ok.wx_status = Status.VALID
    assert flow_checklist(ok) == [{"level": "ok", "name": "Weather", "text": "TAF meets 200 ft / VIS 800 m in the window"}]


def test_new_flight_button_asks_first(tmp_path, monkeypatch):
    """The 'New flight' button's clicked(bool) reached new_flight() as confirm=False, so a flight was cleared without
    asking (found 2026-12-07). Click the real button."""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    asked = []
    monkeypatch.setattr(df.QMessageBox, "question",
                        lambda *a, **k: asked.append(a[1]) or df.QMessageBox.StandardButton.No)
    win = MainWindow(Services(tmp_path / "n.db"))
    try:
        p = win.page("Dispatch Flow")
        monkeypatch.setattr(p, "_has_flight", lambda: True)
        p.new_btn.click()
        assert asked == ["New flight"]
    finally:
        win.close()


def test_enroute_airports_have_their_own_remove_button_and_clear_all(qapp, tmp_path):
    """Operator 2026-12-13: a row could not be selected to remove it ('Remove selected' was off the edge) - each
    en-route / EDTO airport row has its own Remove button, and 'Clear all' empties the list. FICTIONAL airports."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "rm.db"))
    p = win.page("Dispatch Flow")
    p.new_flight(confirm=False, open_drawer=False)
    for icao in ("XDMA", "XDMB", "XDMC"):
        p.edto_in.setText(icao)
        p.edto_from.setText("0100")
        p.edto_to.setText("0300")
        p._add_edto()
    t = p.edto_table
    assert [r[0] for r in p._edto_rows()] == ["XDMA", "XDMB", "XDMC"]
    assert all(t.cellWidget(r, 4).text() == "Remove" for r in range(3))
    b = t.cellWidget(0, 4)  # not cut (1.0.79): the column and the row fit the styled button
    assert t.columnWidth(4) >= b.sizeHint().width() and t.rowHeight(0) >= b.sizeHint().height()
    t.cellWidget(1, 4).click()
    assert [r[0] for r in p._edto_rows()] == ["XDMA", "XDMC"]
    assert t.selectionBehavior() == t.SelectionBehavior.SelectRows  # a click selects the whole row
    p.clear_edto_btn.click()
    assert p._edto_rows() == [] and t.rowCount() == 0
    win.close()


def test_edto_type_defaults_to_180_min_for_approved_aircraft(qapp, tmp_path):
    """Operator 2026-12-19: the EDTO type of the New flight window defaults to 180 min when the aircraft is approved
    for it (OPR-EDTO180-001); 120 min otherwise; a type picked by hand is kept; a new flight starts again at 180."""
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "k180.db"))
    p = win.page("Dispatch Flow")
    p.reg.setText("4X-ABI"); p._reg_entered()  # approved for 180 in the built-in rules
    assert p.edto_kind.currentData() == "EDTO 180"
    p.reg.setText("4X-ZZZ"); p._reg_entered()  # not approved: 120 min
    assert p.edto_kind.currentData() == "EDTO"
    p.reg.setText("4X-ABI"); p._reg_entered()
    p.edto_kind.setCurrentIndex(p.edto_kind.findData("EDTO"))
    p.edto_kind.activated.emit(p.edto_kind.currentIndex())  # dispatcher picks 120 by hand
    p._reg_entered()
    assert p.edto_kind.currentData() == "EDTO"
    p.new_flight(confirm=False, open_drawer=False)
    p.reg.setText("4X-ABI"); p._reg_entered()
    assert p.edto_kind.currentData() == "EDTO 180"
    win.close()


def test_notam_filter_hides_kinds_but_never_caution(qapp, tmp_path, monkeypatch):
    # operator 2026-12-25: a filter of the NOTAM kinds to list; CAUTION always listed; the checks unchanged
    from test_dispatch_aids import _flow
    notams = ("A0001/26 NOTAMN A) KBOS B) 2601010000 C) 2712312359 E) TWY A1 CLSD\n\n"
              "A0002/26 NOTAMN A) KBOS B) 2601010000 C) 2712312359 E) RWY 15R/33L CLSD\n\n"
              "A0003/26 NOTAMN A) KBOS B) 2601010000 C) 2712312359 E) RWY 04R RLLS U/S")
    win, p = _flow(tmp_path, monkeypatch, notams=notams)
    k = next(i for i, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(k)
    before = [list(r.conditions) for r in p.rows]
    from PySide6.QtCore import QUrl
    p._notam_link(QUrl("notams:all"))
    # default (operator 2026-12-25): every NOTAM listed, the relevant ones marked first, the taxiway INFO
    assert all(cb.isChecked() for cb in p.notam_filter_boxes.values())
    text = p.notam_view.toPlainText()
    assert "A0001/26" in text and "NO EFFECT" in text and p.notam_filter_btn.text() == "Filter: all kinds"
    assert text.index("A0002/26") < text.index("A0001/26")          # CAUTION (closure) before INFO
    p.notam_filter_boxes["taxiway"].setChecked(False)
    text = p.notam_view.toPlainText()
    assert "not listed by your filter (Taxiways / aprons): A0001/26" in text
    assert "A0002/26" in text and "Filter: 1 kind(s) hidden" == p.notam_filter_btn.text()
    assert not p.notam_filter_boxes["closure"].isEnabled()          # CAUTION kinds cannot be unticked
    assert [list(r.conditions) for r in p.rows] == before            # display only
    p.set_hidden_notam_groups(set())
    assert p.notam_filter_boxes["taxiway"].isChecked() and "\nA0001/26\n" in p.notam_view.toPlainText()
    assert "not listed by your filter" not in p.notam_view.toPlainText()
