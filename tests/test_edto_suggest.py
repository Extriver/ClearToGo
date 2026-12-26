"""EDTO airport suggestions (operator 2026-11-29): authorised airports along the route, assessed by the same engine,
with online TAFs (rule OPR-WXN-001). Fictional airports and a fake TAF service - no network in tests."""

import io
import json
from datetime import timedelta

from cleartogo.core.enums import Status
from cleartogo.core.models import AirportDataInput, AircraftType, Flight
from cleartogo.engine.edto_suggest import evaluate, find_candidates, route_samples
from cleartogo.online.taf_fetch import USER_AGENT, fetch_tafs

from test_oma_rules import AC, ETA, ETD, GOOD, NOW, ap, rules_for_tests, taf

ROUTE = [(32.0, 34.9), (40.0, 20.0)]  # fictional route, about 870 NM


def _ac():
    a = AC["A330"]
    return AircraftType(**{**a.__dict__, "max_tailwind_kt": 10})


def test_route_samples_and_candidates_within_distance():
    s = route_samples(ROUTE)
    assert s[0][2] == 0 and 850 < s[-1][2] < 900
    airports = [("XNEA", "near", 33.0, 33.0), ("XFAR", "far", 10.0, 60.0), ("XMID", "mid", 36.0, 28.0)]
    c = find_candidates(airports, ROUTE, 400, exclude=("XMID",))
    assert [x.icao for x in c] == ["XNEA"]
    assert c[0].dist_nm < 100 and c[0].cover_from_nm == 0 and c[0].cover_to_nm > 300
    assert find_candidates(airports, ROUTE, 0) == [] and find_candidates(airports, [], 400) == []


def test_fetch_tafs_parses_answer_and_never_raises():
    seen = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["url"], seen["ua"] = req.full_url, req.get_header("User-agent")
        return Resp(json.dumps([{"icaoId": "XNEA", "rawTAF": "TAF XNEA 290758Z 2909/3009 18014KT 9999 SCT012",
                                 "mostRecent": "1"}, {"icaoId": "ZZZZ", "rawTAF": "TAF ZZZZ ..."}]).encode())
    r = fetch_tafs(["xnea", "XMID", "bad"], opener=opener)
    assert r.tafs == {"XNEA": "TAF XNEA 290758Z 2909/3009 18014KT 9999 SCT012="}
    assert r.missing == ["XMID"] and not r.errors and "ids=XNEA%2CXMID" in seen["url"] and seen["ua"] == USER_AGENT

    def broken(req, timeout):
        raise OSError("no network")
    r = fetch_tafs(["XNEA"], opener=broken)
    assert r.tafs == {} and r.missing == ["XNEA"] and "no network" in r.errors[0]


def _flight(edto=("XBAD",)):
    return Flight("T1", ETD.date(), "DEPA", "DEST", ["ALT1"], registration="4X-ABI", aircraft_type="A330",
                  etd=ETD, eta=ETA, std=ETD, sta=ETA, alternate_times_min={"ALT1": 30}, commander_category="EXPERIENCED",
                  edto=True, edto_alternates=list(edto), edto_alternate_windows={e: [60, 120] for e in edto},
                  forecast_only=True)


def test_suggestions_assessed_by_engine_and_capped_without_notams():
    airports = {k: ap(k) for k in ("DEPA", "DEST", "ALT1", "XBAD", "XGOO", "XLOW", "XNOT")}
    lookup = airports.get
    inputs = {k: AirportDataInput(k, taf_raw=taf(k, GOOD), notam_raw="NIL", entered_at=NOW)
              for k in ("DEPA", "DEST", "ALT1")}
    inputs["XBAD"] = AirportDataInput("XBAD", taf_raw=taf("XBAD", "27008KT 0300 FG VV001"), notam_raw="NIL",
                                      entered_at=NOW)
    inputs["XNOT"] = AirportDataInput("XNOT", notam_raw="NIL", entered_at=NOW)  # NOTAMs pasted, TAF fetched
    cands = find_candidates([(k, k, 33.0, 33.0) for k in ("XGOO", "XLOW", "XNOT", "XMIS")], ROUTE, 400)
    tafs = {"XGOO": taf("XGOO", GOOD), "XLOW": taf("XLOW", "27008KT 0300 FG VV001"), "XNOT": taf("XNOT", GOOD)}
    out = evaluate(_flight(), cands, lookup, _ac(), inputs, rules_for_tests(), tafs, "aviationweather.gov",
                   fetched_at=NOW, now=NOW)
    by = {s.candidate.icao: s for s in out}
    # good weather, NOTAMs pasted -> the engine's own result
    assert by["XNOT"].engine_status == Status.VALID and by["XNOT"].status == Status.VALID and by["XNOT"].notams_checked
    # good weather, no NOTAMs -> never better than CONDITIONAL
    assert by["XGOO"].engine_status != Status.INVALID and by["XGOO"].status == Status.CONDITIONAL
    assert any("NOTAMs not checked" in w for w in by["XGOO"].why)
    assert any("whole flight" in w for w in by["XGOO"].why) and by["XGOO"].taf_source.startswith("online")
    # fog below minima -> INVALID; no TAF at all -> UNKNOWN (SYS-001), never VALID
    assert by["XLOW"].status == Status.INVALID
    assert by["XMIS"].status == Status.UNKNOWN and by["XMIS"].taf == ""
    # best first
    assert [s.candidate.icao for s in out][-1] == "XLOW"
    assert out[0].candidate.icao in ("XNOT", "XGOO")


def test_pasted_taf_wins_over_online():
    airports = {k: ap(k) for k in ("DEPA", "DEST", "ALT1", "XGOO")}
    inputs = {k: AirportDataInput(k, taf_raw=taf(k, GOOD), notam_raw="NIL", entered_at=NOW)
              for k in ("DEPA", "DEST", "ALT1", "XGOO")}
    cands = find_candidates([("XGOO", "g", 33.0, 33.0)], ROUTE, 400)
    out = evaluate(_flight(()), cands, airports.get, _ac(), inputs, rules_for_tests(),
                   {"XGOO": taf("XGOO", "27008KT 0300 FG VV001")}, "x", fetched_at=NOW, now=NOW)
    assert out[0].taf_source == "pasted" and out[0].status == Status.VALID


def test_suggest_window_lists_downloads_and_adds(tmp_path):
    """Step 3 'Suggest EDTO airports...': authorised airports near the route, TAFs from a fake download, the chosen
    one added to step 3 (empty WX window) and its TAF put in the TAF box marked as downloaded."""
    from datetime import UTC, datetime
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.data.approval_list import ApprovalEntry, validate
    from cleartogo.online.taf_fetch import TafFetch
    from cleartogo.ui.edto_suggest_dialog import DOWNLOAD_MARK, EdtoSuggestDialog
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    s = Services(tmp_path / "s.db")
    s.repo.store_approval_list("A330", validate([ApprovalEntry(1, "LGAV", "ATH"), ApprovalEntry(2, "LCLK", "LCA"),
                                                 ApprovalEntry(3, "KJFK", "JFK")]), "T", "x", "0")
    win = MainWindow(s)
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG")
    p.dest.setText("LIRF")
    p.aircraft.setCurrentIndex(max(p.aircraft.findData("A330"), 0))
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    now = datetime.now(UTC)
    asked = {}

    def fake(codes, url, timeout):
        asked["codes"], asked["url"] = list(codes), url
        return TafFetch({"LGAV": f"TAF LGAV {now:%d%H}00Z {now:%d%H}/{now:%d}23 27008KT 9999 SCT040="}, now, url, [],
                        [c for c in codes if c != "LGAV"])
    dlg = EdtoSuggestDialog(p)
    dlg.compute(fetcher=fake)
    # shown by default: LGAV (TAF downloaded, only its approach missing); LCLK (no TAF) is hidden
    assert [x.candidate.icao for x in dlg.suggestions] == ["LGAV"]
    assert "approach not entered" in dlg.suggestions[0].replaces
    dlg.show_all.setChecked(True)
    out = dlg.suggestions
    codes = [x.candidate.icao for x in out]
    assert "LGAV" in codes and "LCLK" in codes and "KJFK" not in codes  # JFK is far from LLBG-LIRF
    assert set(asked["codes"]) == set(codes) and "aviationweather.gov" in asked["url"]
    lclk = next(x for x in out if x.candidate.icao == "LCLK")
    assert lclk.status != Status.VALID  # no TAF downloaded -> never VALID
    assert "No TAF online for" in dlg.info.text()
    r = codes.index("LGAV")
    dlg.table.selectRow(r)
    assert dlg.add_selected() == ["LGAV"]
    assert [x[0] for x in p._edto_rows()] == ["LGAV"] and p._edto_rows()[0][2:] == ("", "")
    wx = p.wx.toPlainText()
    assert "downloaded online (aviationweather.gov)" in wx and "TAF LGAV" in wx
    assert DOWNLOAD_MARK.split("{")[0] in wx
    win.close()


def test_calculate_opens_suggestions_when_edto_airport_fails(tmp_path, monkeypatch):
    """Operator 2026-11-29: an EDTO airport whose weather does not meet the conditions after 'Calculate' opens the
    suggestions by itself - once per set of failed airports (recalculating does not reopen it)."""
    from datetime import datetime, timedelta, timezone
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.models import AirportInfo, ApproachChart, ChartMinima
    from cleartogo.data.approval_list import ApprovalEntry, validate
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    s = Services(tmp_path / "f.db")
    s.repo.save_airport_header(AirportInfo("BIKF", "BIKF"))
    s.repo.save_chart(ApproachChart("BIKF", "01", "ILS", "CAT I", approach_lighting="FULL", chart_ref="TEST",
                                    minima=[ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")]))
    s.repo.store_approval_list("A330", validate([ApprovalEntry(1, "BIKF", "KEF"), ApprovalEntry(2, "BIRK", "RKV"),
                                                 ApprovalEntry(3, "CYYR", "YYR")]), "T", "x", "0")
    win = MainWindow(s)
    p = win.page("Dispatch Flow")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std, sta = now + timedelta(hours=2), now + timedelta(hours=13)
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.edto_kind.setCurrentIndex(0)
    e = std + timedelta(hours=5)
    p.edto_in.setText("BIKF"); p.edto_from.setText(f"{e:%H%M}"); p.edto_to.setText(f"{e + timedelta(hours=2):%H%M}")
    p._add_edto()
    p._refresh_airports()
    r = next(i for i in range(p.ap_table.rowCount()) if p.ap_table.item(i, 0).text() == "BIKF")
    p.ap_table.cellWidget(r, 2).setCurrentIndex(1)
    vt = f"{now - timedelta(hours=1):%d%H}/{now + timedelta(hours=27):%d%H}"
    p.wx.setPlainText(f"TAF BIKF {now - timedelta(hours=1):%d%H%M}Z {vt} 09018KT 0200 FG VV001=")
    p.run()
    bikf = next(x for x in p.rows if x.icao == "BIKF")
    assert bikf.status == Status.INVALID
    dlg = p._suggest_dlg
    assert dlg.isVisible() and not dlg.isModal()
    assert "After Calculate" in dlg.info.text() and "BIKF EDTO" in dlg.info.text() and dlg.roles == ("EDTO",)
    codes = [x.candidate.icao for x in dlg.checked]
    assert "BIRK" in codes and "BIKF" not in codes  # the failed one is not suggested again
    assert all(x.status != Status.VALID for x in dlg.checked)  # no TAF downloaded in tests -> never VALID
    assert dlg.replace == ("BIKF",) and dlg.relevant == [] and "None of the" in dlg.info.text()
    # the replacement for BIKF is checked in BIKF's own WX window, not the whole flight
    birk = next(x for x in dlg.checked if x.candidate.icao == "BIRK")
    assert any("BIKF's WX window" in w for w in birk.why) and dlg.gaps.get("BIKF")
    p.run()
    assert p._suggest_dlg is dlg  # same failure -> not reopened
    # result panel: 'Find a new EDTO airport...' under the selected EDTO airport (operator 2026-11-30)
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.icao == "BIKF"))
    assert p.d_find.isVisibleTo(p) and p.d_find.text() == "Find a new EDTO airport..."
    p.d_find.click()
    assert p._suggest_dlg is not dlg and p._suggest_dlg.replace == ("BIKF",) and p._suggest_dlg.roles == ("EDTO",)
    assert "Replace EDTO airport BIKF" in p._suggest_dlg.info.text()
    # choose BIRK (from 'Show all'): it replaces BIKF in step 3 with BIKF's window and the board is recalculated
    win_before = next(r for r in p._edto_rows() if r[0] == "BIKF")[2:]
    d2 = p._suggest_dlg
    d2.show_all.setChecked(True)
    d2.table.selectRow([x.candidate.icao for x in d2.suggestions].index("BIRK"))
    assert d2.add_selected() == ["BIRK (replaces BIKF, its WX window kept)"]
    assert [r[0] for r in p._edto_rows()] == ["BIRK"] and p._edto_rows()[0][2:] == win_before
    assert any(r.icao == "BIRK" for r in p.rows) and not any(r.icao == "BIKF" for r in p.rows)
    p.select_airport(next(i for i, r in enumerate(p.rows) if r.role == "DEST"))
    assert not p.d_find.isVisibleTo(p)  # not for the destination
    win.close()


def test_find_near_destination():
    from cleartogo.engine.edto_suggest import find_near
    airports = [("XNEA", "near", 41.9, 12.6), ("XMID", "mid", 43.7, 10.4), ("XFAR", "far", 52.0, 0.0)]
    c = find_near(airports, 41.8, 12.25, 400, exclude=("XNEA",))
    assert [x.icao for x in c] == ["XMID"] and c[0].role == "ALTN" and 100 < c[0].dist_nm < 200
    assert find_near(airports, 41.8, 12.25, 0) == []


def test_calculate_suggests_destination_alternates_when_alternate_fails(tmp_path, monkeypatch):
    """Operator 2026-11-29: a destination alternate below minima after 'Calculate' opens alternate suggestions
    (authorised airports near the destination); the chosen one goes to step 2 with its downloaded TAF."""
    from datetime import datetime, timedelta, timezone
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.data.approval_list import ApprovalEntry, validate
    from cleartogo.online import taf_fetch
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    vt = f"{now - timedelta(hours=1):%d%H}/{now + timedelta(hours=27):%d%H}"
    good = f"TAF BIAR {now - timedelta(hours=1):%d%H%M}Z {vt} 27008KT 9999 SCT040="
    monkeypatch.setattr(taf_fetch, "fetch_tafs", lambda codes, url="", timeout_s=15, **k: taf_fetch.TafFetch(
        {"BIAR": good} if "BIAR" in codes else {}, now, url, [], [c for c in codes if c != "BIAR"]))
    from cleartogo.core.models import AirportInfo, ApproachChart, ChartMinima
    s = Services(tmp_path / "a.db")
    s.repo.save_airport_header(AirportInfo("BIKF", "BIKF"))
    s.repo.save_chart(ApproachChart("BIKF", "01", "ILS", "CAT I", approach_lighting="FULL", chart_ref="TEST",
                                    minima=[ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")]))
    s.repo.save_chart(ApproachChart("BIKF", "19", "RNP", "NPA", approach_lighting="FULL", chart_ref="TEST",
                                    minima=[ChartMinima("C", mdh_ft=400, vis_value="1500", vis_unit="M")]))
    s.repo.store_approval_list("A330", validate([ApprovalEntry(i, c, "") for i, c in
                                                 enumerate(["BIRK", "BIKF", "BIAR", "KJFK"], 1)]), "T", "x", "0")
    win = MainWindow(s)
    p = win.page("Dispatch Flow")
    std, sta = now + timedelta(hours=1), now + timedelta(hours=4)
    p.dep.setText("LLBG")
    p.dest.setText("BIRK")
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, 0)))
    p.reg.setText("4X-BAK"); p._reg_entered()
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.alt_in.setText("BIKF"); p._add_alt()
    p.wx.setPlainText("BIKF -KEF - KEFLAVIK\n01/19  10020 10/28  10056\n"
                      f"FT {now - timedelta(hours=1):%d%H%M}Z  {vt} 09005KT 0100 FG VV001=")
    p.run()
    lirn = next(x for x in p.rows if x.icao == "BIKF")
    assert lirn.status == Status.INVALID, (lirn.result, lirn.why)
    dlg = p._suggest_dlg
    assert dlg.isVisible() and dlg.roles == ("ALTN",) and "BIKF alternate" in dlg.info.text()
    dlg.show_all.setChecked(True)
    codes = [x.candidate.icao for x in dlg.suggestions]
    assert "BIAR" in codes and "KJFK" not in codes and "BIRK" not in codes and "BIKF" not in codes
    assert all(x.candidate.role == "ALTN" for x in dlg.suggestions)
    dlg.table.selectRow(codes.index("BIAR"))
    assert dlg.add_selected() == ["BIAR (replaces BIKF)"]  # the failed alternate is replaced (operator 2026-11-29)
    assert p._alternates() == ["BIAR"] and not p._edto_rows()
    assert "TAF BIAR" in p.wx.toPlainText() and "downloaded online" in p.wx.toPlainText()
    win.close()


def test_only_relevant_airports_are_shown():
    """Operator 2026-11-29: 'an airport that replaces the one under the minima and covers the EDTO circle' - only
    airports whose 120 min circle covers the gap the failed airport leaves (after what the other EDTO airports cover);
    the whole gap first; usable first, then airports whose approach is simply not entered; a few per role."""
    from cleartogo.engine.edto_suggest import (Candidate, Suggestion, gap_cover, gaps_left, pick_relevant,
                                                        subtract)
    assert subtract((1000, 2000), [(0, 1200), (1800, 2500)]) == [(1200, 1800)]
    assert subtract((1000, 2000), [(0, 3000)]) == []
    gaps = gaps_left({"XFAIL": (1000, 2000)}, [(0, 1200)])  # another EDTO airport covers up to 1200
    assert gaps == {"XFAIL": [(1200, 2000)]}
    assert gaps_left({"XFAIL": (1000, 2000)}, [(0, 3000)]) == {"XFAIL": [(1000, 2000)]}

    def sug(icao, st, frm=0, to=0, role="EDTO", dist=50, why=(), taf="TAF"):
        return Suggestion(Candidate(icao, icao, 0, 0, dist, frm, to, role), st, st, "", list(why), taf)
    noap = ("No approach entered for this airport.",)
    s = [sug("XPART", Status.VALID, 1500, 2500, dist=5),  # half the gap, usable
         sug("XFULL", Status.CONDITIONAL, 1100, 2100),  # the whole gap, usable
         sug("XNOAP", Status.UNKNOWN, 1150, 2050, why=noap),  # the whole gap, approach not entered
         sug("XNOTAF", Status.UNKNOWN, 1150, 2050, why=noap, taf=""),  # no TAF -> not shown
         sug("XOFF", Status.VALID, 0, 1100),  # covers only what the other airport covers
         sug("XBAD", Status.INVALID, 1100, 2100), sug("XUNK", Status.UNKNOWN, 1100, 2100, why=("TAF too old",)),
         sug("XAL1", Status.CONDITIONAL, role="ALTN", dist=80), sug("XAL2", Status.VALID, role="ALTN", dist=120),
         sug("XAL3", Status.UNKNOWN, role="ALTN", dist=20, why=noap)]
    assert round(gap_cover(s[0].candidate, gaps)[0], 2) == 0.62
    out = pick_relevant(s, gaps, limit=5)
    assert [x.candidate.icao for x in out] == ["XAL2", "XAL1", "XAL3", "XFULL", "XNOAP", "XPART"]
    assert len(pick_relevant(s, gaps, limit=1)) == 1 + 3  # EDTO replacements are not limited
    assert out[3].replaces == "covers 100% of the gap left by XFAIL"
    assert "approach not entered" in out[4].replaces
    # nothing being replaced (opened by hand): usable first, then 'approach not entered'
    assert [x.candidate.icao for x in pick_relevant(s, None, limit=2)][-2:] == ["XPART", "XOFF"]


def test_edto_area_excludes_route_near_land_airports():
    """Operator 2026-11-29: 'why airports inside America? not relevant' - the gap to fill is only the EDTO part of the
    route (beyond 60 min of every authorised airport); over land the route is within 60 min of airports."""
    from cleartogo.engine.edto_suggest import edto_area, gaps_left
    route = [(50.0, -10.0), (50.0, -60.0)]  # fictional, about 1930 NM along 50N
    adequate = [(50.0, -10.0), (50.0, -60.0), (50.0, -55.0)]  # airports at both ends and one 'over land' near the end
    area = edto_area(route, adequate, 420)
    assert len(area) == 1 and 400 < area[0][0] < 440 and 1250 < area[0][1] < 1350  # 55W is ~1700 NM along, minus 420
    # a failed airport covering 1000-1900: its gap stops where the EDTO area stops (land near the end)
    g = gaps_left({"XFAIL": (1000, 1900)}, [(0, 1100)], area)
    assert len(g["XFAIL"]) == 1 and g["XFAIL"][0][0] == 1100 and g["XFAIL"][0][1] < 1350
    # a failed airport whose section is not in the EDTO area at all -> nothing to replace
    assert gaps_left({"XLAND": (1400, 1900)}, [], area) == {"XLAND": []}


def test_lpv_is_cat_i():
    """Operator 2026-12-04 (Q20): LPV and LNAV/VNAV use the OM-A NPA row (replaces 2026-11-29 'LPV = CAT I')."""
    from cleartogo.ui.pages.approach_db import default_oma_category
    assert default_oma_category("LPV") == "NPA" and default_oma_category("RNAV") == "NPA"
    assert default_oma_category("LNAV/VNAV") == "NPA" and default_oma_category("ILS") == "CAT I"


def test_chosen_edto_airport_replaces_the_failed_one(tmp_path):
    """Operator 2026-11-29: 'when I select the EDTO airport you need to replace the existing one' - it takes over the
    failed airport's step 3 row with its WX window; a choice that replaces nothing is added as a new row."""
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.engine.edto_suggest import Candidate, Suggestion
    from cleartogo.ui.edto_suggest_dialog import add_to_flow
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "r.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("KJFK")
    for c, f, t in (("BIKF", "0429", "1010"), ("CYYR", "0738", "1130")):
        p.edto_in.setText(c); p.edto_from.setText(f); p.edto_to.setText(t); p._add_edto()
    cyqx = Suggestion(Candidate("CYQX", "Gander", 48.9, -54.6, 10, 3403, 4925), Status.CONDITIONAL,
                      Status.CONDITIONAL, "", replaces_icao="CYYR")
    bgsf = Suggestion(Candidate("BGSF", "Kangerlussuaq", 67.0, -50.7, 300, 2808, 4035), Status.UNKNOWN,
                      Status.UNKNOWN, "", replaces_icao="CYYR")  # CYYR already replaced -> new row
    assert add_to_flow(p, [cyqx, bgsf], None) == ["CYQX (replaces CYYR, its WX window kept)", "BGSF"]
    assert p._edto_rows() == [("BIKF", "EDTO", "0429", "1010"), ("CYQX", "EDTO", "0738", "1130"),
                              ("BGSF", "EDTO", "", "")]
    codes = [p.ap_table.item(r, 0).text() for r in range(p.ap_table.rowCount())]
    assert "CYQX" in codes and "CYYR" not in codes  # step 5 follows
    win.close()


def test_generate_tafs_loads_latest_for_flight_airports(tmp_path, monkeypatch):
    """Operator 2026-11-30: 'Generate TAFs' downloads the most recent TAF of every flight airport into the TAF box
    (under a source line); the newest TAF of an airport is the one used; missing ones are reported."""
    from datetime import datetime, timedelta, timezone
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.online.taf_fetch import TafFetch
    from cleartogo.parsers.briefing import split_briefing
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    warned = []
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: warned.append(a[-1]))
    win = MainWindow(Services(tmp_path / "g.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("KJFK")
    p.alt_in.setText("KBOS"); p._add_alt()
    p.edto_in.setText("BIKF"); p.edto_from.setText("0400"); p.edto_to.setText("0600"); p._add_edto()
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    old, new = now - timedelta(hours=6), now - timedelta(hours=1)
    p.wx.setPlainText(f"TAF KJFK {old:%d%H%M}Z {old:%d%H}/{old + timedelta(hours=24):%d%H} 04010KT P6SM BKN008=")
    asked = {}

    def fake(codes, url, timeout):
        asked["codes"] = list(codes)
        t = {c: f"TAF {c} {new:%d%H%M}Z {new:%d%H}/{new + timedelta(hours=24):%d%H} 27010KT P6SM SCT040="
             for c in ("LLBG", "KJFK", "BIKF")}
        return TafFetch(t, now, url, [], ["KBOS"])
    loaded, missing = p.generate_tafs(fetcher=fake)
    assert asked["codes"] == ["LLBG", "KJFK", "KBOS", "BIKF"]
    assert loaded == ["LLBG", "KJFK", "BIKF"] and missing == ["KBOS"] and not warned
    text = p.wx.toPlainText()
    assert text.startswith("TAF KJFK") and "-- TAF downloaded online (aviationweather.gov)" in text
    assert "SCT040" in split_briefing(text, ["KJFK"], now).per_airport["KJFK"]["taf"]  # the newest one is used
    win.close()


def test_calculate_downloads_the_latest_tafs_first(tmp_path, monkeypatch):
    """Operator 2026-12-20: pressing Calculate brings the TAFs up to date (newest TAF of every flight airport), then
    calculates. A TAF already in the box is not added again; a failed download leaves the box as it is and says so;
    reopening a saved flight does not download."""
    from datetime import datetime, timedelta, timezone
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.online.taf_fetch import TafFetch
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    warned = []
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: warned.append(a[-1]))
    win = MainWindow(Services(tmp_path / "c.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("LCLK")
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED")); p.dispatcher.setText("Test")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    std = now + timedelta(hours=2)
    from PySide6.QtCore import QDate, QDateTime, QTime
    p.std.setDateTime(QDateTime(QDate(std.year, std.month, std.day), QTime(std.hour, std.minute)))
    sta = std + timedelta(hours=1)
    p.sta.setDateTime(QDateTime(QDate(sta.year, sta.month, sta.day), QTime(sta.hour, sta.minute)))
    old, new = now - timedelta(hours=6), now - timedelta(hours=1)
    p.wx.setPlainText(f"TAF LCLK {old:%d%H%M}Z {old:%d%H}/{old + timedelta(hours=24):%d%H} 04010KT 9999 BKN008=")
    calls = []

    def fake(codes, url, timeout):
        calls.append(list(codes))
        t = {c: f"TAF {c} {new:%d%H%M}Z {new:%d%H}/{new + timedelta(hours=24):%d%H} 27010KT 9999 SCT040="
             for c in codes}
        return TafFetch(t, now, url, [], [])
    p.calculate_latest(fetcher=fake)
    assert calls == [["LLBG", "LCLK"]] and not warned
    dest = next(r for r in p.rows if r.role == "DEST")
    assert "SCT040" in dest.assessment.taf_raw  # the calculation used the downloaded (newest) TAF
    # the download result is shown under the verdict and on the TAF tab (operator 2026-12-26)
    note = p.taf_note.text()
    assert p.taf_note.isVisibleTo(p) and f"TAFs updated {now:%d %H%M}Z" in note and "2 new (LLBG, LCLK)" in note
    assert "TAFs updated" in p.taf_view.toPlainText()
    box = p.wx.toPlainText()
    p.calculate_latest(fetcher=fake)  # same TAFs online -> nothing added
    assert p.wx.toPlainText() == box and len(calls) == 2
    assert "0 new" in p.taf_note.text() and "2 already the latest" in p.taf_note.text()

    def down(codes, url, timeout):
        return TafFetch({}, now, url, ["no connection"], list(codes))
    p.calculate_latest(fetcher=down)
    assert p.wx.toPlainText() == box and not warned and p.rows  # still calculated, no popup
    assert "TAFs NOT updated" in win.statusBar().currentMessage()
    assert "TAFs NOT updated" in p.taf_note.text() and "no connection" in p.taf_note.text()
    assert "TAFs NOT updated" in p.taf_view.toPlainText()
    # the header button goes through the same path (offline in tests -> box unchanged)
    p.calc_btn.click()
    assert p.wx.toPlainText() == box
    p.new_flight(confirm=False, open_drawer=False)  # another flight: the note goes
    assert not p.taf_note.isVisibleTo(p)
    win.close()
