"""Jeppesen Trip Kit minima reader + import (operator 2026-12-03).

The real trip kits are licensed to the operator and never used in tests: these tests draw a small FICTIONAL chart
(airport XAAA) with the same structure - a minima box with grid lines, merged cells across categories, 'ALS out'
sub-columns, a LOC (GS out) column and a circling part."""

from __future__ import annotations

import os

import pymupdf
import pytest

from dispatch_assistant.data.jeppesen_tripkit import (parse_heights, parse_vis_cell, read_page, read_pdf,
                                                      split_cell)
from dispatch_assistant.data.tripkit_import import (EXISTS, MANUAL, PARTIAL, READY, apply_import, plan_import,
                                                    read_folder, to_chart)


def _t(page, x, y, text, size=6.0):
    page.insert_text((x, y), text, fontsize=size, fontname="helv")


def _line(page, x0, y0, x1, y1):
    page.draw_line((x0, y0), (x1, y1), width=0.6)


def draw_chart(doc, icao="XAAA", ref="11-1", title="ILS or LOC Rwy 09", ils_da="335'", ils_dh="(200')",
               loc_mda="450'", loc_mdh="(315')", loc_cell="R800m", circ_c="870'(735') V2400m"):
    page = doc.new_page(width=360, height=630)
    _t(page, 12, 40, f"{icao}/{icao[1:]}", 9)
    _t(page, 150, 30, ref, 8)
    _t(page, 230, 30, "1 JAN 26", 6)
    _t(page, 180, 55, title, 9)
    _t(page, 12, 60, "DEMO FICTIONAL CHART", 6)
    # box outline and header
    _line(page, 13, 500, 350, 500)
    _line(page, 13, 598, 350, 598)
    _line(page, 13, 500, 13, 598)
    _line(page, 350, 500, 350, 598)
    _t(page, 15, 510, "Standard", 7)
    _t(page, 100, 510, "STRAIGHT-IN LANDING", 6)
    _t(page, 270, 510, "CIRCLE-TO-LAND", 6)
    _line(page, 255, 500, 255, 598)  # straight-in | circling
    _line(page, 140, 515, 140, 598)  # ILS | LOC
    _t(page, 70, 522, "ILS", 7)
    _t(page, 30, 535, "DA(H)", 5)
    _t(page, 50, 535, ils_da, 10)
    _t(page, 72, 535, ils_dh, 6)
    _t(page, 170, 522, "LOC (GS out)", 7)
    _t(page, 150, 535, "MDA(H)", 5)
    _t(page, 175, 535, loc_mda, 10)
    _t(page, 197, 535, loc_mdh, 6)
    _line(page, 22, 540, 255, 540)
    _line(page, 85, 540, 85, 598)  # ILS | ILS ALS out
    _t(page, 95, 547, "ALS out", 6)
    _line(page, 200, 540, 200, 598)  # LOC | LOC ALS out
    _t(page, 210, 547, "ALS out", 6)
    _line(page, 13, 550, 350, 550)  # header bottom
    # category column
    _line(page, 22, 550, 22, 598)
    for y, k in ((558, "A"), (570, "B"), (582, "C"), (594, "D")):
        _t(page, 15, y, k, 6)
    for y in (562, 574, 586):
        _line(page, 13, y, 22, y)
    # data: ILS R550m for A-D, ILS ALS out R1200m A-B / R1400m C-D
    _t(page, 35, 578, "R550m", 8)
    _line(page, 85, 574, 140, 574)
    _t(page, 95, 569, "R1200m", 8)
    _t(page, 95, 593, "R1400m", 8)
    # LOC
    _t(page, 150, 578, loc_cell, 8)
    _t(page, 210, 578, "R1500m", 8)
    # circling: Max Kts column + one row per category
    _line(page, 275, 550, 275, 598)
    _t(page, 258, 545, "Max Kts", 5)
    _t(page, 290, 545, "MDA(H) VIS", 5)
    for y in (562, 574, 586):
        _line(page, 255, y, 350, y)
    for y, kt, txt in ((559, "100", "600'(465') V1500m"), (571, "135", "670'(535') V1600m"),
                       (583, "180", circ_c), (595, "205", "940'(805') V3600m")):
        _t(page, 258, y, kt, 6)
        _t(page, 280, y, txt, 7)
    _t(page, 13, 620, "CHANGES: none.", 5)
    return page


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def services(tmp_path):
    from dispatch_assistant.ui.services import Services
    return Services(tmp_path / "tripkit.db")


@pytest.fixture
def chart_pdf(tmp_path):
    doc = pymupdf.open()
    draw_chart(doc)
    draw_chart(doc, ref="12-1", title="RNP Rwy 27", ils_da="345'", ils_dh="(210')")  # second chart, other rwy
    p = tmp_path / "tripkit-demo.pdf"
    doc.save(p)
    return p


# ------------------------------------------------------------------------------------------- value parsing

def test_vis_cells():
    assert parse_vis_cell("R550m")[0] == {"rvr_value": "550", "rvr_unit": "M"}
    assert parse_vis_cell("RVR 1200m")[0] == {"rvr_value": "1200", "rvr_unit": "M"}
    assert parse_vis_cell("V1500m")[0] == {"vis_value": "1500", "vis_unit": "M"}
    assert parse_vis_cell("R/V1500m")[0] == {"rvr_value": "1500", "rvr_unit": "M", "vis_value": "1500",
                                             "vis_unit": "M"}
    # USA / Canada: RVR in hundreds of feet, visibility in SM - only where SM is the national unit
    assert parse_vis_cell("RVR 24 or 1/2", sm_region=True)[0] == {"rvr_value": "2400", "rvr_unit": "FT",
                                                                  "vis_value": "1/2", "vis_unit": "SM"}
    assert parse_vis_cell("R50 or V1", sm_region=True)[0] == {"rvr_value": "5000", "rvr_unit": "FT",
                                                              "vis_value": "1", "vis_unit": "SM"}
    assert parse_vis_cell("V1 1/4", sm_region=True)[0] == {"vis_value": "1 1/4", "vis_unit": "SM"}
    vals, probs = parse_vis_cell("V1 1/4", sm_region=False)  # SM outside USA/Canada: not assumed
    assert not vals and probs
    vals, probs = parse_vis_cell("RVR 24")  # hundreds of feet outside USA/Canada: not assumed
    assert not vals and probs
    assert parse_vis_cell("NOT APPLICABLE")[0] == {"na": True}
    assert parse_vis_cell("550m")[1]  # RVR or VIS not printed -> problem, nothing guessed
    assert parse_vis_cell("550m", "RVR")[0] == {"rvr_value": "550", "rvr_unit": "M"}
    assert parse_vis_cell("C2400m")[1]  # unknown prefix -> problem


def test_heights():
    h, kind, probs = parse_heights("DA(H) ABC: 361'(200') D: 363'(202')")
    assert kind == "DA" and not probs
    assert h["A"] == h["C"] == {"alt": 361, "height": 200} and h["D"] == {"alt": 363, "height": 202}
    h, kind, _ = parse_heights("DA/ MDA(H) 560'(440')")
    assert kind == "DA/MDA" and h["*"] == {"alt": 560, "height": 440}
    # a climb gradient is not a height; '(460')' wrapped onto the next line is paired (exactly one of each)
    h, kind, probs = parse_heights("DA(H) A:929'(440') CD:949' Missed apch climb gradient MIN 2.5% (152'/NM) "
                                   "(460')")
    assert h["C"] == h["D"] == {"alt": 949, "height": 460} and not probs
    _h, _k, probs = parse_heights("DA(H) 889 (281')")  # ambiguous -> problem
    assert probs


def test_split_cell():
    assert split_cell("ALS out R1200m") == ("ALS out", None, "R1200m")
    assert split_cell("560'(527')-1") == ("", {"alt": 560, "height": 527}, "1")
    assert split_cell("TDZ or CL out R550m")[0] == "TDZ or CL out"


# --------------------------------------------------------------------------------------------- chart reading

def test_read_fictional_chart(chart_pdf):
    doc = pymupdf.open(chart_pdf)
    r = read_page(doc[0], 1, str(chart_pdf))
    assert (r.icao, r.chart_ref, r.chart_date) == ("XAAA", "11-1", "01JAN26")
    assert not r.issues
    aps = {a.variant: a for a in r.approaches}
    assert set(aps) == {"ILS", "LOC (GS out)", "CIRCLING"}
    ils = aps["ILS"]
    assert ils.runway == "09" and ils.approach_type == "ILS" and ils.ok, ils.issues
    for m in ils.minima:
        assert (m.da_ft, m.dh_ft, m.rvr_value, m.rvr_unit) == (335, 200, "550", "M")
    # ALS out values are kept as remarks of the main minima (merged cells A-B and C-D resolved by the lines)
    assert "ALS out: RVR 1200 M" in ils.minima[0].remarks and "ALS out: RVR 1200 M" in ils.minima[1].remarks
    assert "ALS out: RVR 1400 M" in ils.minima[2].remarks and "ALS out: RVR 1400 M" in ils.minima[3].remarks
    loc = aps["LOC (GS out)"]
    assert loc.approach_type == "LOC" and loc.ok
    assert all((m.mda_ft, m.mdh_ft, m.rvr_value) == (450, 315, "800") for m in loc.minima)
    circ = aps["CIRCLING"]
    assert circ.ok, circ.issues
    assert [(m.mda_ft, m.mdh_ft, m.vis_value) for m in circ.minima] == [
        (600, 465, "1500"), (670, 535, "1600"), (870, 735, "2400"), (940, 805, "3600")]
    assert all(not m.rvr_value for m in circ.minima)


def test_unreadable_value_is_flagged_not_guessed(tmp_path):
    doc = pymupdf.open()
    draw_chart(doc, loc_cell="XYZ")
    r = read_page(doc[0], 1, "x")
    loc = next(a for a in r.approaches if a.variant == "LOC (GS out)")
    assert not loc.ok and any("not understood" in i for i in loc.issues)
    assert all(not m.rvr_value and not m.vis_value for m in loc.minima)


def test_inconsistent_heights_are_flagged(tmp_path):
    """DA - DH (threshold elevation) must agree across the chart: a misread height is flagged."""
    doc = pymupdf.open()
    draw_chart(doc, loc_mda="450'", loc_mdh="(115')")
    r = read_page(doc[0], 1, "x")
    loc = next(a for a in r.approaches if a.variant == "LOC (GS out)")
    assert any("threshold elevation" in i for i in loc.issues)


def test_circling_na_category(tmp_path):
    doc = pymupdf.open()
    draw_chart(doc, circ_c="NOT APPLICABLE")
    r = read_page(doc[0], 1, "x")
    circ = next(a for a in r.approaches if a.approach_type == "CIRCLING")
    c = next(m for m in circ.minima if m.cat == "C")
    assert c.na and not c.has_height


# --------------------------------------------------------------------------------------------------- import

def test_plan_and_import(chart_pdf, services):
    repo = services.repo
    reads = read_pdf(str(chart_pdf))
    rows, manual = plan_import(reads, {})
    assert not manual
    by = {(r.proposal.chart_ref, r.proposal.variant): r for r in rows}
    assert by[("11-1", "ILS")].status == READY and by[("11-1", "ILS")].tick
    # identical circling minima on both charts -> one entry
    assert sum(1 for r in rows if r.proposal.approach_type == "CIRCLING") == 1
    n, problems = apply_import(repo, rows)
    assert not problems and n == len([r for r in rows if r.tick])
    a = repo.get_airport("XAAA")
    assert a is not None and a.charts
    ils = next(c for c in a.charts if c.approach_type == "ILS" and c.runway == "09")
    assert ils.needs_verification and ils.last_verified is None and ils.verification_due
    assert ils.chart_ref == "11-1" and "Jeppesen Trip Kit" in ils.remarks and "page 1" in ils.remarks
    c = ils.minima_for("C")
    assert (c.da_ft, c.dh_ft, c.rvr_value, c.rvr_unit, c.vis_value) == (335, 200, "550", "M", "")
    assert "ALS out" in c.remarks
    # a second planning sees the runway as already in the database - never overwritten, not ticked
    existing = {x.icao: x.charts for x in repo.list_airports() if x.charts}
    rows2, _ = plan_import(read_pdf(str(chart_pdf)), existing)
    ils2 = next(r for r in rows2 if r.proposal.chart_ref == "11-1" and r.proposal.variant == "ILS")
    assert ils2.status == EXISTS and not ils2.tick


def test_partial_categories_and_lnav_vnav():
    from dispatch_assistant.data.jeppesen_tripkit import ApproachProposal, CatMinima
    from dispatch_assistant.data.tripkit_import import _row
    a = ApproachProposal("XAAA", "09", "LNAV/VNAV", "LNAV/VNAV", "12-1", "01JAN26", "RNP Rwy 09", "Standard", 1,
                         "f.pdf")
    a.minima = [CatMinima(k, da_ft=500, dh_ft=365, rvr_value="1200", rvr_unit="M") for k in "ABC"]
    a.minima.append(CatMinima("D"))
    a.issues = ["CAT D: RVR/VIS not read"]
    row = _row(a, [])
    assert row.status == PARTIAL and row.cats == ["A", "B", "C"]
    assert row.tick  # LNAV/VNAV = NPA in ISRAIR (operator 2026-12-04, Q20)
    ch = to_chart(row)
    assert ch.oma_category == "NPA"
    assert [m.aircraft_cat for m in ch.minima] == ["A", "B", "C"] and "CAT D: not read" in ch.remarks
    a.issues.append("runway not found in the chart title")  # chart-level problem -> nothing imported
    assert _row(a, []).status == MANUAL


def test_read_folder_cache(chart_pdf):
    folder = os.path.dirname(chart_pdf)
    reads, problems = read_folder(folder)
    assert not problems and len(reads) == 2
    assert os.path.exists(os.path.join(folder, "minima-cache.json"))
    reads2, _ = read_folder(folder)  # from the cache
    assert [a.variant for r in reads2 for a in r.approaches] == [a.variant for r in reads for a in r.approaches]
    assert reads2[0].approaches[0].minima[0].da_ft == 335


def test_import_dialog(qapp, chart_pdf, services):
    from dispatch_assistant.ui.tripkit_import_dialog import TripkitImportDialog
    dlg = TripkitImportDialog(services, None, folder=os.path.dirname(chart_pdf))
    dlg.only_auth.setChecked(False)  # the fictional airport is on no authorized list
    dlg.read_now()
    assert dlg.table.rowCount() == len(dlg.shown) > 0
    ticked = sum(1 for r in dlg.rows if r.tick)
    from unittest.mock import patch
    with patch("dispatch_assistant.ui.tripkit_import_dialog.QMessageBox.information"):
        n = dlg.do_import()
    assert n == ticked and dlg.saved == ticked
    assert all(r.status == EXISTS for r in dlg.rows if r.existing and "(imported)" in r.existing[0])
    assert services.repo.get_airport("XAAA").charts
    dlg.close()


def test_second_airport_chart_numbers():
    """A city's 2nd / 3rd airport uses 21- / 31- approach charts (e.g. KJFK 21-1); 10-9 / 20-9 are not approaches."""
    from dispatch_assistant.data.jeppesen_tripkit import _CHART_REF
    for ok in ("11-1", "21-1", "22-10", "31-4A", "18-2"):
        assert _CHART_REF.match(ok)
    for no in ("10-9", "20-9A", "19-1", "1-1"):
        assert not _CHART_REF.match(no)


def test_lpv_and_lnav_vnav_are_npa():
    """Operator 2026-12-04 (Q20): LPV and LNAV/VNAV are NPA - the published DA(H) is kept as MDA(H)."""
    from dispatch_assistant.data.jeppesen_tripkit import (ApproachProposal, CatMinima, _set_height,
                                                          oma_category_of)
    assert oma_category_of("LPV", "RNAV (GNSS) Rwy 33") == "NPA"
    assert oma_category_of("LNAV/VNAV", "RNP Rwy 09") == "NPA"
    assert oma_category_of("ILS", "ILS Rwy 09") == "CAT I"
    for typ in ("LPV", "LNAV/VNAV"):
        a = ApproachProposal("XAAA", "33", typ, typ, "12-4", "", "RNAV Rwy 33", "Standard", 1, "f.pdf")
        cm = CatMinima("C")
        _set_height(cm, "DA", {"alt": 349, "height": 200}, a)
        assert (cm.da_ft, cm.dh_ft, cm.mda_ft, cm.mdh_ft) == (None, None, 349, 200)
        assert any("published as DA(H)" in r for r in cm.remarks)


def test_rvr_and_vis_shown_separately():
    """'RVR 18 or 1/2' charts: RVR and visibility are separate minima - separate values, never merged."""
    from dispatch_assistant.data.jeppesen_tripkit import ApproachProposal, CatMinima
    from dispatch_assistant.data.tripkit_import import _row
    from dispatch_assistant.ui.tripkit_import_dialog import minima_parts
    a = ApproachProposal("KXAA", "04", "ILS", "ILS", "11-1", "", "ILS Rwy 4", "TERPS", 1, "f.pdf")
    a.minima = [CatMinima(k, da_ft=212, dh_ft=200, rvr_value="1800", rvr_unit="FT", vis_value="1/2", vis_unit="SM")
                for k in "ABCD"]
    row = _row(a, [])
    assert minima_parts(row, "C") == ("DA 212'(200')", "1800 FT", "1/2 SM")
    ch = to_chart(row)
    m = ch.minima_for("C")
    assert (m.rvr_value, m.rvr_unit, m.vis_value, m.vis_unit) == ("1800", "FT", "1/2", "SM")


def test_us_stacked_fraction_on_its_own_line():
    """US charts: 'RVR 24' / 'or 1/2' where the 1/2 is printed in the small text size on a line of its own."""
    from dispatch_assistant.data.jeppesen_tripkit import _Ch, _text
    F = "FT-11-Jeppesen"
    def ch(c, x, base, size, lbase=None):
        return _Ch(c, x, base - size, x + size * 0.6, base + 1, size, F, base, base if lbase is None else lbase)
    cs = [ch("R", 119.6, 567.9, 4.8), ch("V", 122.5, 567.9, 4.8), ch("R", 125.9, 567.9, 4.8),
          ch("2", 131.8, 567.9, 8.1), ch("4", 136.8, 567.9, 8.1),
          ch("o", 123.1, 576.3, 4.8), ch("r", 126.0, 576.3, 4.8),
          ch("1", 129.4, 573.3, 4.8), ch("2", 134.3, 576.5, 4.8, lbase=573.3)]
    assert _text(cs)[0] == "RVR 24 or 1/2"
    vals, problems = parse_vis_cell("RVR 24 or 1/2", sm_region=True)
    assert not problems and (vals["rvr_value"], vals["rvr_unit"], vals["vis_value"], vals["vis_unit"]) == \
        ("2400", "FT", "1/2", "SM")


def test_ensure_airport_ignores_approval_stub(services, monkeypatch):
    """An authorised airport not yet in the database: get_airport returns a stub - the import must still create it."""
    from dispatch_assistant.core.models import AirportInfo
    from dispatch_assistant.data.tripkit_import import ensure_airport
    repo = services.repo
    monkeypatch.setattr(type(repo), "get_airport", lambda self, icao: AirportInfo(icao=icao, name="stub"))
    assert not repo.has_airport_record("XBBB")
    ensure_airport(repo, "XBBB")
    assert repo.has_airport_record("XBBB")


def test_below_sea_level_aerodrome_accepted():
    """EHAM (-11 ft): DA(H) -1'(10') style values - DA below DH is valid there; a large gap is still an error."""
    from dispatch_assistant.core.models import ChartMinima
    assert not ChartMinima("C", da_ft=189, dh_ft=200, rvr_value="550", rvr_unit="M").validate()
    assert not ChartMinima("C", mda_ft=400, mdh_ft=415, rvr_value="1000", rvr_unit="M").validate()
    assert "DA is lower than DH" in ChartMinima("C", da_ft=200, dh_ft=1200, rvr_value="550", rvr_unit="M").validate()
