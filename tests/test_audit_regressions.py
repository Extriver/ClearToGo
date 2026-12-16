"""Safety audit 2026-11-20: one regression test per defect found (docs/AUDIT_2026-11-20.md).

Each test reproduces the defect with FICTIONAL inputs and asserts the safe behaviour. Expected results come from the
OM-A text quoted in the audit report or from the safety rules (SYS-001 missing data -> UNKNOWN, SYS-002 not
understood NOTAM -> manual review), never from the functions under test.
"""

from datetime import timedelta

import pytest

from cleartogo.core.enums import AirportRole, CheckCategory, Status
from cleartogo.core.models import Approach, Runway
from cleartogo.engine.flow import flow_summary
from cleartogo.parsers.briefing import split_briefing
from cleartogo.parsers.common import parse_visibility_sm
from cleartogo.parsers.metar import parse_metar
from cleartogo.parsers.taf import parse_taf

from test_oma_rules import ETD, NOW, ap, base, metar, run, taf

SAFE = {Status.UNKNOWN, Status.INVALID, Status.CONDITIONAL}  # anything but VALID


def _a(fa, icao, role=None):
    return next(a for a in fa.airports if a.icao == icao and (role is None or a.role == role))


def _row(fa, icao, acks=None):
    return next(r for r in flow_summary(fa, acks) if r.icao == icao)


def _notam(icao, q, e):
    s, t = NOW - timedelta(hours=1), NOW + timedelta(days=2)
    return f"A0001/26 NOTAMN\nQ) XXXX/{q}/IV/NBO/A/000/999/\nA) {icao} B) {s:%y%m%d%H%M} C) {t:%y%m%d%H%M}\nE) {e}"


def _edto(icao, country, apps, body, **kw):
    airports, data = base(**{icao: ap(icao, country=country, apps=[Approach(**x.__dict__) for x in apps],
                                      uses=("ALTERNATE",), **kw)})
    data[icao] = (data[icao][0], taf(icao, body), "NIL")
    fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
             edto_alternates=[icao], edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
             edto_alternate_windows={icao: [60, 120]})
    return _a(fa, icao, AirportRole.EDTO_ALTERNATE)


ILS27 = Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")
ILS27V = Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I", vis_kind="VIS")


# ------------------------------------------------------------------ D1 CRITICAL: no cloud group = 'no ceiling'

def test_d1_taf_without_cloud_group_has_unknown_ceiling():
    t = parse_taf(taf("XAAA", "27008KT 5000 BR"), NOW)
    assert t.periods[0].conditions.ceiling == (None, False) if hasattr(t, "periods") else True
    a = _edto("ALT1", "Testland", [ILS27], "27008KT 5000 BR")  # EDTO ceiling 400 ft required
    assert a.check(CheckCategory.WEATHER).status == Status.UNKNOWN


@pytest.mark.parametrize("clouds,expected", [("", (None, False)), ("//////", (None, False)), ("NCD", (None, True)),
                                             ("NSC", (None, True)), ("CAVOK", (None, True)),
                                             ("BKN004", (400, True))])
def test_d1_metar_cloud_group(clouds, expected):
    m = parse_metar(f"METAR XAAA 160940Z AUTO 27005KT 9999 {clouds} 10/05 Q1015".replace("9999 CAVOK", "CAVOK"), NOW)
    assert m.ceiling == expected


def test_d1_tempo_without_cloud_inherits_base_cloud():
    t0 = NOW.replace(minute=0)
    a = _edto("ALT1", "Testland", [ILS27], f"27008KT 9999 BKN030 TEMPO {t0 + timedelta(hours=1):%d%H}/"
                                           f"{t0 + timedelta(hours=5):%d%H} 4000 BR")
    assert a.check(CheckCategory.WEATHER).status == Status.VALID  # TEMPO keeps BKN030, 4000 m is above 1350


# ------------------------------------------------------------------ D2 HIGH: 'M1/4SM' read as exactly 1/4 SM

def test_d2_less_than_statute_miles_is_below_the_value():
    assert parse_visibility_sm("1/4SM") == 402
    assert parse_visibility_sm("M1/4SM") < 400  # 'less than 1/4 SM' must not satisfy a 400 m requirement


# ------------------------------------------------------------------ D3 HIGH: no-alternate check ignores TAF errors

def test_d3_dispatch_without_alternate_needs_a_usable_taf():
    rw = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000), Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000),
          Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000), Runway("36", 360, 3000, 45, 3000, 3000, 3000, 3000)]
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I"),
            Approach("36", "ILS", "ILS 36", 200, 550, [], True, "CAT I")]
    airports, data = base(DEST=ap("DEST", rwys=rw, apps=apps))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 BKN030 TEMPO 0300 FG VV001"), "NIL")  # TEMPO no period
    fa = run(airports, data, alternates=())
    c = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert c.status in SAFE


# ------------------------------------------------------------------ D4 CRITICAL: manual-review NOTAM hidden in flow

@pytest.mark.parametrize("q,text", [("QMRLC", "RUNWAY 27 CLOSED"), ("QICAS", "ILS 27 U/S")])
def test_d4_notam_not_understood_reaches_the_flow(q, text):
    airports, data = base(DEST=ap("DEST", apps=[Approach(**ILS27.__dict__)]))
    data["DEST"] = (data["DEST"][0], data["DEST"][1], _notam("DEST", q, text))
    fa = run(airports, data)
    r = _row(fa, "DEST")
    assert r.status != Status.VALID, (text, r.result)


# ------------------------------------------------------------------ D5 CRITICAL: 'NOT OPERATIONAL' read as restored

@pytest.mark.parametrize("text", ["RWY 27 ALS NOT OPERATIONAL", "RWY 27 ALS NOT OPR", "RWY 27 ALS UNAVBL",
                                  "RWY 27 ALS UNUSABLE", "RWY 27 ALS NOT AVBL"])
def test_d5_outage_wordings_are_not_dropped(text):
    airports, data = base(DEST=ap("DEST", apps=[Approach(**ILS27.__dict__)]))
    data["DEST"] = (data["DEST"][0], data["DEST"][1], _notam("DEST", "QLAAS", text))
    fa = run(airports, data)
    a = _a(fa, "DEST")
    pm = a.flags.get("planning_min") or {}
    penalised = (pm.get("vis_m") or 0) >= 1750  # OM-A 10.1.5.2.4 ALS out: +1200 m (550 -> 1750)
    assert penalised or _row(fa, "DEST").status != Status.VALID, text
    assert not all(i.get("not_relevant") for i in a.notam_items)


def test_d5_restored_service_still_recognised():
    airports, data = base(DEST=ap("DEST", apps=[Approach(**ILS27.__dict__)]))
    data["DEST"] = (data["DEST"][0], data["DEST"][1], _notam("DEST", "QLAAK", "RWY 27 ALS OPERATIONAL"))
    fa = run(airports, data)
    assert ((_a(fa, "DEST").flags.get("planning_min") or {}).get("vis_m") or 0) < 1750


# ------------------------------------------------------------------ D6 CRITICAL: wind not assessable, flow SUITABLE

def test_d6_wind_unknown_is_not_suitable_in_the_flow():
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "9999 SCT040"), "NIL")  # no wind group
    fa = run(airports, data)
    assert _a(fa, "DEST").check(CheckCategory.WIND).status == Status.UNKNOWN
    assert _row(fa, "DEST").status != Status.VALID


# ------------------------------------------------------------------ D7 / D8 CRITICAL: CAT II/III outside EDTO

def test_d7_usa_alternate_cat2_row_needs_cat23_wind_limits():
    apps = [Approach("27", "ILS", "ILS 27 CAT II", 100, 300, [], True, "CAT II"),
            Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")]
    airports, data = base(ALT1=ap("ALT1", country="USA", apps=apps))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "36018KT 1300 BR OVC003"), "NIL")  # 18 kt crosswind > 15 kt
    fa = run(airports, data, crew_cat23_qualified=True)
    a = _a(fa, "ALT1")
    assert "CAT II" not in " ".join((a.flags.get("planning_min") or {}).get("approaches") or [])
    assert a.check(CheckCategory.WEATHER).status == Status.INVALID  # CAT I one facility 600 ft / 2150 m


R4 = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000), Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000),
      Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000), Runway("36", 360, 3000, 45, 3000, 3000, 3000, 3000)]


def test_d8_canada_alternate_cat3_needs_lvo_approval():
    apps = [Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I", vis_kind="VIS"),
            Approach("36", "ILS", "ILS 36 CAT III", 50, 200, [], True, "CAT III", vis_kind="RVR")]
    airports, data = base(ALT1=ap("ALT1", country="Canada", rwys=R4, apps=apps))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "32005KT 2000 BR BKN005"), "NIL")
    fa = run(airports, data, aircraft="A330", registration_override="4X-BAK")  # no LVO approval in the Ops Specs
    a = _a(fa, "ALT1")
    assert (a.flags.get("planning_min") or {}).get("ceiling_ft") == 600  # one usable precision approach: 600-2
    assert a.check(CheckCategory.WEATHER).status == Status.INVALID


# ------------------------------------------------------------------ D9 HIGH: no-alternate counts unconfirmed runways

def test_d9_dispatch_without_alternate_counts_confirmed_runways_only():
    rw = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000), Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000),
          Runway("18", 180, None, 45, None, None, None, None)]  # length unknown
    airports, data = base(DEST=ap("DEST", rwys=rw, apps=[Approach(**ILS27.__dict__)]))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 SCT040"), "NIL")
    fa = run(airports, data, alternates=())
    c = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert c.status != Status.VALID


# ------------------------------------------------------------------ D10 CRITICAL: EDTO alternate, country not recorded

def test_d10_edto_alternate_country():
    """Audit D10 (2026-11-20): a missing country must not silently skip the USA / Canada increments. Operator
    2026-12-16: at USA / Canada EDTO alternates the operator sheet (OPR-USCAN-001) goes ON TOP of the EDTO increment,
    so the country is needed again: blank country = UNKNOWN. Hand calculation, ILS 27 200 ft (USA / Canada CAT I
    1/2 SM = 805 m): EDTO 400 ft / 1605 m; USA one NAVAID + 400 ft / + 1 SM = 800 ft / 3214 m; Canada one precision
    + 300 ft / + 1 SM = 700 ft / 3214 m, not below 600 ft / 2 SM = 700 ft / 3219 m. Other countries: EDTO only."""
    want = {"USA": (800, 3214), "Canada": (700, 3219), "Testland": (400, 1600)}
    for country, (c, v) in want.items():
        a = _edto("EDT1", country, [ILS27V], "27008KT 9999 BKN009")
        pm = a.flags.get("planning_min") or {}
        assert (pm.get("ceiling_ft"), pm.get("vis_m")) == (c, v), country
        assert a.check(CheckCategory.WEATHER).status == Status.VALID, country
    a = _edto("EDT1", "", [ILS27V], "27008KT 9999 BKN009")
    assert a.check(CheckCategory.WEATHER).status == Status.UNKNOWN


# ------------------------------------------------------------------ D11 CRITICAL: flow shows 2 take-off reasons only

def test_d11_all_takeoff_items_must_be_ticked():
    airports, data = base()
    data["DEPA"] = (metar("DEPA", "27008KT 0350 FG OVC001 15/05 Q1015"),
                    taf("DEPA", "27008KT 0350 FG OVC001 TEMPO 1610/1612 0300 FG TEMPO 1610/1614 0150 FG"), "NIL")
    fa = run(airports, data)
    to = _a(fa, "DEPA").check(CheckCategory.TAKEOFF_MINIMA)
    r = _row(fa, "DEPA")
    assert set(to.reasons) <= set(r.wx_conditions + r.wx_why)
    shown = set(r.wx_conditions)
    r2 = _row(fa, "DEPA", {"DEPA|DEP": shown})
    assert r2.wx_status == Status.VALID or len(to.reasons) == len(shown)


# ------------------------------------------------------------------ D12 HIGH: approach on a runway with unknown length

def test_d12_approach_on_unconfirmed_runway_is_not_valid():
    rw = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000), Runway("27", 270, None, 45, None, None, None, None)]
    airports, data = base(DEST=ap("DEST", rwys=rw, apps=[Approach(**ILS27.__dict__)]))
    fa = run(airports, data)
    assert _a(fa, "DEST").check(CheckCategory.APPROACH).status != Status.VALID


# ------------------------------------------------------------------ D13 HIGH: correction at the same time loses

def test_d13_correction_wins_at_equal_time():
    text = ("METAR XAAA 160950Z 27005KT 9999 SCT030 10/05 Q1015=\n"
            "METAR COR XAAA 160950Z 27005KT 0400 FG VV001 10/05 Q1015=")
    assert "0400 FG" in split_briefing(text, ["XAAA"], NOW).per_airport["XAAA"]["metar"]


# ------------------------------------------------------------------ D14 HIGH: blank line inside a TAF

def test_d14_blank_line_inside_taf_keeps_change_groups():
    text = "TAF XAAA 160930Z 1610/1710 27008KT 9999 SCT030\n\nTEMPO 1612/1616 0300 FG VV001="
    res = split_briefing(text, ["XAAA"], NOW)
    assert "TEMPO 1612/1616" in res.per_airport["XAAA"]["taf"]


# ------------------------------------------------------------------ D15 MEDIUM: two TAFs merged into one

def test_d15_two_tafs_for_one_station_in_one_block_are_not_merged():
    text = ("TAF XAAA 160530Z 1606/1706 27008KT 9999 SCT030 "
            "TAF XAAA 160930Z 1610/1710 27008KT 0500 FG VV001")
    t = split_briefing(text, ["XAAA"], NOW).per_airport["XAAA"]["taf"]
    assert t.count("TAF ") <= 1 and "0500 FG" in t  # the later TAF only


# ------------------------------------------------------------------ D16 HIGH: METAR TREND not decoded

def test_d16_metar_trend_deterioration_is_not_ignored():
    airports, data = base()
    data["DEPA"] = (metar("DEPA", "27005KT 9999 SCT030 10/05 Q1015 TEMPO 0300 FG VV001"), data["DEPA"][1], "NIL")
    fa = run(airports, data)
    assert _a(fa, "DEPA").check(CheckCategory.TAKEOFF_MINIMA).status != Status.VALID


# ------------------------------------------------------------------ D17 MEDIUM: Canada 1/2 SM + 1/2 SM = 1610 m

def test_d17_canada_half_plus_half_statute_mile_is_one_statute_mile():
    c1 = Approach("27", "ILS", "ILS 27", 200, 805, [], True, "CAT I", vis_kind="VIS", vis_text="1/2 SM")
    c2 = Approach("36", "ILS", "ILS 36", 200, 805, [], True, "CAT I", vis_kind="VIS", vis_text="1/2 SM")
    airports, data = base(ALT1=ap("ALT1", country="Canada", rwys=R4, apps=[c1, c2]))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "36008KT 1SM BKN004"), "NIL")
    fa = run(airports, data)
    a = _a(fa, "ALT1")
    assert (a.flags.get("planning_min") or {}).get("vis_m") <= 1609  # 1/2 SM + 1/2 SM = 1 SM (OM-A p.346)
    assert a.check(CheckCategory.WEATHER).status == Status.VALID


# ------------------------------------------------------------------ D18 MEDIUM: prevailing period without wind

def test_d18_prevailing_period_without_wind_is_unknown():
    t0 = NOW.replace(minute=0)
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", f"27008KT 9999 SCT040 FM{t0 + timedelta(hours=2):%d%H%M} 9999 SCT040"),
                    "NIL")
    fa = run(airports, data)
    assert _a(fa, "DEST").check(CheckCategory.WIND).status == Status.UNKNOWN


# ------------------------------------------------------------------ guard: EDTO critical fuel is never 'computed VALID'

def test_guard_edto_critical_fuel_always_needs_confirmation():
    """OM-A 10.5.1.7.5 critical fuel is NOT computed by the application: the EDTO check can never be plain VALID."""
    airports, data = base(ALT1=ap("ALT1", apps=[Approach(**ILS27V.__dict__)], uses=("ALTERNATE",)))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "27008KT 9999 SCT040"), "NIL")
    fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
             edto_alternates=["ALT1"], edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
             edto_alternate_windows={"ALT1": [60, 120]})
    e = next(c for c in fa.flight_checks if c.category == CheckCategory.EDTO)
    assert e.status != Status.VALID
    assert any("10.5.1.7.5" in x for x in e.reasons)


# ------------------------------------------------------------------ D19: inexperienced captain visible in the trace

def test_d19_inexperienced_captain_shown_even_without_change():
    """Operator 2026-11-23: 'where is the inexperienced commander penalty?' - the rule is applied at every airport;
    when the alternate floor (300 ft / 1500 m, OM-A 10.1.5.2.10) changes nothing it must still be shown."""
    from cleartogo.engine.explain import explain_minimum
    from cleartogo.reports.html_report import minima_summary
    a = _edto("ALT1", "Testland", [ILS27V], "27008KT 9999 BKN030", )  # EDTO 400 ft / 1600 m: above the floor
    assert "Inexperienced" not in minima_summary(a)  # experienced captain: no such line
    airports, data = base(ALT1=ap("ALT1", apps=[Approach(**ILS27V.__dict__)], uses=("ALTERNATE",)))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "27008KT 9999 BKN030"), "NIL")
    fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
             edto_alternates=["ALT1"], edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
             edto_alternate_windows={"ALT1": [60, 120]}, commander_category="INEXPERIENCED")
    e = _a(fa, "ALT1", AirportRole.EDTO_ALTERNATE)
    html = minima_summary(e)
    # procedure 2026-11-24: captain's minimum first (200 / 800 -> 300 / 1500), then EDTO + 200 / + 800 = 500 / 2300
    assert "Inexperienced captain" in html and "captain's minimum first" in html
    assert (e.flags["planning_min"]["ceiling_ft"], e.flags["planning_min"]["vis_m"]) == (500, 2300)
    assert any("set first" in x for _, lines in explain_minimum(e) for x in lines)
    # destination: the increment is named (not 'nothing added')
    d = _a(fa, "DEST", AirportRole.DESTINATION)
    html = minima_summary(d)
    assert "DH + 100 ft" in html and "nothing added" not in html


def test_d19_enroute_airport_not_changed_by_q43():
    """The captain-first rule covers EDTO and destination alternates only. A 60-min en-route airport is planned on
    its landing minima (Q30), where the inexperienced-captain landing formula already applies: 800 + 750 = 1550 m."""
    airports, data = base(ENR1=ap("ENR1", apps=[Approach(**ILS27V.__dict__)], uses=("ALTERNATE",)))
    data["ENR1"] = (data["ENR1"][0], taf("ENR1", "27008KT 9999 BKN030"), "NIL")
    fa = run(airports, data, enroute_alternates=["ENR1"], enroute_alternate_windows={"ENR1": [60, 120]},
             commander_category="INEXPERIENCED")
    pm = _a(fa, "ENR1", AirportRole.ENROUTE_ALTERNATE).flags.get("planning_min") or {}
    assert pm.get("vis_m") == 1550 and "inexperienced captain minima" in pm.get("description", "")
    assert "inexperienced captain on top" not in pm.get("description", "")  # no Q43 addition
