"""Approach Minima Database (manual Jeppesen entries) and VIS / RVR comparison (OM-A 10.1.5.2.8).

All minima below are FICTIONAL test values on fictional airports - not operational data.
"""

from datetime import date, timedelta

import pytest

from dispatch_assistant.core.enums import AirportRole, CheckCategory, Status
from dispatch_assistant.core.models import AirportInfo, ApproachChart, ChartMinima
from dispatch_assistant.core.units import make_visibility, parse_entry, parse_number, region_defaults
from dispatch_assistant.engine.charts import apply_charts, chart_approach

from test_oma_rules import ETD, NOW, ap, base, chk, metar, run, taf


# ------------------------------------------------------------------ units

@pytest.mark.parametrize("text,value", [("800", 800), ("1/2", 0.5), ("1 1/4", 1.25), ("3/4", 0.75), ("1.5", 1.5),
                                        ("", None), ("abc", None), ("1/0", None)])
def test_parse_number(text, value):
    assert parse_number(text) == value


def test_visibility_units_keep_original():
    v = make_visibility("VIS", "1/2", "SM")
    assert v.metres == 805 and v.original == "1/2 SM" and v.kind == "VIS"
    r = make_visibility("RVR", "1800", "FT")
    assert r.metres == 549 and r.original == "RVR 1800 FT" and r.kind == "RVR"
    assert make_visibility("RVR", "550", "M").label == "RVR 550 M"


@pytest.mark.parametrize("text,kind,metres", [("800", "VIS", 800), ("800M", "VIS", 800), ("1/2SM", "VIS", 805),
                                              ("1 1/4 SM", "VIS", 2012), ("RVR 550", "RVR", 550), ("R550", "RVR", 550),
                                              ("RVR 1800FT", "RVR", 549), ("1800FT", "RVR", 549)])
def test_quick_entry(text, kind, metres):
    v = parse_entry(text)
    assert v.kind == kind and v.metres == metres


def test_quick_entry_invalid_and_region_defaults():
    assert parse_entry("RVR 2SM") is None and parse_entry("x") is None
    assert region_defaults("UNITED STATES") == ("SM", "FT") and region_defaults("EUROPE") == ("M", "M")
    assert region_defaults("unknown") == ("M", "M")


def test_minima_validation():
    assert ChartMinima("C", da_ft=1200, dh_ft=200, rvr_value="550", rvr_unit="M").validate() == []
    bad = ChartMinima("E", dh_ft=200, mdh_ft=400, vis_value="x", vis_unit="M")
    errs = " ".join(bad.validate())
    assert "category" in errs and "not both" in errs and "not understood" in errs
    assert "no visibility" in " ".join(ChartMinima("C", dh_ft=200).validate())
    assert "DA is lower" in " ".join(ChartMinima("C", da_ft=100, dh_ft=200, rvr_value="550", rvr_unit="M").validate())


# ------------------------------------------------------------------ chart -> approach

def ils(cat_minima, lighting="HI", oma="CAT I", tdze=None, **kw):
    return ApproachChart("XEDA", "27", "ILS", oma, lighting_class=lighting, tdze_ft=tdze, chart_ref="11-1",
                         chart_date="01 JAN 26", minima=cat_minima, **kw)


def test_chart_category_selection_and_height():
    c = ils([ChartMinima("C", da_ft=1300, rvr_value="550", rvr_unit="M")], tdze=1100)
    a, why = chart_approach(c, "C", 1150)
    assert a.minimum_height_ft == 200 and a.vis_kind == "RVR" and a.minimum_visibility_m == 550
    assert "DA 1300 ft - TDZE 1100 ft" in a.source
    assert chart_approach(c, "D", 1150)[0] is None  # no CAT D line
    c2 = ils([ChartMinima("C", da_ft=1300, rvr_value="550", rvr_unit="M")])  # DA without TDZE / DH
    a, why = chart_approach(c2, "C", 1150)
    assert a is None and "DH not entered" in why
    # a published visibility is used as VIS (not as RVR)
    c3 = ils([ChartMinima("C", dh_ft=200, vis_value="1/2", vis_unit="SM", rvr_value="1800", rvr_unit="FT")])
    a, _ = chart_approach(c3, "C", 0)
    assert a.vis_kind == "VIS" and a.minimum_visibility_m == 805 and a.vis_text == "1/2 SM"


def test_apply_charts_replaces_legacy_approaches():
    info = AirportInfo("XEDA", "TEST", charts=[ils([ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")])])
    out, notes = apply_charts(info, "C")
    assert [x.vis_kind for x in out.approaches] == ["RVR"] and any("not verified" in n for n in notes)
    assert apply_charts(info, "")[1][0].startswith("Aircraft approach category unknown")


# ------------------------------------------------------------------ EDTO comparison with published minima

def _edto(chart, taf_body, metar_body=None):
    airports, data = base(XEDA=ap("XEDA", apps=[], uses=("ALTERNATE",), charts=[chart]))
    data["XEDA"] = (metar("XEDA", metar_body) if metar_body else "", taf("XEDA", taf_body), "NIL")
    return run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
               edto_alternates=["XEDA"], edto_alternate_windows={"XEDA": [60, 120]})


def _wx(fa):
    return chk(fa, "XEDA", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE)


def test_rvr_minimum_vs_forecast_visibility_uses_conversion_table():
    # published RVR 550 m, DH 200 -> EDTO: 400 ft / RVR 1350 m; HI lighting day factor 1.5 -> VIS >= 900 m
    c = ils([ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")])
    w = _wx(_edto(c, "27008KT 0900 BR BKN010"))
    assert w.status == Status.VALID, w.reasons
    assert any("visibility 900 m = RVR 1350 m" in d and "OM-A 10.1.5.2.8" in d for d in w.details)
    w = _wx(_edto(c, "27008KT 0800 BR BKN010"))
    assert w.status == Status.INVALID and any("RVR 1350 m" in r for r in w.reasons)


def test_unknown_lighting_uses_conservative_factor():
    c = ils([ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")], lighting="")
    w = _wx(_edto(c, "27008KT 1300 BR BKN010"))  # 1300 x 1.0 < 1350
    assert w.status == Status.INVALID
    assert any("no lighting" in r or "not entered" in r for r in w.reasons)


def test_visibility_minimum_compared_with_visibility_in_sm():
    # US-style published 1/2 SM (805 m) -> EDTO 1605 m; TAF 1SM (1609 m) meets, 3/4SM (1207 m) does not
    c = ils([ChartMinima("C", dh_ft=200, vis_value="1/2", vis_unit="SM")])
    assert _wx(_edto(c, "27008KT 1SM BR BKN010")).status == Status.VALID
    assert _wx(_edto(c, "27008KT 3/4SM BR BKN010")).status == Status.INVALID


def test_cat2_rvr_minimum_cannot_use_converted_visibility():
    c = ils([ChartMinima("C", dh_ft=100, rvr_value="300", rvr_unit="M")], oma="CAT II")
    w = _wx(_edto(c, "27008KT 9999 SCT040"))
    # CAT II not usable (no LVO / crew) -> no planning minima; if it were usable, conversion is not allowed
    assert w.status == Status.UNKNOWN


def test_reported_rvr_takes_precedence():
    from dispatch_assistant.engine.checks import _effective_visibility
    from dispatch_assistant.engine.minima import MinimaOption
    opt = MinimaOption(400, 1350, "x", vis_kind="RVR", rvr_factor=1.5, vis_note="VIS x 1.5")
    u = []
    assert _effective_visibility(5000, 1000, opt, u)[0] == 1000  # reported RVR used, not 5000 x 1.5
    assert _effective_visibility(900, None, opt, u)[0] == 1350
    vis_opt = MinimaOption(400, 1350, "x", vis_kind="VIS")
    assert _effective_visibility(900, 2000, vis_opt, u)[0] == 900  # RVR is never used as a visibility
    no_conv = MinimaOption(400, 1350, "x", vis_kind="RVR", rvr_factor=None, vis_note="no conversion for CAT II")
    u = []
    assert _effective_visibility(900, None, no_conv, u)[0] is None and "no conversion" in u[0]


# ------------------------------------------------------------------ persistence

def test_repository_charts_roundtrip(tmp_path):
    from dispatch_assistant.data.database import Database
    from dispatch_assistant.data.repository import Repository
    repo = Repository(Database(tmp_path / "m.db"))
    with pytest.raises(ValueError):
        repo.save_chart(ils([ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M")]))  # airport missing
    repo.save_airport_header(AirportInfo("XEDA", "TEST FIELD (FICTIONAL)", country="Testland", ops_region="EUROPE",
                                         vis_unit_default="M", rvr_unit_default="M"))
    cid = repo.save_chart(ils([ChartMinima("C", dh_ft=200, rvr_value="550", rvr_unit="M"),
                               ChartMinima("D", dh_ft=200, rvr_value="550", rvr_unit="M")]))
    repo.save_chart(ApproachChart("XEDA", "26", "LOC", "NPA", minima=[ChartMinima("C", mdh_ft=400, rvr_value="1200",
                                                                                   rvr_unit="M")]))
    with pytest.raises(ValueError):  # invalid minima are rejected, nothing saved
        repo.save_chart(ApproachChart("XEDA", "08", "ILS", "CAT I", minima=[ChartMinima("C", dh_ft=200)]))
    a = repo.get_airport("XEDA")
    assert a.ops_region == "EUROPE" and len(a.charts) == 2
    assert {c.label for c in a.charts} == {"ILS RWY 27", "LOC RWY 26"}
    assert a.charts[0].verification_due
    repo.mark_chart_verified(cid, date(2026, 11, 16))
    a = repo.get_airport("XEDA")
    ch = next(c for c in a.charts if c.id == cid)
    assert ch.last_verified == date(2026, 11, 16) and not ch.verification_due
    # the legacy runway/minima editor (save_airport) must not delete the published minima
    a.runways = []
    repo.save_airport(a)
    assert len(repo.get_airport("XEDA").charts) == 2
    assert [x.icao for x in repo.chart_airports(region="EUROPE")] == ["XEDA"]
    assert repo.chart_airports(search="ZZZZ") == [] and repo.chart_airports(needs_verification=True)
    repo.delete_chart(cid)
    assert len(repo.get_airport("XEDA").charts) == 1
