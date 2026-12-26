"""Fuel tankering - destination temperature at landing (operator 2026-12-20, OM-A 10.1.8.2, rule OPR-TMP-001).

Limits from the rule: above 10 degC may be considered; 10 to 5 not recommended; below 5 not permitted (minimum refuel
exception). Applies on every flight; visible moisture around landing is warned. Hand-checked values.
"""

import copy
import io
import json
from datetime import UTC, datetime, timedelta

from cleartogo.core.enums import Status
from cleartogo.engine.tankering import (ModelForecast, assess_tankering, interpolate, taf_temperatures,
                                        visible_moisture)
from cleartogo.online import temp_fetch
from cleartogo.rules.rule import RuleSet
from test_oma_rules import rules_for_tests

_fetch = temp_fetch.fetch_temperature  # the real one (the autouse fixture replaces it during each test)

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
LAND = datetime(2026, 12, 20, 15, 30, tzinfo=UTC)
WIN = (LAND - timedelta(hours=1), LAND + timedelta(hours=1))
TAF_WARM = "TAF XAAA 201100Z 2012/2118 24010KT 9999 FEW030 TX18/2014Z TN12/2105Z="
TAF_COLD = "TAF XAAA 201100Z 2012/2118 24010KT 9999 FEW030 TX03/2014Z TNM02/2105Z="
TAF_MID = "TAF XAAA 201100Z 2012/2118 24010KT 9999 FEW030 TX14/2014Z TN02/2105Z="
TAF_RAIN = ("TAF XAAA 201100Z 2012/2118 24010KT 9999 FEW030 TX18/2014Z TN12/2105Z "
            "TEMPO 2015/2017 4000 -RA BKN012=")


def _series(t_at_15, t_at_16):
    return ModelForecast([(T0, 20.0), (LAND - timedelta(minutes=30), t_at_15), (LAND + timedelta(minutes=30), t_at_16)],
                         source="MET Norway")


def _assess(taf="", metar="", forecast=None, manual=None, rules=None, landing=LAND):
    return assess_tankering(rules or rules_for_tests(), "A320", landing, WIN, taf, metar, forecast, manual)


def test_taf_tx_tn_groups_are_dated():
    pts = taf_temperatures(TAF_COLD)
    assert [(p.source, p.temp_c, p.time) for p in pts] == [
        ("TAF max", 3.0, datetime(2026, 12, 20, 14, tzinfo=UTC)),
        ("TAF min", -2.0, datetime(2026, 12, 21, 5, tzinfo=UTC))]


def test_interpolation_between_hours_never_outside():
    s = [(T0, 10.0), (T0 + timedelta(hours=1), 6.0)]
    assert interpolate(s, T0 + timedelta(minutes=30)) == 8.0
    assert interpolate(s, T0 + timedelta(hours=2)) is None
    assert interpolate(s, T0 - timedelta(minutes=1)) is None


def test_model_forecast_classification():
    # 15:00 -> 12, 16:00 -> 10: 15:30 = 11.0 > 10 -> may be considered
    r = _assess(forecast=_series(12.0, 10.0))
    assert r.status is Status.VALID and r.oat_c == 11.0 and "may be considered" in r.verdict
    assert any("weather-model forecast" in x for x in r.reasons)
    # 15:30 = 10.0 exactly -> not recommended (OM-A: 'higher than 10')
    r = _assess(forecast=_series(11.0, 9.0))
    assert r.status is Status.CONDITIONAL and r.oat_c == 10.0 and "NOT RECOMMENDED" in r.verdict
    # 15:30 = 5.0 -> still not recommended (not below 5)
    r = _assess(forecast=_series(6.0, 4.0))
    assert r.status is Status.CONDITIONAL and r.oat_c == 5.0
    # 15:30 = 4.5 -> not permitted, with the A320 refuel exception
    r = _assess(forecast=_series(5.0, 4.0))
    assert r.status is Status.INVALID and r.oat_c == 4.5
    assert "NOT PERMITTED" in r.verdict and "5 t" in r.verdict


def test_manual_value_wins_over_the_model():
    r = _assess(forecast=_series(20.0, 20.0), manual=3)
    assert r.status is Status.INVALID and r.oat_c == 3 and r.oat_source == "entered by the dispatcher"


def test_no_data_is_unknown_never_allowed():
    r = _assess()
    assert r.status is Status.UNKNOWN and r.oat_c is None
    r = _assess(forecast=ModelForecast([(T0, 20.0), (T0 + timedelta(hours=1), 20.0)]))  # ends before landing
    assert r.status is Status.UNKNOWN
    assert any("does not cover the landing time" in x for x in r.reasons)
    assert _assess(manual=20, landing=None).status is Status.UNKNOWN


def test_taf_decides_when_it_covers_landing():
    r = _assess(taf=TAF_WARM)
    assert r.status is Status.VALID and "TAF minimum temperature 12" in r.verdict
    r = _assess(taf=TAF_COLD)
    assert r.status is Status.INVALID and "TAF maximum temperature 3" in r.verdict
    # TAF range spans the limits -> it does not decide; no other data -> UNKNOWN
    assert _assess(taf=TAF_MID).status is Status.UNKNOWN
    assert _assess(taf=TAF_MID, manual=7).status is Status.CONDITIONAL


def test_oat_outside_taf_range_is_flagged():
    r = _assess(taf=TAF_MID, manual=25)
    assert any("outside the TAF range" in x for x in r.reasons)


def test_visible_moisture_warns_and_downgrades():
    r = _assess(taf=TAF_RAIN)
    assert r.status is Status.CONDITIONAL and "visible moisture" in r.verdict
    assert any("-RA" in m for m in r.moisture)
    r = _assess(taf=TAF_WARM, metar="METAR XAAA 201450Z 24010KT 3000 BR SCT010 14/12 Q1012=")
    assert any("METAR" in m and "BR" in m for m in r.moisture)
    assert r.status is Status.CONDITIONAL


def test_moisture_outside_the_window_is_not_warned():
    taf = TAF_WARM.replace("=", " TEMPO 2106/2109 SN=")
    assert visible_moisture(taf, "", WIN[0], WIN[1], ["SN"]) == []


def test_limits_missing_from_the_rule_is_unknown():
    out = []
    for r in rules_for_tests().all():
        if r.rule_id == "OMA-10.1.8.2-02":
            r = copy.copy(r)
            r.parameters = {**r.parameters, "oat_not_permitted_c": None}
        out.append(r)
    res = _assess(manual=20, rules=RuleSet(out))
    assert res.status is Status.UNKNOWN and "not in the OM-A tankering rule" in res.verdict


def test_airline_values_are_used():
    out = []
    for r in rules_for_tests().all():
        if r.rule_id == "OMA-10.1.8.2-02":
            r = copy.copy(r)
            r.parameters = {**r.parameters, "oat_not_recommended_c": 15, "oat_not_permitted_c": 8}
        out.append(r)
    res = _assess(manual=12, rules=RuleSet(out))
    assert res.status is Status.CONDITIONAL and "15 °C or below" in res.verdict


# ---- download (fake answers; the real network is never used in tests) ----

class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _answer():
    return {"properties": {"meta": {"updated_at": "2026-12-20T10:12:00Z"}, "timeseries": [
        {"time": "2026-12-20T15:00:00Z", "data": {"instant": {"details": {"air_temperature": 7.3}}}},
        {"time": "2026-12-20T14:00:00Z", "data": {"instant": {"details": {"air_temperature": 8.1}}}},
        {"time": "2026-12-20T16:00:00Z", "data": {"instant": {"details": {}}}}]}}


def test_fetch_parses_and_sends_only_the_position():
    seen = {}

    def opener(req, timeout):
        seen["url"], seen["ua"] = req.full_url, req.get_header("User-agent")
        return _Resp(json.dumps(_answer()).encode())
    f = _fetch(32.0114567, 34.88671, opener=opener)
    assert not f.errors
    assert f.series == [(datetime(2026, 12, 20, 14, tzinfo=UTC), 8.1), (datetime(2026, 12, 20, 15, tzinfo=UTC), 7.3)]
    assert f.updated_at == datetime(2026, 12, 20, 10, 12, tzinfo=UTC)
    assert seen["url"].endswith("?lat=32.0115&lon=34.8867")
    assert seen["ua"].startswith("ClearToGo/") and "@" not in seen["ua"]


def test_fetch_never_raises():
    def broken(req, timeout):
        raise OSError("down")
    assert _fetch(1, 2, opener=broken).errors
    assert _fetch(None, 2).errors
    assert _fetch(1, 2, opener=lambda r, t: _Resp(b"[1,2]")).errors
    assert _fetch(1, 2, opener=lambda r, t: _Resp(b"x" * (temp_fetch.MAX_BYTES + 2))).errors


# ---- Dispatch Flow 'Temperature' tab (headless) ----

def test_temperature_tab_in_dispatch_flow(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate, QDateTime, QTime
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services

    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(df.QMessageBox, "information", lambda *a, **k: None)
    calls = []
    real_dl = df.DispatchFlowPage.download_temperature

    def counting(self, quiet=True, fetcher=None):
        calls.append(quiet)
        return real_dl(self, quiet, fetcher)
    monkeypatch.setattr(df.DispatchFlowPage, "download_temperature", counting)
    win = MainWindow(Services(tmp_path / "t.db"))
    p = win.page("Dispatch Flow")
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=6)
    p.dep.setText("LLBG")
    p.dest.setText("LCLK")
    if not p.captain.currentData():
        p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    if not p.dispatcher.text().strip():
        p.dispatcher.setText("Test")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, std.minute)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, sta.minute)))
    p.run()
    assert calls == [True]  # downloaded once by itself after Calculate (offline here -> nothing)
    assert "unknown" in p.temp_verdict.text().lower()
    assert "network disabled" in p.temp_view.toPlainText()
    land = p.last.flight.eta

    def fake(lat, lon, url, timeout_s):
        assert url.startswith("https://api.met.no/")
        return temp_fetch.TempFetch(series=[(land - timedelta(hours=1), 8.0), (land + timedelta(hours=1), 4.0)],
                                    updated_at=now, source=url)
    p.download_temperature(quiet=False, fetcher=fake)
    assert "NOT RECOMMENDED" in p.temp_verdict.text() and "6 °C" in p.temp_verdict.text()
    assert "MET Norway" in p.temp_view.toPlainText()
    assert p.temp_chart.result.oat_c == 6.0
    # header design B (operator 2026-12-26): a tankering card - result word, temperature at landing
    assert not p.tank_card.isHidden() and p.tank_card.value.text() == "Not recommended"
    assert p.tank_card.sub.text().startswith("6 °C at ")
    dest_card = next(c for c in p.cards if c.row.role == "DEST")
    assert not dest_card.note.isHidden() and "NOT RECOMMENDED" in dest_card.note.text()
    p.tank_card.clicked.emit()
    assert p.info_tabs.currentIndex() == p._temp_tab_index
    p.temp_chart.grab()  # paints without error
    p.temp_oat.setText("2")
    p._temp_oat_changed()
    assert "NOT PERMITTED" in p.temp_verdict.text()
    p.run()  # recalculating keeps the forecast and the entered OAT, no new download
    assert calls == [True, False] and "NOT PERMITTED" in p.temp_verdict.text()
    p.new_flight(confirm=False, open_drawer=False)
    assert p._temp_manual is None and p._temp_fc == {} and p.temp_oat.text() == ""
    assert p.tank_card.isHidden() and p.route_strip.isHidden()
    win.close()


def test_report_has_a_short_tankering_section():
    from cleartogo.reports.html_report import tankering_section
    res = _assess(taf=TAF_RAIN, forecast=_series(12.0, 10.0))
    html = tankering_section(res)
    assert "Fuel tankering (destination)" in html and "11 &deg;C" in html
    assert "visible moisture" in html and "MET Norway" in html and "Advice only" in html
    html = tankering_section(_assess())
    assert "unknown" in html.lower()


def test_flight_assessment_report_includes_tankering(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from cleartogo.engine.tankering import assess_for_flight
    from cleartogo.reports.html_report import render_html
    from test_oma_rules import base, NOW  # noqa: F401
    from cleartogo.engine import assess_flight
    from test_field_values import _run
    airports, data = base()
    fa = _run(airports, data, rules_for_tests())
    res = assess_for_flight(fa, rules_for_tests(), "A320", manual_oat=12)
    assert res is not None and res.status is Status.VALID
    assert "Fuel tankering (destination)" in render_html(fa, res)
    assert "Fuel tankering" not in render_html(fa)
