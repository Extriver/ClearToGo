"""Runways from the Jeppesen Trip Kit airport chart (10-9) -> Airports database (operator 2026-12-08).

The real trip kits are licensed to the operator and never used in tests: these tests draw a small FICTIONAL airport
chart (XAAA) with the same structure - diagram with runway numbers, magnetic bearings, variation and a length label;
'ADDITIONAL RUNWAY INFORMATION' table with grid lines, a merged width cell, 'NA' and a take-off footnote."""

from __future__ import annotations

from datetime import date

import pymupdf
import pytest

from cleartogo.core.models import REFERENCE_RUNWAYS, AirportInfo, Runway
from cleartogo.data import jeppesen_runways as jr
from cleartogo.data.runway_import import (EXISTS, MANUAL, PARTIAL, READY, apply_import, plan_import, read_folder,
                                          to_runways)


@pytest.fixture
def services(tmp_path):
    from cleartogo.ui.services import Services
    return Services(tmp_path / "rwy.db")


@pytest.fixture(autouse=True)
def courier_markers(monkeypatch):
    """Jeppesen footnote markers use its symbol fonts; the fictional chart draws them in Courier."""
    monkeypatch.setattr(jr, "_is_marker", lambda ch: "Courier" in ch.font)


def _t(page, x, y, text, size=6.0, font="helv"):
    page.insert_text((x, y), text, fontsize=size, fontname=font)


def _line(page, x0, y0, x1, y1, w=0.6):
    page.draw_line((x0, y0), (x1, y1), width=w)


def draw_airport(doc, icao="XAAA", var="03°E", b09="087°", b27="267°", length="9843'3000m", thr27=("9514'", "2900m"),
                 diagram=True):
    page = doc.new_page(width=360, height=630)
    _t(page, 12, 40, f"{icao}/{icao[1:]}", 9)
    _t(page, 150, 30, "10-9", 8)
    _t(page, 230, 30, "1 JAN 26", 6)
    _t(page, 12, 60, "DEMO FICTIONAL CHART", 6)
    if diagram:
        if var:
            _t(page, 40, 90, var, 6)
        _line(page, 60, 200, 300, 200, 3)
        _t(page, 45, 203, "09", 7)
        _t(page, 42, 214, b09, 6)
        _t(page, 305, 203, "27", 7)
        _t(page, 303, 214, b27, 6)
        if length:
            _t(page, 150, 196, length, 6)
    # runway table
    _t(page, 100, 340, "ADDITIONAL RUNWAY INFORMATION", 6)
    for x, word in ((12, "RWY"), (198, "Threshold"), (245, "Glide"), (262, "Slope"), (288, "TAKE-OFF"),
                    (326, "WIDTH")):
        _t(page, x, 360, word, 5)
    for x in (10, 30, 195, 240, 285, 322, 350):
        _line(page, x, 350, x, 400)
    _line(page, 10, 350, 350, 350)
    _line(page, 10, 365, 350, 365)
    _line(page, 10, 383, 322, 383)  # between the two directions - not across the merged width cell
    _line(page, 10, 400, 350, 400)
    _t(page, 12, 377, "09", 6)
    _t(page, 35, 377, "HIRL CL RVR", 5)
    _t(page, 300, 377, "5", 6, "cour")  # take-off: see footnote 5
    _t(page, 14, 395, "27", 6)
    _t(page, 35, 395, "HIRL CL TDZ RVR", 5)
    if thr27:
        _t(page, 198, 395, thr27[0], 5)
        _t(page, 220, 395, thr27[1], 5)
    _t(page, 298, 395, "NA", 6)
    _t(page, 328, 386, "148'", 5)
    _t(page, 330, 394, "45m", 5)
    # footnote: take-off run available
    _t(page, 12, 420, "5", 6, "cour")
    _t(page, 20, 420, "TAKE-OFF RUN AVAILABLE", 5)
    _t(page, 20, 430, "RWY 09:", 5)
    _t(page, 40, 440, "From rwy head 9843' (3000m)", 5)
    return page


def make_kit(path, airports=(("XAAA", {}),)):
    doc = pymupdf.open()
    toc = []
    for icao, kw in airports:
        draw_airport(doc, icao, **kw)
        toc += [[1, icao, doc.page_count], [2, "AIRPORT, AIRPORT INFO, TAKE-OFF MNMS", doc.page_count]]
    doc.set_toc(toc)
    doc.save(str(path))
    doc.close()
    return str(path)


def test_runways_read_from_table_and_diagram(tmp_path):
    a = jr.read_pdf(make_kit(tmp_path / "kit.pdf"))[0]
    assert (a.icao, a.chart_ref, a.chart_date, a.pages, a.mag_var) == ("XAAA", "10-9", "01JAN26", [1], 3.0)
    r09, r27 = a.runways
    assert r09.designator == "09" and r27.designator == "27"
    assert (r09.mag_bearing, r09.true_heading, r27.true_heading) == (87.0, 90.0, 270.0)  # magnetic + 3 E
    assert r09.length_m == r27.length_m == 3000
    assert r09.width_m == r27.width_m == 45  # merged cell, metres
    assert r09.lda_m is None  # empty on the chart: never filled from the runway length
    assert r27.lda_m == 2900
    assert r09.tora_m == 3000 and "footnote" in " ".join(r09.notes)  # 'From rwy head' in footnote 5
    assert r27.tora_m is None and any("NA on the chart" in n for n in r27.notes)
    assert r09.lighting == "HIRL CL RVR" and r27.lighting == "HIRL CL TDZ RVR"
    assert not a.issues and not r09.issues and not r27.issues


def test_west_variation_subtracts(tmp_path):
    a = jr.read_pdf(make_kit(tmp_path / "k.pdf", (("XAAA", {"var": "02°W", "b09": "092°", "b27": "272°"}),)))[0]
    assert [r.true_heading for r in a.runways] == [90.0, 270.0]


@pytest.mark.parametrize("kw, issue", [
    ({"var": ""}, "magnetic variation not found"),
    ({"b09": "120°"}, "magnetic bearing not read"),          # not next to a matching runway number
    ({"b27": "275°"}, "not opposite"),                         # 087 / 275: not 180 deg apart
    ({"length": ""}, "runway length not read"),
    ({"diagram": False}, "magnetic variation not found"),
])
def test_anything_that_does_not_fit_is_left_empty_and_listed(tmp_path, kw, issue):
    a = jr.read_pdf(make_kit(tmp_path / "k.pdf", (("XAAA", kw),)))[0]
    text = " ".join(a.issues + [i for r in a.runways for i in r.issues])
    assert issue in text
    if "variation" in issue or "bearing" in issue or "opposite" in issue:
        assert any(r.true_heading is None for r in a.runways)


def test_a_length_label_shorter_than_the_take_off_run_is_not_used(tmp_path):
    a = jr.read_pdf(make_kit(tmp_path / "k.pdf", (("XAAA", {"length": "8202'2500m"}),)))[0]
    assert all(r.length_m is None for r in a.runways)  # TORA 3000 > 2500: the label belongs to something else


def test_designators_and_reciprocals():
    assert jr.norm_designator("4L") == "04L" and jr.reciprocal("04L") == "22R" and jr.reciprocal("18") == "36"
    assert jr.reciprocal("09C") == "27C"


def test_plan_and_save(tmp_path, services):
    folder = tmp_path / "kits"
    folder.mkdir()
    make_kit(folder / "tripkit-01.pdf", (("XAAA", {}), ("XBBB", {"var": ""})))
    reads, problems = read_folder(str(folder))
    assert not problems and [a.icao for a in reads] == ["XAAA", "XBBB"]
    repo = services.repo
    repo.save_airport(AirportInfo(icao="XBBB", name="FICTIONAL B", data_source="test",
                                  runways=[Runway("10", 100.0, 2000, 45)]))
    existing = {"XBBB": repo.get_airport("XBBB", reference_runways=False).runways}
    rows = plan_import(reads, existing)
    assert [(r.icao, r.status, r.tick) for r in rows] == [("XAAA", READY, True), ("XBBB", EXISTS, False)]
    n, probs = apply_import(repo, rows, today=date(2026, 12, 8))
    assert n == 1 and not probs
    a = repo.get_airport("XAAA", reference_runways=False)
    assert [r.designator for r in a.runways] == ["09", "27"]
    r = a.runways[0]
    assert (r.true_heading_deg, r.length_m, r.width_m, r.tora_m, r.lda_m) == (90.0, 3000, 45, 3000, None)
    assert "Jeppesen trip kit 10-9 01JAN26" in r.data_source and "NOT VERIFIED" in r.data_source
    assert not r.is_reference
    assert "Runways imported 08 Dec 2026" in a.notes and "TODA / ASDA" in a.notes
    # an airport with entered runways is never overwritten, even if ticked
    rows[1].tick = True
    n, probs = apply_import(repo, rows[1:])
    assert n == 0 and "already entered" in probs[0]
    assert [r.designator for r in repo.get_airport("XBBB", reference_runways=False).runways] == ["10"]


def test_partly_read_airport_is_partial_and_keeps_empty_values(tmp_path):
    a = jr.read_pdf(make_kit(tmp_path / "k.pdf", (("XAAA", {"var": ""}),)))[0]
    row = plan_import([a], {})[0]
    assert row.status == PARTIAL and row.tick
    assert all(r.true_heading_deg is None for r in to_runways(a))
    assert any("variation" in p for p in row.problems)


def test_no_runway_table_means_manual(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=360, height=630)
    _t(page, 12, 40, "XCCC/CCC", 9)
    _t(page, 150, 30, "10-9", 8)
    doc.set_toc([[1, "XCCC", 1], [2, "AIRPORT", 1]])
    doc.save(str(tmp_path / "k.pdf"))
    a = jr.read_pdf(str(tmp_path / "k.pdf"))[0]
    assert not a.runways and "no runway table" in a.issues[0]
    assert plan_import([a], {})[0].status == MANUAL


def test_imported_runways_replace_the_reference_list(tmp_path, services):
    """EINN case: once runways are entered (imported), the OurAirports reference list is not used for the airport."""
    folder = tmp_path / "kits"
    folder.mkdir()
    make_kit(folder / "k.pdf")
    reads, _ = read_folder(str(folder))
    apply_import(services.repo, plan_import(reads, {}))
    a = services.repo.get_airport("XAAA")
    assert [r.designator for r in a.runways] == ["09", "27"]
    assert not any(r.data_source == REFERENCE_RUNWAYS for r in a.runways)


def test_old_database_gets_the_runway_source_column(tmp_path):
    import sqlite3
    from cleartogo.data.database import Database
    db = tmp_path / "old.db"
    Database(db)  # current schema
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE runways DROP COLUMN data_source")  # as a database made before 2026-12-08
    con.commit()
    con.close()
    d = Database(db)
    assert "runways.data_source" in d.migrated_columns


def test_dialog_reads_and_saves(tmp_path, services, monkeypatch):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui import runway_import_dialog as rid
    monkeypatch.setattr(rid.QMessageBox, "information", lambda *a, **k: None)
    folder = tmp_path / "kits"
    folder.mkdir()
    make_kit(folder / "k.pdf")
    dlg = rid.RunwayImportDialog(services, folder=str(folder))
    reads, _ = read_folder(str(folder))
    dlg.set_reads(reads)
    assert dlg.table.rowCount() == 1 and dlg.table.item(0, 2).text() == READY
    dlg.table.setCurrentCell(0, 1)
    assert dlg.detail.rowCount() == 2 and dlg.detail.item(0, 1).text() == "90°"
    assert dlg.do_import() == 1 and dlg.rows[0].status == EXISTS
    assert services.repo.get_airport("XAAA", reference_runways=False).runways
