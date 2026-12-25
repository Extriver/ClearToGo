"""Operator 2026-12-14: Re-check before departure, 'What would make it valid', the airport Timeline and SNOWTAM /
RWYCC (decoder and input). Same engine for every answer; nothing changes the flight until the dispatcher applies it.
FICTIONAL flights and charts (airports as in test_dispatch_flow)."""

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from cleartogo.core.enums import Status  # noqa: E402
from cleartogo.parsers.snowtam import parse_codes, parse_snowtams, strip_snowtams  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
STD, STA = NOW + timedelta(hours=2), NOW + timedelta(hours=13)
V0, V1 = NOW - timedelta(hours=1), NOW + timedelta(hours=27)
VT, ISSUED = f"{V0:%d%H}/{V1:%d%H}", f"{NOW - timedelta(hours=1):%d%H%M}Z"


def _notam(nid: str, icao: str, q: str, e: str) -> str:
    return (f"{nid} NOTAMN\nQ) KZNY/{q}/IV/NBO/A/000/999/4038N07346W005\nA) {icao} B) {NOW:%y%m%d%H%M} "
            f"C) {NOW + timedelta(hours=30):%y%m%d%H%M}\nE) {e}")


def _snowtam(rwy_lines: str, loc: str = "BIKF") -> str:
    return f"(SNOWTAM 0012\n{loc}\n{rwy_lines})"


def _flow(tmp_path, monkeypatch, kbos_taf=None, notams=""):
    from PySide6.QtCore import QDate, QDateTime, QTime
    from cleartogo.core.models import AirportInfo
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.services import Services
    from tests.test_dispatch_flow import _chart
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    services = Services(tmp_path / "aids.db")
    repo = services.repo
    for code in ("KJFK", "KBOS", "BIKF", "CYYR"):
        repo.save_airport_header(AirportInfo(code, code))
    repo.save_chart(_chart("KJFK", "04R", "ILS", "CAT I", 200, rvr_value="1800", rvr_unit="FT"))
    repo.save_chart(_chart("KBOS", "04R", "ILS", "CAT I", 200, vis_value="1/2", vis_unit="SM"))
    repo.save_chart(_chart("BIKF", "01", "ILS", "CAT I", 200, rvr_value="550", rvr_unit="M"))
    repo.save_chart(_chart("CYYR", "08", "ILS", "CAT I", 200, rvr_value="2600", rvr_unit="FT"))
    win = MainWindow(services)
    p = win.page("Dispatch Flow")
    p.new_flight(confirm=False, open_drawer=False)
    p.flight_no.setText("XY123")
    p.dep.setText("LLBG")
    p.dest.setText("KJFK")
    p.std.setDateTime(QDateTime(QDate(STD.year, STD.month, STD.day), QTime(STD.hour, 0)))
    p.sta.setDateTime(QDateTime(QDate(STA.year, STA.month, STA.day), QTime(STA.hour, 0)))
    p.reg.setText("4X-BAK")
    p._reg_entered()
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.alt_in.setText("KBOS")
    p._add_alt()
    p.edto_kind.setCurrentIndex(0)
    e1, e2 = STD + timedelta(hours=5), STD + timedelta(hours=7)
    for code, a, b in (("BIKF", e1, e1 + timedelta(hours=2)), ("CYYR", e2, e2 + timedelta(hours=2))):
        p.edto_in.setText(code)
        p.edto_from.setText(f"{a:%H%M}")
        p.edto_to.setText(f"{b:%H%M}")
        p._add_edto()
    p._refresh_airports()
    for r in range(p.ap_table.rowCount()):
        p.ap_table.cellWidget(r, 2).setCurrentIndex(1)
    kbos_taf = kbos_taf or f"TAF KBOS {ISSUED} {VT} 04012KT 1SM BR OVC004="
    p.wx.setPlainText(
        f"TAF LLBG {ISSUED} {VT} 29010KT 9999 FEW030=\n"
        f"TAF KJFK {ISSUED} {VT} 04010KT P6SM BKN008=\n{kbos_taf}\n"
        f"BIKF -KEF - KEFLAVIK\n01/19  10020 10/28  10056\nFT {ISSUED}  {VT} 09018KT 9999 FEW040=\n\n"
        f"CYYR -YYR - GOOSE BAY\n08/26  11052 15/33  9584\nFT {ISSUED}  {VT} 28008KT P6SM SCT020 BKN030=\n")
    p.notam_box.setPlainText(notams)
    p.run()
    return win, p


def _row(p, icao):
    return next(r for r in p.rows if r.icao == icao)


# ------------------------------------------------------------------ SNOWTAM / RWYCC
def test_snowtam_both_formats_read_and_never_taken_for_a_notam():
    ref = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    text = ("A0201/26 NOTAMN\nQ) XDZZ/QMRLC/IV/NBO/A/000/999/\nA) XDMA B) 2612100000 C) 2612200000\nE) RWY 09/27 "
            "CLSD\n\nSWXD0012 XDMB 12140655\n(SNOWTAM 0012\nXDMB\n12140655 12 5/4/3 100/50/75 NR/04/06 "
            "WET/WET SNOW/SLUSH 40\nRWY 12 SNOWBANKS LEFT 2M.)\n\n(SNOWTAM 0013 A) XDMC B) 12140600 C) 09 D) 6/6/6 "
            "E) NR/NR/NR F) NR/NR/NR G) DRY/DRY/DRY)")
    rest, blocks = strip_snowtams(text)
    assert len(blocks) == 2 and "SNOWTAM" not in rest and "RWY 09/27 CLSD" in rest
    a, b = parse_snowtams(text, ref)
    assert (a.location, a.number, a.runways[0].codes, a.runways[0].lowest) == ("XDMB", "0012", (5, 4, 3), 3)
    assert a.runways[0].condition == ["WET", "WET SNOW", "SLUSH"] and a.runways[0].width_m == 40
    assert a.runways[0].assessed_at == datetime(2026, 12, 14, 6, 55, tzinfo=timezone.utc)
    assert "SNOWBANKS" in a.remarks
    assert (b.location, b.runways[0].runway, b.runways[0].codes) == ("XDMC", "09", (6, 6, 6))
    assert parse_codes("4") == (4, 4, 4) and parse_codes("5/5/2") == (5, 5, 2) and parse_codes("7") is None


def test_reported_rwycc_lowers_the_crosswind_limit_never_raises_it(qapp, tmp_path, monkeypatch):
    low = _snowtam(f"{NOW:%m%d%H%M} 01 5/4/3 100/50/75 NR/04/06 WET/WET SNOW/SLUSH")
    win, p = _flow(tmp_path, monkeypatch, notams=low)
    a = _row(p, "BIKF").assessment
    assert a.flags["rwycc"]["19"]["rwycc"] == 3  # both ends of the runway
    wind = next(c for c in a.checks if c.category.name == "WIND")
    assert any("reported RWYCC 5/4/3" in d and "RWYCC 3)" in d for d in wind.details if d.startswith("RWY 01"))
    assert any("Reported runway condition used" in x for x in wind.reasons)
    assert wind.status in (Status.CONDITIONAL, Status.INVALID, Status.UNKNOWN)  # never VALID on a report
    win.close()
    # a code not lower than the one assumed from the weather is not used
    win, p = _flow(tmp_path, monkeypatch, notams=_snowtam(f"{NOW:%m%d%H%M} 01 6/6/6 NR/NR/NR NR/NR/NR DRY/DRY/DRY"))
    wind = next(c for c in _row(p, "BIKF").assessment.checks if c.category.name == "WIND")
    assert any("not lower" in d for d in wind.details) and not any("Reported runway" in x for x in wind.reasons)
    # the SNOWTAM is not a NOTAM: no manual-review item for it
    assert not any("SNOWTAM" in (i.get("raw") or "") for i in _row(p, "BIKF").assessment.notam_items)
    win.close()


def test_rwycc_entered_by_the_dispatcher_is_saved_and_used(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch)
    p.rwycc_icao.setText("BIKF")
    p.rwycc_rwy.setText("01")
    p.rwycc_codes.setText("3")
    p._add_rwycc()
    assert p.flow_state()["rwycc"] == [["BIKF", "01", "3/3/3"]]
    fl, _ = p.build_flight()
    assert fl.runway_conditions == {"BIKF": {"01": "3/3/3"}}
    p.run()
    rep = _row(p, "BIKF").assessment.flags["rwycc"]["01"]
    assert rep["source"] == "entered by the dispatcher" and rep["rwycc"] == 3
    fid = p.flow_id
    p.new_flight(confirm=False, open_drawer=False)
    assert p.rwycc_table.rowCount() == 0
    p.load_flow(fid)
    assert p._rwycc_rows() == [["BIKF", "01", "3/3/3"]]
    win.close()


def test_snowtam_in_the_decoder_and_the_notams_tab(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch,
                   notams=_snowtam(f"{NOW:%m%d%H%M} 10 2/2/2 100/100/100 06/06/06 STANDING WATER/STANDING WATER/"
                                   "STANDING WATER"))
    k = next(i for i, r in enumerate(p.rows) if r.icao == "BIKF")
    p.select_airport(k)
    assert "Runway condition" in p.notam_view.toPlainText() and "2/2/2" in p.notam_view.toPlainText()
    p.open_decoder("SNOWTAM 0012", p.rows[k])
    dlg = p._decoder_dialog
    text = dlg.view.toPlainText()
    assert "medium to poor" in text and "standing water" in text and "ORIGINAL SNOWTAM" in text.upper()
    dlg.close()
    win.close()


# ------------------------------------------------------------------ what would make it valid
def test_what_would_make_it_valid_figures_and_options(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch)
    k = next(i for i, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(k)
    assert "whatif" in p.d_action.text() and "What would make it valid" in p.checks_view.toPlainText()
    dlg = p.open_whatif()
    w = dlg.w
    assert w.status == Status.INVALID and w.figures.required.startswith("ceiling 600 ft")
    assert "ceiling 200 ft below" in w.figures.short
    titles = [o.title for o in w.options]
    assert titles[0].startswith("Later departure: no improvement") and any(o.action == "suggest" for o in w.options)
    assert "Forecast below the planning minimum" in dlg.view.toPlainText()
    dlg.close()
    win.close()


def test_later_departure_found_with_the_same_engine(qapp, tmp_path, monkeypatch):
    better = STA + timedelta(hours=3)
    win, p = _flow(tmp_path, monkeypatch,
                   kbos_taf=f"TAF KBOS {ISSUED} {VT} 04012KT 1SM BR OVC004 FM{better:%d%H}00 04012KT P6SM BKN030=")
    k = next(i for i, r in enumerate(p.rows) if r.icao == "KBOS")
    p.select_airport(k)
    w = p.open_whatif().w
    later = w.options[0]
    assert later.title.startswith("Later departure:") and later.status in (Status.VALID, Status.CONDITIONAL)
    # the flight itself is unchanged
    assert p.last.flight.etd == STD and _row(p, "KBOS").status == Status.INVALID
    p._whatif_dialog.close()
    win.close()


# ------------------------------------------------------------------ timeline
def test_timeline_lanes_bars_and_window(qapp, tmp_path, monkeypatch):
    from cleartogo.engine.timeline import build
    win, p = _flow(tmp_path, monkeypatch, notams=_notam("A0101/26", "KJFK", "QMRLC", "RWY 04R/22L CLSD"))
    tl = build(p.last)
    lanes = {l.icao: l for l in tl.lanes}
    assert set(lanes) == {"LLBG", "KJFK", "KBOS", "BIKF", "CYYR"}
    assert lanes["KBOS"].verdict == "fails in the window"
    assert any(b.lane == "TAF" and b.status == Status.INVALID for b in lanes["KBOS"].bars)
    assert any(b.lane == "NOTAM" and b.closure for b in lanes["KJFK"].bars)
    assert lanes["BIKF"].window[0] is not None and tl.start <= lanes["BIKF"].window[0] < tl.end
    dlg = p.open_timeline()
    dlg.resize(1200, 700)
    dlg.show()
    QtWidgets.QApplication.processEvents()
    assert dlg.view.hits  # drawn, with tooltips
    dlg.close()
    win.close()


# ------------------------------------------------------------------ re-check
def test_recheck_compares_then_applies_only_when_asked(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch, notams="NIL")
    before = {r.icao: r.status for r in p.rows}
    wx_before = p.wx.toPlainText()
    dlg = p.open_recheck()
    new = (f"TAF AMD KBOS {NOW:%d%H%M}Z {NOW:%d%H}/{V1:%d%H} 04012KT P6SM BKN030=\n\n"
           + _notam("A0102/26", "KJFK", "QMRLC", "RWY 04R/22L CLSD") + "\n\n"
           + _notam("Z0001/26", "EGLL", "QMRLC", "RWY 09L/27R CLSD"))  # not this flight: ignored
    dlg.box.setPlainText(new)
    dlg.run_compare()
    rc = p._recheck
    ch = {a.icao: a for a in rc.airports}
    assert ch["KJFK"].direction == "worse" and ch["KJFK"].what[0].startswith("new NOTAM A0102/26")
    assert ch["KBOS"].direction == "better" and any(w.startswith("TAF amended") for w in ch["KBOS"].what)
    assert [n.notam_id for n in rc.notams] == ["A0102/26"] and rc.notams[0].closure
    assert "worse: KJFK destination" in dlg.view.toPlainText()
    # the NOTAM box said NIL: once NOTAMs are added the other airports lose it - shown before applying
    assert any("NOTAMs not provided" in w for w in ch["BIKF"].what)
    # nothing changed yet
    assert p.wx.toPlainText() == wx_before and {r.icao: r.status for r in p.rows} == before
    dlg.run_apply()
    assert "TAF AMD KBOS" in p.wx.toPlainText() and wx_before.strip() in p.wx.toPlainText()  # added, old kept
    assert "A0102/26" in p.notam_box.toPlainText() and "NIL" not in p.notam_box.toPlainText()
    assert "EGLL" not in p.notam_box.toPlainText()
    assert _row(p, "KJFK").status == Status.INVALID and _row(p, "KBOS").status != Status.INVALID
    win.close()


def test_recheck_from_the_flights_list(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch)
    it = p.flight_list.item(0)
    p.new_flight(confirm=False, open_drawer=False)
    dlg = p.recheck_listed(it)
    assert dlg is not None and p.last is not None and p.last.flight.destination == "KJFK"
    dlg.close()
    win.close()


def test_calculate_in_the_edit_panel_passes_no_fetcher(qapp, tmp_path, monkeypatch):
    """Regression 2026-12-24: the Edit flight panel's Calculate button sent clicked(False) as the TAF fetcher
    ('bool' object is not callable)."""
    win, p = _flow(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(p, "generate_tafs", lambda fetcher=None, quiet=False: seen.append(fetcher) or 0)
    monkeypatch.setattr(p, "run", lambda *a, **k: None)
    p.calc_now.click()
    assert seen == [None]
    win.close()


# ------------------------------------------------------------------ operator 2026-12-25: fewer needless CHECKs
def _faa(nid: str, icao: str, e: str) -> str:
    return f"{nid} NOTAMN A) {icao} B) {NOW:%y%m%d%H%M} C) {NOW + timedelta(hours=30):%y%m%d%H%M} E) {e}"


def test_only_notams_that_matter_are_left_to_review(qapp, tmp_path, monkeypatch):
    notams = "\n\n".join([
        _faa("A0001/26", "KJFK", "IAP XRAY INTL, XRAY CITY. ILS OR LOC RWY 4R, AMDT 16B... S-ILS 4R DA 217/HAT 204."),
        _faa("A0002/26", "KJFK", "IAP XRAY INTL, XRAY CITY. ILS OR LOC RWY 31R, AMDT 16B... S-ILS 31R DA 217."),
        _faa("A0003/26", "KJFK", "RWY 13L RLLS U/S"),
        _faa("A0004/26", "KJFK", "NAV ILS RWY 22L IM U/S"),
        _faa("A0005/26", "KJFK", "CRANE ERECTED 2NM N OF AD UP TO 245FT AMSL"),
        _faa("A0006/26", "KJFK", "CRANE 300FT AGL ON FINAL, RWY 13L THR DISPLACED 300M")])
    win, p = _flow(tmp_path, monkeypatch, notams=notams)
    jfk = _row(p, "KJFK")
    review = " ".join(c for c in jfk.conditions if "to review" in c)
    assert "A0001/26" in review                                   # amendment of the approach used (ILS 04R)
    assert "A0006/26" in review                                   # crane with a runway effect
    for nid in ("A0002/26", "A0003/26", "A0004/26", "A0005/26"):  # other approach / no OM-A penalty / obstacle
        assert nid not in review, nid
    items = {i["id"]: i for i in jfk.assessment.notam_items}
    assert items["A0002/26"]["handled_by"].startswith("Approach procedure (not the approach used")
    assert "no OM-A landing-minima penalty" in items["A0003/26"]["not_relevant"]
    assert items["A0005/26"]["not_relevant"].startswith("obstacle / crane")


def test_default_vref_of_the_aircraft_type_clears_the_approach_category_item(qapp, tmp_path, monkeypatch):
    win, p = _flow(tmp_path, monkeypatch)
    assert any("Approach category (USA)" in c for c in _row(p, "KJFK").conditions)
    repo = p.services.repo
    ac = repo.get_aircraft(p.aircraft.currentData())
    ac.default_vref_kt = 135
    repo.save_aircraft(ac)
    assert repo.get_aircraft(ac.code).default_vref_kt == 135
    p.run()
    jfk = _row(p, "KJFK")
    assert not any("Approach category" in c for c in jfk.conditions)
    note = jfk.assessment.flags["approach_category"]
    assert note["vref"] == 135 and note["vref_default"] and "default of the aircraft type" in note["note"]
    p.vref.setText("150")                                          # the flight's own Vref wins
    p.run()
    assert _row(p, "KJFK").assessment.flags["approach_category"]["category"] == "D"
