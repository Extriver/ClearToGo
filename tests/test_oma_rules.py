"""Tests for the OM-A Rev 41 rules (DRAFT transcription).

Scenarios use fictional airports; values asserted are the OM-A values.
"""

from datetime import datetime, timedelta, timezone

import pytest

from cleartogo.core.enums import AirportRole, CheckCategory, Status
from cleartogo.core.models import AircraftType, AirportDataInput, AirportInfo, Approach, Flight, Runway
from cleartogo.data.demo import demo_aircraft, oma_aircraft
from cleartogo.engine import assess_flight
from cleartogo.engine.checks import classify_temporary
from cleartogo.parsers.taf import parse_taf
from cleartogo.rules import Rule, RuleSet, default_rules

UTC = timezone.utc
NOW = datetime(2026, 11, 16, 10, 0, tzinfo=UTC)
ETD = NOW + timedelta(minutes=60)
ETA = ETD + timedelta(hours=3)
AC = {a.code: a for a in demo_aircraft() + oma_aircraft()}


APPROVED = {"A320": {"list": "TEST LIST", "rows": [1], "markings": [], "issues": [], "needs_review": False},
            "A330": {"list": "TEST LIST", "rows": [1], "markings": [], "issues": [], "needs_review": False}}


def _full(apps):
    """Test approaches are fictional: give them a full facility class and RVR kind unless a test sets them, so
    tests of other rules are not affected by the OM-A lowest-minima floors (tested separately)."""
    for a in apps or []:
        a.approach_lighting = a.approach_lighting or "FULL"
        a.vis_kind = a.vis_kind or "RVR"
    return apps


def ap(icao, country="Testland", rff=9, rwys=None, apps=None, cat="A", uses=("DESTINATION", "ALTERNATE"),
       approvals=None, **kw):
    if apps is not None:
        _full(apps)
    return AirportInfo(
        icao=icao, name=f"TEST {icao} (FICTIONAL)", country=country, operating_hours="H24", rff_category=rff,
        oma_category=cat, authorized_uses=list(uses), elevation_ft=100,
        type_approvals=dict(APPROVED if approvals is None else approvals), approval_lists_loaded=["A320", "A330"],
        runways=rwys if rwys is not None else [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM"),
                                                Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM")],
        approaches=apps if apps is not None else _full([Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I"),
                                                        Approach("27", "RNP", "RNP 27", 400, 1200, [], False, "NPA")]),
        **kw)


def taf(icao, body, start=NOW):
    v0 = start.replace(minute=0)
    v1 = v0 + timedelta(hours=24)
    return f"TAF {icao} {v0 - timedelta(minutes=30):%d%H%M}Z {v0:%d%H}/{v1:%d%H} {body}"


def metar(icao, body):
    return f"METAR {icao} {NOW - timedelta(minutes=20):%d%H%M}Z {body}"


GOOD = "27008KT 9999 SCT040"


def rules_for_tests(manager=False):
    """Default rules; the duty-manager alert (OPR-MGR-001, procedure 2026-11-24) is left out unless asked for - these
    tests check minima arithmetic at the exact boundary, where the alert would add a 'to check' item."""
    return RuleSet([r for r in default_rules() if manager or r.rule_id != "OPR-MGR-001"])


def run(airports, data, aircraft="A320", alternates=("ALT1",), registration_override=None, manager=False, **fk):
    fk.setdefault("commander_category", "EXPERIENCED")
    reg = registration_override or ("4X-ABF" if aircraft == "A320" else "4X-ABF")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", list(alternates), registration=reg, aircraft_type=aircraft,
                etd=ETD, eta=ETA, alternate_times_min={a: 30 for a in alternates}, **fk)
    ac = AC[aircraft]
    if ac.max_tailwind_kt is None:  # base tailwind limit not in the OM-A - use a test value
        ac = AircraftType(**{**ac.__dict__, "max_tailwind_kt": 10})
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=NOW) for k, (m, t, n) in data.items()}
    lookup = {a.icao: a for a in airports}
    return assess_flight(fl, lookup.get, ac, inputs, rules_for_tests(manager), now=NOW)


def chk(fa, icao, cat, role=None):
    a = next(a for a in fa.airports if a.icao == icao and (role is None or a.role == role))
    return a.check(cat)


def base(**over):
    airports = {"DEPA": ap("DEPA"), "DEST": ap("DEST"), "ALT1": ap("ALT1")}
    airports.update(over)
    data = {k: (metar(k, GOOD + " 15/05 Q1015"), taf(k, GOOD), "NIL") for k in airports}
    return list(airports.values()), data


# ------------------------------------------------------------------ RFF (10.1.4.2 / 10.1.4.2.1)

@pytest.mark.parametrize("aircraft,role_icao,rff,notam_cat,hours,expected", [
    ("A320", "DEST", 6, None, None, Status.VALID),          # equal to aircraft cat 6
    ("A320", "DEST", 5, None, None, Status.CONDITIONAL),    # one below (remission) - coordination
    ("A320", "DEST", 4, None, None, Status.INVALID),        # two below, permanent
    ("A320", "DEST", 6, 4, 48, Status.CONDITIONAL),         # temporary downgrade <= 72 h, two below
    ("A320", "DEST", 6, 4, 100, Status.INVALID),            # downgrade > 72 h -> one-below rule only
    ("A320", "ALT1", 4, None, None, Status.CONDITIONAL),    # alternate: two below, not lower than 4
    ("A330", "ALT1", 5, None, None, Status.INVALID),        # A330 cat 8: alternate min 6
    ("A330", "DEST", 7, None, None, Status.CONDITIONAL),
    ("A320", "ALT1", 3, None, None, Status.INVALID),        # never below Cat 4
])
def test_rff_table(aircraft, role_icao, rff, notam_cat, hours, expected):
    airports, data = base(**{role_icao: ap(role_icao, rff=rff)})
    if notam_cat is not None:
        s, e = NOW - timedelta(hours=1), NOW - timedelta(hours=1) + timedelta(hours=hours)
        data[role_icao] = (data[role_icao][0], data[role_icao][1],
                           f"A0001/26 NOTAMN\nQ) XXXX/QFFCH/IV/NBO/A/000/999/\nA) {role_icao} B) {s:%y%m%d%H%M} "
                           f"C) {e:%y%m%d%H%M}\nE) RFF CAT {notam_cat}")
    fa = run(airports, data, aircraft)
    assert chk(fa, role_icao, CheckCategory.RFF).status == expected


# ------------------------------------------------------------------ TAF application (10.1.7.4)

def test_classify_temporary():
    t = parse_taf("TAF ZZZZ 160930Z 1610/1710 27010KT 9999 SCT040 TEMPO 1612/1614 2000 TSRA BKN008CB "
                  "TEMPO 1614/1616 2000 BR BKN003", NOW)
    g1, g2 = t.groups[1].conditions, t.groups[2].conditions
    assert classify_temporary(g1, {"SH", "TS"})[0] == "transient"
    assert classify_temporary(g2, {"SH", "TS"})[0] == "persistent"


def _tempo_case(icao, group):
    airports, data = base()
    data[icao] = (data[icao][0], taf(icao, f"{GOOD} {group}"), "NIL")
    return run(airports, data)


def tempo_group(start, end, body):
    return f"TEMPO {start:%d%H}/{end:%d%H} {body}"


def test_transient_tempo_not_applicable_at_destination():
    g = tempo_group(ETA - timedelta(hours=1), ETA + timedelta(hours=2), "1500 TSRA BKN005CB")
    fa = _tempo_case("DEST", g)
    assert chk(fa, "DEST", CheckCategory.WEATHER).status == Status.VALID


TWO_RWY_ILS = dict(
    rwys=[Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL"),
          Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL"),
          Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL"),
          Runway("36", 360, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL")],
    apps=[Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I"),
          Approach("36", "ILS", "ILS 36", 200, 550, [], True, "CAT I"),
          Approach("27", "LOC", "ILS 27 (G/S OUT)", 400, 1200, [], False, "NPA")])


def test_persistent_tempo_destination_note1_checked():
    # below the best destination option (ILS CAT I: RVR 550 m, no ceiling requirement outside USA/Canada)
    g = tempo_group(ETA - timedelta(hours=1), ETA + timedelta(hours=2), "0300 FG VV001")  # 300 x 1.5 < 550
    # filed alternate with ONE physical runway -> note 1(b) not met -> deterioration applies
    w = chk(_tempo_case("DEST", g), "DEST", CheckCategory.WEATHER)
    assert w.status == Status.INVALID and any("note 1(b) NOT MET" in r for r in w.reasons)
    # alternate with two separate runways, each with an ILS -> (b) met, (a) fuel still to confirm
    airports, data = base(ALT1=ap("ALT1", **TWO_RWY_ILS))
    data["DEST"] = (data["DEST"][0], taf("DEST", f"{GOOD} {g}"), "NIL")
    w = chk(run(airports, data), "DEST", CheckCategory.WEATHER)
    assert w.status == Status.CONDITIONAL
    assert any("note 1(b) MET" in r and "30 min" in r for r in w.reasons)
    # ILS 36 unserviceable by NOTAM -> only one runway with a precision approach -> not met
    data["ALT1"] = (data["ALT1"][0], data["ALT1"][1],
                    f"A0009/26 NOTAMN\nQ) XXXX/QICAS/IV/NBO/A/000/999/\nA) ALT1 B) {NOW - timedelta(hours=1):%y%m%d%H%M} "
                    f"C) {NOW + timedelta(days=2):%y%m%d%H%M}\nE) ILS RWY 36 U/S")
    w = chk(run(airports, data), "DEST", CheckCategory.WEATHER)
    assert w.status == Status.INVALID


def test_note1_not_applied_for_transient_tempo():
    g = tempo_group(ETA - timedelta(hours=1), ETA + timedelta(hours=2), "0400 TSRA BKN005CB")
    w = chk(_tempo_case("DEST", g), "DEST", CheckCategory.WEATHER)
    assert not any("note 1" in r for r in w.reasons)


def test_persistent_tempo_alternate_applicable():
    t_alt = ETA + timedelta(minutes=30)
    g = tempo_group(t_alt - timedelta(hours=1), t_alt + timedelta(hours=2), "0800 FG BKN002")
    fa = _tempo_case("ALT1", g)
    assert chk(fa, "ALT1", CheckCategory.WEATHER).status == Status.INVALID


def test_prob_tempo_alternate_may_be_disregarded():
    t_alt = ETA + timedelta(minutes=30)
    g = f"PROB30 TEMPO {t_alt - timedelta(hours=1):%d%H}/{t_alt + timedelta(hours=2):%d%H} 0800 FG BKN002"
    fa = _tempo_case("ALT1", g)
    w = chk(fa, "ALT1", CheckCategory.WEATHER)
    assert w.status == Status.CONDITIONAL and any("dual approval" in r for r in w.reasons)


def test_destination_assessed_at_eta_only():
    # prevailing fog only from ETA+2h -> destination (at ETA) OK
    fm = ETA + timedelta(hours=2)
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", f"{GOOD} FM{fm:%d%H}00 27005KT 0500 FG VV001"), "NIL")
    fa = run(airports, data)
    assert chk(fa, "DEST", CheckCategory.WEATHER).status == Status.VALID


# ------------------------------------------------------------------ alternate planning minima (10.1.5.4)

def _alt_min_case(apps, vis, ceil, region_country="Testland"):
    airports, data = base(ALT1=ap("ALT1", country=region_country, apps=apps))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", f"27008KT {vis:04d} BKN{ceil // 100:03d}"), "NIL")
    return chk(run(airports, data), "ALT1", CheckCategory.WEATHER)


def test_caai_npa_row():
    apps = [Approach("27", "RNP", "RNP 27", 400, 1200, [], False, "NPA", lighting_class="NONE")]
    # required: ceiling 600 ft, RVR 2200 m (lighting 'none' -> factor 1.0, so the TAF value is compared as is)
    assert _alt_min_case(apps, 2200, 600).status == Status.VALID
    assert _alt_min_case(apps, 2100, 600).status == Status.INVALID
    assert _alt_min_case(apps, 2200, 500).status == Status.INVALID


def test_caai_cat1_row_uses_npa_minima_of_same_runway():
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I"),
            Approach("27", "VOR", "VOR 27", 500, 1600, [], False, "NPA")]
    # CAT I row: NPA RVR 1600 m, ceiling >= MDH 500 ft (better than NPA row 700 ft / 2600 m)
    w = _alt_min_case(apps, 1600, 500)
    assert w.status == Status.VALID
    assert any("CAT I" in d and "non-precision RVR 1600" in d for d in w.details)


def test_step_down_has_its_own_calculation_line():
    """Operator 2026-12-24 (LCLK screenshot): the step-down was hidden when the inexperienced captain's minimum applied
    ('no addition'). It is shown as its own line: CAT I -> the non-precision minima of the same runway."""
    import re
    from cleartogo.reports.html_report import minima_rows
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I"),
            Approach("27", "VOR", "VOR 27", 500, 1600, [], False, "NPA")]
    airports, data = base(ALT1=ap("ALT1", country="Testland", apps=apps))
    for cat in ("EXPERIENCED", "INEXPERIENCED"):
        fa = run(airports, data, commander_category=cat)
        a = next(x for x in fa.airports if x.icao == "ALT1")
        rows = [[re.sub(r"<[^>]+>|&nbsp;", "", str(c)) for c in r] for r in minima_rows(a)[2]]
        step = next(r for r in rows if "Step-down" in r[0])
        assert step[1:3] == ["500 ft", "1600 m"] and "stepped down from ILS 27 (CAT I) to VOR 27 (non-precision)" in step[3], rows
        assert "no addition" not in rows[-1][3] and "step-down" in rows[-1][3], rows
        if cat == "INEXPERIENCED":
            names = [r[0].split(". ", 1)[1] for r in rows]
            assert names.index("Step-down (alternate table)") < names.index("Inexperienced captain"), rows


def test_usa_alternate_shows_penalty_row_not_step_down():
    """Operator 2026-12-26: USA and Canada do not use the step-down - only the penalty rows. Two ILS to different
    runways at a USA alternate = '2 NAVAIDs, higher minima', never shown as a step-down."""
    import re
    from cleartogo.reports.html_report import minima_rows
    apps = [Approach("09", "ILS", "ILS 09", 200, 800, [], True, "CAT I"),
            Approach("27", "ILS", "ILS 27", 250, 1200, [], True, "CAT I")]
    airports, data = base(ALT1=ap("ALT1", country="United States", apps=apps))
    fa = run(airports, data, vref_kt=135)
    a = next(x for x in fa.airports if x.icao == "ALT1")
    mr = minima_rows(a)
    rows = [[re.sub(r"<[^>]+>|&nbsp;", "", str(c)) for c in r] for r in mr[2]]
    assert not any("Step-down" in r[0] for r in rows), rows
    assert "step-down" not in rows[-1][3] and "2 NAVAIDs" in rows[-1][3], rows


def test_caai_cat1_without_npa_is_unknown():
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")]
    w = _alt_min_case(apps, 9999, 5000)
    assert w.status == Status.UNKNOWN
    assert any("non-precision" in r for r in w.reasons)


def test_alternate_minima_not_authorised_excluded():
    apps = [Approach("27", "RNP", "RNP 27", 400, 1200, [], False, "NPA", alternate_minima_authorized=False)]
    assert _alt_min_case(apps, 9999, 5000).status == Status.UNKNOWN


def test_circling_policy():
    apps = [Approach("27", "VOR", "VOR-A circling", 700, 2400, [], False, "CIRCLING", lighting_class="NONE")]
    # MDH raised to 1000 ft -> ceiling 1500 ft, visibility 5000 m
    assert _alt_min_case(apps, 5000, 1500).status == Status.VALID
    assert _alt_min_case(apps, 4900, 1500).status == Status.INVALID
    assert _alt_min_case(apps, 5000, 1400).status == Status.INVALID


def test_usa_alternate_table():
    apps = [Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I"),
            Approach("09", "RNP", "RNP 09", 400, 1600, [], False, "NPA")]
    # USA / Canada sheet (OPR-USCAN-001): ILS 27 CAT I lowest 1/2 SM = 805 m.
    # two facilities, different runways: max(200,400)+200 = 600 ft, max(805,1600)+805 (1/2 SM) = 2405 m
    # one facility (ILS 27): 200+400 = 600 ft / 805+1609 = 2414 m -> the lower is 600 ft / 2405 m
    assert _alt_min_case(apps, 2405, 600, "USA").status == Status.VALID
    assert _alt_min_case(apps, 2400, 600, "USA").status == Status.INVALID


def test_canada_one_precision():
    apps = [Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I")]
    # one precision: max(600, 200+300)=600 ft; max(3219, 800+1609)=3219 m
    assert _alt_min_case(apps, 3300, 600, "Canada").status == Status.VALID
    assert _alt_min_case(apps, 3000, 600, "Canada").status == Status.INVALID


# ------------------------------------------------------------------ inexperienced captain (10.1.5.2.10)

def test_inexperienced_captain_destination_minima_and_crosswind():
    apps = [Approach("27", "RNP", "RNP 27", 400, 1200, [], False, "NPA")]
    airports, data = base(DEST=ap("DEST", apps=apps))
    # NPA 400/1200 -> inexperienced 500 ft / 1950 m
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 1900 BKN010"), "NIL")
    fa = run(airports, data, commander_category="INEXPERIENCED")
    assert chk(fa, "DEST", CheckCategory.WEATHER).status == Status.INVALID
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 2000 BKN010"), "NIL")
    assert chk(run(airports, data, commander_category="INEXPERIENCED"), "DEST",
               CheckCategory.WEATHER).status == Status.VALID
    # crosswind 27 kt on RWY 27/09 from 360: within A320 38 kt but above inexperienced 25 kt
    data["DEST"] = (data["DEST"][0], taf("DEST", "36027KT 9999 SCT040"), "NIL")
    assert chk(run(airports, data), "DEST", CheckCategory.WIND).status == Status.VALID
    assert chk(run(airports, data, commander_category="INEXPERIENCED"), "DEST",
               CheckCategory.WIND).status == Status.INVALID


# ------------------------------------------------------------------ crosswind table (10.3.18.3.4.4)

def test_a330_landing_vs_takeoff_crosswind():
    airports, data = base()
    # 40 kt crosswind: A330 landing limit 45 (destination OK), take-off limit 32 (departure exceeded)
    data["DEPA"] = (metar("DEPA", "36040KT 9999 SCT040 15/05 Q1015"), taf("DEPA", "36040KT 9999 SCT040"), "NIL")
    data["DEST"] = (data["DEST"][0], taf("DEST", "36040KT 9999 SCT040"), "NIL")
    fa = run(airports, data, aircraft="A330")
    assert chk(fa, "DEST", CheckCategory.WIND).status == Status.VALID
    assert chk(fa, "DEPA", CheckCategory.WIND).status == Status.INVALID


def _wind_reasons(fa, icao="DEST"):
    return " ".join(chk(fa, icao, CheckCategory.WIND).reasons)


def test_fo_crosswind_column_is_advice_only():
    # 10.3.18.3.4.4 F/O column: A320 dry 25 kt. 27 kt crosswind: captain OK (38), F/O may not be PF
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "36027KT 9999 SCT040"), "NIL")
    fa = run(airports, data)
    assert chk(fa, "DEST", CheckCategory.WIND).status == Status.VALID
    assert "F/O crosswind limit exceeded on RWY 09 (XW 27 kt > F/O 25 kt, RWYCC 6)" in _wind_reasons(fa)
    assert "remark 3" in _wind_reasons(fa)
    data["DEST"] = (data["DEST"][0], taf("DEST", "36024KT 9999 SCT040"), "NIL")
    assert "F/O crosswind" not in _wind_reasons(run(airports, data))


def test_fo_not_authorised_below_rwycc_4():
    # A330 F/O: RWYCC 3 not authorised; a reported RWYCC 3 with a light crosswind -> F/O note, captain 20 kt OK
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "36010KT 9999 SCT040"), "NIL")
    fa = run(airports, data, aircraft="A330", runway_conditions={"DEST": {"27": "3/3/3"}})
    assert chk(fa, "DEST", CheckCategory.WIND).status != Status.INVALID
    assert "F/O not authorised at RWYCC 3" in _wind_reasons(fa)


def test_a330_rwycc_0_not_authorised():
    # Q55 (operator 2026-12-22): the A330 table has no RWYCC 0 row -> not authorised, as for the A320
    airports, data = base()
    fa = run(airports, data, aircraft="A330", runway_conditions={"DEST": {"27": "0/0/0"}})
    w = chk(fa, "DEST", CheckCategory.WIND)
    assert w.status == Status.INVALID
    assert any("operation not authorised at RWYCC 0" in d for d in w.details)


def test_fo_not_pf_with_gusts_or_windshear():
    # remark 6: F/O not PF whenever windshear or a gust above 10 kt is expected (advice; status unchanged)
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "27010G22KT 9999 SCT040"), "NIL")
    fa = run(airports, data)
    assert chk(fa, "DEST", CheckCategory.WIND).status == Status.VALID
    assert "Gust 22 kt" in _wind_reasons(fa) and "remark 6" in _wind_reasons(fa)
    data["DEST"] = (data["DEST"][0], taf("DEST", "27010KT 9999 SCT040 WS020/27045KT"), "NIL")
    assert "Windshear WS020/27045KT expected" in _wind_reasons(run(airports, data))
    data["DEST"] = (data["DEST"][0], taf("DEST", GOOD), "NIL")
    assert "remark 6" not in _wind_reasons(run(airports, data))


def test_inexperienced_cap_uses_the_lower_of_both_om_a_values(monkeypatch):
    # 10.3.18.3.4.4 remark 4 and 10.1.5.2.10 both give 25 kt; an airline value of 20 in the table rule wins
    import copy
    rules = []
    for r in rules_for_tests():
        if r.rule_id == "OMA-10.3.18.3.4.4-01":
            r = copy.deepcopy(r)
            r.parameters["inexperienced_captain_max_kt"] = 20
        rules.append(r)
    monkeypatch.setitem(globals(), "rules_for_tests", lambda manager=False: RuleSet(rules))
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "36022KT 9999 SCT040"), "NIL")
    assert chk(run(airports, data), "DEST", CheckCategory.WIND).status == Status.VALID
    fa = run(airports, data, commander_category="INEXPERIENCED")
    w = chk(fa, "DEST", CheckCategory.WIND)
    assert w.status == Status.INVALID
    assert any("inexperienced captain max 20 kt (OM-A 10.1.5.2.10 / 10.3.18.3.4.4 remark 4)" in d for d in w.details)
    assert any("crosswind limited to 20 kt" in x for x in chk(fa, "DEST", CheckCategory.COMMANDER).reasons)


def test_tailwind_not_configured_is_unknown():
    airports, data = base()
    rules = [r for r in default_rules() if not r.rule_id.startswith("FCOM-")]  # simulate no FCOM data
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", ["ALT1"], aircraft_type="A330", etd=ETD, eta=ETA,
                commander_category="EXPERIENCED", alternate_times_min={"ALT1": 30})
    inputs = {k: AirportDataInput(k, m, t, n, entered_at=NOW) for k, (m, t, n) in data.items()}
    fa = assess_flight(fl, {a.icao: a for a in airports}.get, AC["A330"], inputs, RuleSet(rules), now=NOW)
    w = next(a for a in fa.airports if a.icao == "DEST").check(CheckCategory.WIND)
    assert w.status == Status.UNKNOWN and any("OMA-10.3.18.3.4.4-02" in m for m in w.missing_info)


@pytest.mark.parametrize("reg,dep_tw,expect_dep,dest_tw,expect_dest", [
    ("4X-ABX", 14, Status.VALID, 14, Status.VALID),      # MSN 02934: T/O 15, LDG 15
    ("4X-ABW", 14, Status.INVALID, 14, Status.INVALID),  # MSN 02587: T/O 10, LDG 10
    ("4X-ABF", 14, Status.VALID, 14, Status.INVALID),    # MSN 04354: T/O 15, LDG 10
    ("", 9, Status.VALID, 9, Status.VALID),              # unknown reg -> fleet minimum 10 kt
    ("", 12, Status.INVALID, 12, Status.INVALID),
])
def test_a320_fcom_tailwind_per_registration(reg, dep_tw, expect_dep, dest_tw, expect_dest):
    one_rwy = [Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM")]
    airports, data = base(DEPA=ap("DEPA", rwys=one_rwy, apps=[Approach("27", "ILS", "ILS 27", 200, 550, [], True,
                                                                        "CAT I")]),
                          DEST=ap("DEST", rwys=one_rwy))
    data["DEPA"] = (metar("DEPA", f"090{dep_tw:02d}KT 9999 SCT040 15/05 Q1015"), taf("DEPA", f"090{dep_tw:02d}KT 9999 SCT040"),
                    "NIL")
    data["DEST"] = (data["DEST"][0], taf("DEST", f"090{dest_tw:02d}KT 9999 SCT040"), "NIL")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", ["ALT1"], registration=reg, aircraft_type="A320", etd=ETD,
                eta=ETA, commander_category="EXPERIENCED", alternate_times_min={"ALT1": 30})
    inputs = {k: AirportDataInput(k, m, t, n, entered_at=NOW) for k, (m, t, n) in data.items()}
    fa = assess_flight(fl, {a.icao: a for a in airports}.get, AC["A320"], inputs, rules_for_tests(), now=NOW)
    assert next(a for a in fa.airports if a.icao == "DEPA").check(CheckCategory.WIND).status == expect_dep
    assert next(a for a in fa.airports if a.icao == "DEST").check(CheckCategory.WIND).status == expect_dest


@pytest.mark.parametrize("wind,expected", [
    ("18030KT", Status.VALID),    # XW 30, TW 0 -> envelope 32
    ("16520KT", Status.VALID),    # XW 19.3, TW 5.2 -> envelope 26.3
    ("16527KT", Status.INVALID),  # XW 26.1, TW 7.0 -> envelope 24.3
    ("09009KT", Status.VALID),    # TW 9 <= 10
    ("09011KT", Status.INVALID),  # TW 11 > 10
])
def test_a330_fcom_takeoff_envelope_and_tailwind(wind, expected):
    one_rwy = [Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM")]
    airports, data = base(DEPA=ap("DEPA", rwys=one_rwy, apps=[Approach("27", "ILS", "ILS 27", 200, 550, [], True,
                                                                        "CAT I")]))
    data["DEPA"] = (metar("DEPA", f"{wind} 9999 SCT040 15/05 Q1015"), taf("DEPA", f"{wind} 9999 SCT040"), "NIL")
    fa = run(airports, data, aircraft="A330", registration_override="4X-BAK")
    assert chk(fa, "DEPA", CheckCategory.WIND).status == expected


def test_envelope_function():
    from cleartogo.engine.checks import _envelope_xw
    env = {"crosswind_no_tailwind_kt": 32, "crosswind_at_max_tailwind_kt": 21, "max_tailwind_kt": 10}
    assert _envelope_xw(env, 0) == 32 and _envelope_xw(env, 10) == 21 and round(_envelope_xw(env, 5), 1) == 26.5
    assert _envelope_xw(env, 11) < 0


def test_tailwind_entered_in_rule_and_short_runway_reduction():
    from cleartogo.rules import RuleSet
    rules = default_rules()
    tw_rule = next(r for r in rules if r.rule_id == "OMA-10.3.18.3.4.4-02")
    tw_rule.parameters["A320"] = 10  # value entered by the operator (test value)
    short = [Runway("09", 90, 1900, 45, 1900, 1900, 1900, 1900, "", "HIRL CL RCLM"),
             Runway("27", 270, 1900, 45, 1900, 1900, 1900, 1900, "", "HIRL CL RCLM")]
    airports, data = base(DEST=ap("DEST", rwys=short))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 SCT040"), "NIL")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", ["ALT1"], aircraft_type="A320", etd=ETD, eta=ETA,
                commander_category="EXPERIENCED", alternate_times_min={"ALT1": 30})
    inputs = {k: AirportDataInput(k, m, t, n, entered_at=NOW) for k, (m, t, n) in data.items()}
    lookup = {a.icao: a for a in airports}.get
    # 270/08: RWY 27 headwind; RWY 09 tailwind 8 kt > 10-5 = 5 kt -> only RWY 27 OK
    fa = assess_flight(fl, lookup, AC["A320"], inputs, RuleSet(rules), now=NOW)
    w = next(a for a in fa.airports if a.icao == "DEST").check(CheckCategory.WIND)
    assert w.status in (Status.VALID, Status.CONDITIONAL)
    assert any("RWY 09" in d and "EXCEEDED" in d for d in w.details)
    assert any("short runway" in d for d in w.details)


def test_narrow_runway_crosswind_and_a330_min_width():
    narrow = [Runway("09", 90, 3000, 40, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM"),
              Runway("27", 270, 3000, 40, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM")]
    airports, data = base(DEST=ap("DEST", rwys=narrow))
    data["DEST"] = (data["DEST"][0], taf("DEST", "36020KT 9999 SCT040"), "NIL")  # 20 kt crosswind
    assert chk(run(airports, data), "DEST", CheckCategory.WIND).status == Status.INVALID  # untrained: 15 kt
    assert chk(run(airports, data, captain_narrow_runway_trained=True), "DEST",
               CheckCategory.WIND).status == Status.VALID  # trained, dry: 25 kt
    fa = run(airports, data, aircraft="A330")
    assert chk(fa, "DEST", CheckCategory.RUNWAY).status == Status.INVALID  # A330 minimum width 45 m


def test_company_max_windspeed():
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "27050G70KT 9999 SCT040"), "NIL")
    w = chk(run(airports, data), "DEST", CheckCategory.WIND)
    assert w.status == Status.INVALID and any("65 kt" in r for r in w.reasons)


def test_a330_has_no_cat23_credit():
    apps = [Approach("27", "ILS", "ILS 27 CAT I", 200, 550, [], True, "CAT I", lighting_class="NONE"),
            Approach("27", "ILS", "ILS 27 CAT II", 100, 300, [], True, "CAT II", vis_kind="VIS")]
    # (CAT II minimum given as visibility here: an RVR minimum cannot be checked against a TAF - no conversion
    # for CAT II/III, OM-A 10.1.5.2.8 - which is tested in test_approach_minima.py)
    airports, data = base(DEST=ap("DEST", apps=apps))
    data["DEST"] = (data["DEST"][0], taf("DEST", "27005KT 0400 FG VV001"), "NIL")
    # A320 with qualified crew: CAT II (300 m) usable -> VALID
    assert chk(run(airports, data, crew_cat23_qualified=True), "DEST", CheckCategory.WEATHER).status == Status.VALID
    # A330: no LVO approval in Ops Specs -> CAT I 550 m -> INVALID
    w = chk(run(airports, data, aircraft="A330", crew_cat23_qualified=True, registration_override="4X-BAK"),
            "DEST", CheckCategory.WEATHER)
    assert w.status == Status.INVALID
    assert any("Operations Specifications" in d for d in w.details + w.reasons)
    # CAT II wind limit: tailwind 12 kt > 10 kt -> CAT II not usable even for A320
    data["DEST"] = (data["DEST"][0], taf("DEST", "09012KT 0400 FG VV001"), "NIL")
    w = chk(run(airports, data, crew_cat23_qualified=True), "DEST", CheckCategory.WEATHER)
    assert w.status != Status.VALID


# ------------------------------------------------------------------ EDTO (10.5)

def _edto_run(reg="4X-ABI", aircraft="A320", div=110, edto_taf=GOOD, windows=True, apps=None):
    airports, data = base(EDT1=ap("EDT1", apps=apps, uses=("ALTERNATE",)))
    data["EDT1"] = (data["EDT1"][0], taf("EDT1", edto_taf), "NIL")
    eep = ETD + timedelta(minutes=60) if windows else None
    exp = ETD + timedelta(minutes=120) if windows else None
    win = {"EDT1": [60, 120]} if windows else {}  # earliest / latest ETA, minutes after ETD (from the CFP)
    return run(airports, data, aircraft=aircraft, registration_override=reg, edto=True,
               edto_diversion_time_min=div, edto_alternates=["EDT1"], edto_eep=eep, edto_exp=exp,
               edto_alternate_windows=win)


def _edto_check(fa):
    return next(c for c in fa.flight_checks if c.category == CheckCategory.EDTO)


def test_edto_approved_aircraft_conditional_checklist():
    fa = _edto_run()
    e = _edto_check(fa)
    assert e.status == Status.CONDITIONAL  # fuel / maintenance checklist always to be confirmed
    assert any("833 NM" in d for d in e.details)
    assert chk(fa, "EDT1", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE).status == Status.VALID
    assert e.reasons[0].startswith("GO for EDTO")


def test_edto_not_approved_registration():
    e = _edto_check(_edto_run(reg="4X-ABF"))
    assert e.status == Status.INVALID  # A320 without EDTO approval
    assert e.reasons[0].startswith("NO-GO for EDTO")  # alternate fine, but the aircraft is not approved


def test_edto_diversion_time_exceeds_approval():
    assert _edto_check(_edto_run(reg="4X-ABS", div=150)).status == Status.INVALID  # 120 min aircraft


def test_edto_180_min_registrations():
    """Operator statement 2026-12-06 (OPR-EDTO180-001): 4X-ABI, 4X-BAK, 4X-BAL approved for EDTO 180 min (OM-A not
    yet updated); every other aircraft keeps 120 min."""
    from cleartogo.engine.edto_approval import (approved_180, diversion_distance, edto_minutes_options,
                                                         max_diversion_min)
    rules = RuleSet(default_rules())
    assert all(approved_180(rules, r) for r in ("4X-ABI", "4XBAK", "4x-bal"))
    assert not approved_180(rules, "4X-ABS") and not approved_180(rules, "")
    assert edto_minutes_options(rules, "4X-BAK") == [120, 180] and edto_minutes_options(rules, "4X-ABT") == [120]
    assert max_diversion_min(rules, "A320", "4X-ABI") == 180 and max_diversion_min(rules, "A320", "4X-ABS") == 120
    assert diversion_distance(rules, "A320", 180)[0] == 1246  # OM-A 10.5.2 Table 3
    # A330 180 min: not in the OM-A - operator value 1246 NM (same as the A320, operator 2026-12-19, Q53)
    assert diversion_distance(rules, "A330", 180) == (1246.0, "operator value (OPR-EDTO180-001, 180 min)")
    # an empty operator value stays unknown, never derived from the 120 min distance
    empty = RuleSet([r if r.rule_id != "OPR-EDTO180-001" else
                     Rule(**{**r.__dict__, "parameters": {**r.parameters, "max_diversion_distance_nm": {"A330": None}}})
                     for r in default_rules()])
    d, why = diversion_distance(empty, "A330", 180)
    assert d is None and "OPR-EDTO180-001" in why
    assert diversion_distance(rules, "A330", 120)[0] == 820
    e = _edto_check(_edto_run(reg="4X-ABI", div=150))
    assert e.status != Status.INVALID and any("approved for EDTO 180 min" in d for d in e.details)
    assert _edto_check(_edto_run(reg="4X-ABI", div=190)).status == Status.INVALID


def test_edto_alternate_weather_minima():
    apps = [Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", lighting_class="NONE")]  # factor 1.0
    # EDTO precision: DH+200 = 400 ft, vis 550+800 = 1350 m
    fa = _edto_run(apps=apps, edto_taf="27008KT 1400 BR BKN004")
    assert chk(fa, "EDT1", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE).status == Status.VALID
    fa = _edto_run(apps=apps, edto_taf="27008KT 1300 BR BKN004")
    assert chk(fa, "EDT1", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE).status == Status.INVALID
    assert _edto_check(fa).status == Status.INVALID
    assert _edto_check(fa).reasons[0].startswith("NO-GO for EDTO: EDT1 NOT usable")
    # transient TEMPO is APPLICABLE at EDTO alternates (10.1.7.4 EDTO row)
    t0 = ETD + timedelta(minutes=30)
    fa = _edto_run(apps=apps, edto_taf=f"27008KT 9999 SCT040 TEMPO {t0:%d%H}/{t0 + timedelta(hours=3):%d%H} "
                                        "1000 TSRA BKN008CB")
    assert chk(fa, "EDT1", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE).status == Status.INVALID


def test_edto_wx_window_used_as_entered():
    fa = _edto_run(div=110)
    a = next(x for x in fa.airports if x.icao == "EDT1")
    # WX window entered as ETD+60 .. ETD+120 -> used exactly (no buffers added)
    assert a.window_start == ETD + timedelta(minutes=60) and a.window_end == ETD + timedelta(minutes=120)


def test_edto_multiple_alternates_and_missing_window():
    airports, data = base(EDT1=ap("EDT1", uses=("ALTERNATE",)), EDT2=ap("EDT2", uses=("ALTERNATE",)))
    for k in ("EDT1", "EDT2"):
        data[k] = (data[k][0], taf(k, GOOD), "NIL")
    fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=100,
             edto_alternates=["EDT1", "EDT2"], edto_alternate_windows={"EDT1": [60, 120]})
    assert {a.icao for a in fa.airports if a.role == AirportRole.EDTO_ALTERNATE} == {"EDT1", "EDT2"}
    e = _edto_check(fa)
    assert e.status == Status.CONDITIONAL and any("WX window not entered" in r and "EDT2" in r for r in e.reasons)


def test_hhmm_after():
    from cleartogo.ui.pages.flight_assessment import hhmm_after
    ref = datetime(2026, 11, 16, 22, 0, tzinfo=UTC)
    assert hhmm_after("2330", ref) == datetime(2026, 11, 16, 23, 30, tzinfo=UTC)
    assert hhmm_after("0115", ref) == datetime(2026, 11, 17, 1, 15, tzinfo=UTC)
    assert hhmm_after("2575", ref) is None and hhmm_after("", ref) is None


def test_edto_no_alternate_and_assumed_window():
    airports, data = base()
    fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=100)
    assert _edto_check(fa).status == Status.INVALID
    fa = _edto_run(windows=False)
    assert chk(fa, "EDT1", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE).status == Status.CONDITIONAL



def _edto_unknown_airport(minima, taf_body, metar_raw="", rwy_line="08/26  11052 15/33  9584"):
    """EDTO alternate NOT in the airport database: planned approach entered on the row, runways from briefing."""
    airports, data = base()
    fa = run(airports, {**data}, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
             edto_alternates=["EDTX"], edto_alternate_windows={"EDTX": [60, 120]},
             edto_alternate_minima={"EDTX": minima} if minima else {})
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=NOW) for k, (m, t, n) in data.items()}
    inputs["EDTX"] = AirportDataInput("EDTX", metar_raw=metar_raw, taf_raw=taf("EDTX", taf_body), notam_raw="NIL",
                                      runways_raw=rwy_line, entered_at=NOW)
    ac = AC["A320"]
    ac = AircraftType(**{**ac.__dict__, "max_tailwind_kt": 10})
    lookup = {a.icao: a for a in airports}
    return assess_flight(fa.flight, lookup.get, ac, inputs, rules_for_tests(), now=NOW)


def test_edto_planned_approach_entered_without_airport_db():
    from cleartogo.engine.flight_engine import edto_alternate_decision
    m = {"approach": "NPA", "runway": "26", "min_ft": 400, "vis_m": 1600}  # EDTO: 800 ft / 3100 m
    fa = _edto_unknown_airport(m, "28008KT 9999 BKN030")
    a = next(x for x in fa.airports if x.icao == "EDTX")
    d = edto_alternate_decision(a)
    assert d["status"] in (Status.VALID, Status.CONDITIONAL) and d["decision"].startswith("USABLE")
    assert "MDH 400+400 ft, visibility 1600+1500 m" in d["required"]
    e = _edto_check(fa)
    assert e.reasons[0].startswith("GO for EDTO")
    # only the OM-A 10.5.1.7.1 related checks run for an EDTO alternate (no commander / regulatory / T/O minima)
    cats = {c.category for c in a.checks}
    assert CheckCategory.COMMANDER not in cats and CheckCategory.REGULATORY not in cats
    assert CheckCategory.TAKEOFF_MINIMA not in cats
    # runways from the briefing line -> crosswind evaluated (runway number as heading)
    assert "26" in a.check(CheckCategory.WIND).reasons[0] or "26" in " ".join(a.check(CheckCategory.WIND).details)
    # ceiling 700 ft < 800 ft -> NO-GO, failing TAF group named
    fa = _edto_unknown_airport(m, "28008KT 9999 BKN007")
    d = edto_alternate_decision(next(x for x in fa.airports if x.icao == "EDTX"))
    assert d["status"] == Status.INVALID and "TAF below the EDTO dispatch minima" in d["decision"]
    assert any("below required 800 ft" in x for x in d["taf_lines"])
    assert _edto_check(fa).reasons[0].startswith("NO-GO for EDTO: EDTX")


def test_edto_without_minima_asks_for_planned_approach():
    from cleartogo.engine.flight_engine import edto_alternate_decision
    fa = _edto_unknown_airport(None, "28008KT 9999 BKN030")
    d = edto_alternate_decision(next(x for x in fa.airports if x.icao == "EDTX"))
    assert d["status"] == Status.UNKNOWN and "enter the planned approach" in d["action"]


def test_edto_expired_metar_does_not_block():
    m = {"approach": "CAT I", "runway": "08", "min_ft": 200, "vis_m": 550}
    old = f"METAR EDTX {NOW - timedelta(hours=3):%d%H%M}Z 28008KT 9999 BKN030 01/M05 Q1000"
    fa = _edto_unknown_airport(m, "28008KT 9999 BKN030", metar_raw=old)
    w = chk(fa, "EDTX", CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE)
    assert w.status != Status.UNKNOWN and any("informational only" in x for x in w.details)


# ------------------------------------------------------------------ alternates / closed destination

def test_closed_destination_requires_two_alternates():
    airports, data = base(ALT2=ap("ALT2"))
    data["ALT2"] = (data["ALT2"][0], taf("ALT2", GOOD), "NIL")
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 0300 FG VV001"), "NIL")
    fa = run(airports, data, alternates=("ALT1",))
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert req.status == Status.INVALID
    fa = run(airports, data, alternates=("ALT1", "ALT2"))
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert req.status == Status.CONDITIONAL and any("OCC Duty Manager" in r for r in req.reasons)


def test_dispatch_without_alternate_conditions():
    two_rwys = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM"),
                Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM"),
                Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM"),
                Runway("36", 360, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL RCLM")]
    airports, data = base(DEST=ap("DEST", rwys=two_rwys))
    # lowest minimum 200 ft / 550 m -> required ceiling max(1700, 2000)=2000 ft, vis max(5000, 3550)=5000 m
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 BKN025"), "NIL")
    fa = run(airports, data, alternates=())
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert req.status == Status.VALID
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 BKN015"), "NIL")
    fa = run(airports, data, alternates=())
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert req.status == Status.INVALID
    # single physical runway -> condition not met
    airports, data = base()
    data["DEST"] = (data["DEST"][0], taf("DEST", "27008KT 9999 BKN030"), "NIL")
    fa = run(airports, data, alternates=())
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    assert req.status == Status.INVALID


# ------------------------------------------------------------------ take-off alternate (10.1.5.1.1)

def test_takeoff_alternate_assessed_when_entered():
    airports, data = base(TOAL=ap("TOAL"))
    data["DEPA"] = (metar("DEPA", "27005KT 0450 FG VV001 10/10 Q1015"), taf("DEPA", "27005KT 0450 FG VV001"), "NIL")
    fa = run(airports, data)
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.TAKEOFF_ALT_REQ)
    assert req.status == Status.NOT_APPLICABLE  # operator: departure assessed on take-off RVR only
    data["TOAL"] = (data["TOAL"][0], taf("TOAL", GOOD), "NIL")
    fa = run(airports, data, takeoff_alternate="TOAL", takeoff_alternate_time_min=40)
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.TAKEOFF_ALT_REQ)
    assert req.status in (Status.VALID, Status.CONDITIONAL)
    fa = run(airports, data, takeoff_alternate="TOAL", takeoff_alternate_time_min=75)
    req = next(c for c in fa.flight_checks if c.category == CheckCategory.TAKEOFF_ALT_REQ)
    assert req.status == Status.INVALID  # beyond 60 min OEI


@pytest.mark.parametrize("aircraft,reg,vis,expected", [
    ("A320", "4X-ABF", "0450", Status.VALID),
    ("A320", "4X-ABF", "0200", Status.CONDITIONAL),  # 175-399 m: LVP must be in force
    ("A320", "4X-ABF", "0150", Status.INVALID),      # below RVR 175 m
    ("A330", "4X-BAK", "0300", Status.INVALID),      # A330: no LVTO approval -> 400 m
    ("A330", "4X-BAK", "0450", Status.VALID),
])
def test_takeoff_minima_rvr(aircraft, reg, vis, expected):
    airports, data = base()
    data["DEPA"] = (metar("DEPA", f"27005KT {vis} FG VV001 10/10 Q1015"), taf("DEPA", f"27005KT {vis} FG VV001"),
                    "NIL")
    fa = run(airports, data, aircraft=aircraft, registration_override=reg)
    assert chk(fa, "DEPA", CheckCategory.TAKEOFF_MINIMA).status == expected
    assert chk(fa, "DEPA", CheckCategory.WEATHER).status == Status.NOT_APPLICABLE


# ------------------------------------------------------------------ authorisation / commander

def test_airport_authorisation_and_category():
    airports, data = base(ALT1=ap("ALT1", uses=("DESTINATION",), cat="C"))
    fa = run(airports, data)
    assert chk(fa, "ALT1", CheckCategory.OMA).status == Status.INVALID  # use not authorised
    assert chk(fa, "ALT1", CheckCategory.COMMANDER).status == Status.CONDITIONAL
    airports, data = base(ALT1=ap("ALT1", uses=(), cat=""))
    fa = run(airports, data)
    assert chk(fa, "ALT1", CheckCategory.OMA).status == Status.VALID  # on type list; use not specified
    assert chk(fa, "ALT1", CheckCategory.COMMANDER).status == Status.UNKNOWN


def test_type_approval_list():
    a320_only = {"A320": APPROVED["A320"]}
    airports, data = base(DEST=ap("DEST", approvals=a320_only))
    assert chk(run(airports, data), "DEST", CheckCategory.OMA).status == Status.VALID
    w = chk(run(airports, data, aircraft="A330"), "DEST", CheckCategory.OMA)
    assert w.status == Status.INVALID and "listed for A320 only" in w.reasons[0]
    marked = {"A320": {**APPROVED["A320"], "markings": ["RED TEXT"]}}
    airports, data = base(DEST=ap("DEST", approvals=marked))
    w = chk(run(airports, data), "DEST", CheckCategory.OMA)
    assert w.status == Status.VALID  # colour markings carry no meaning (operator, 2026-11-16)
    flagged = {"A320": {**APPROVED["A320"], "needs_review": True, "issues": ["IATA code missing"]}}
    airports, data = base(DEST=ap("DEST", approvals=flagged))
    assert chk(run(airports, data), "DEST", CheckCategory.OMA).status == Status.CONDITIONAL
    # list for the type not loaded -> UNKNOWN
    dest = ap("DEST")
    dest.approval_lists_loaded = ["A320"]
    airports, data = base(DEST=dest)
    assert chk(run(airports, data, aircraft="A330"), "DEST", CheckCategory.OMA).status == Status.UNKNOWN


def test_registration_checked_against_fleet():
    airports, data = base()
    fa = run(airports, data)
    assert fa.flight_checks[0].status == Status.VALID
    fl_data = run(airports, data, aircraft="A330")  # 4X-ABF is an A320
    assert fl_data.flight_checks[0].status == Status.CONDITIONAL


def test_oma_rules_are_draft_with_references():
    rules = [r for r in default_rules() if r.rule_id.startswith("OMA-")]
    assert len(rules) >= 20
    for r in rules:
        assert r.verification_status.value == "DRAFT"
        assert r.source_document == "ISRAIR OM-A" and r.revision in ("40", "41") and r.section
        assert "p." in r.notes  # PDF page reference
    superseded = {r.rule_id for r in default_rules() if r.verification_status.value == "SUPERSEDED"}
    assert {"DEMO-RFF-001", "DEMO-WX-007", "PH-OMA-CMD-001"} <= superseded


# ------------------------------------------------------------------ fuel policy (10.1.8)

OK_FUEL = {"block": 14400, "taxi": 200, "trip": 10000, "contingency": 500, "alternate": 2500,
           "final_reserve": 1200, "holding_ff": 2400}


def _fuel(fa):
    return next(c for c in fa.flight_checks if c.category == CheckCategory.FUEL)


@pytest.mark.parametrize("change,expected,text", [
    ({}, Status.VALID, "meet"),
    ({"contingency": 400, "block": 14300}, Status.INVALID, "Contingency"),       # < 5% trip
    ({"trip": 3000, "contingency": 150, "block": 7400}, Status.INVALID, "5 min"),  # 5% = 150 < 5 min hold 200
    ({"final_reserve": 1000, "block": 14200}, Status.INVALID, "30 min"),
    ({"block": 14000}, Status.INVALID, "below the required minimum"),
    ({"alternate": 0}, Status.INVALID, "no alternate fuel"),
])
def test_fuel_policy(change, expected, text):
    airports, data = base()
    fuel = {**OK_FUEL, **change}
    fuel = {k: v for k, v in fuel.items() if v}
    f = _fuel(run(airports, data, fuel=fuel))
    assert f.status == expected and any(text in x for x in f.reasons + f.details)


def test_fuel_not_entered_and_tankering():
    airports, data = base()
    assert _fuel(run(airports, data)).status == Status.UNKNOWN
    f = _fuel(run(airports, data, fuel=OK_FUEL, fuel_tankering=True))
    assert f.status == Status.CONDITIONAL and any("tankering policy" in x for x in f.reasons)
    assert any("Management" in x for x in f.details)  # the OM-A policy text comes from the rule, not the program


def test_fuel_no_alternate_15min_hold():
    airports, data = base()
    fuel = {k: v for k, v in OK_FUEL.items() if k != "alternate"}
    fuel["block"] = 11900
    assert _fuel(run(airports, data, alternates=(), fuel=fuel)).status == Status.INVALID  # no 15 min hold (600 kg)
    fuel.update(extra=600, block=12500)
    assert _fuel(run(airports, data, alternates=(), fuel=fuel)).status == Status.VALID


def test_isolated_destination_fuel_and_window():
    airports, data = base(DEST=ap("DEST", isolated=True))
    fuel = {"block": 16200, "taxi": 200, "trip": 10000, "contingency": 500, "final_reserve": 1200,
            "holding_ff": 2400, "cruise_ff": 2500}
    fa = run(airports, data, alternates=(), fuel=fuel)
    assert _fuel(fa).status == Status.VALID  # reserve 16200-200-10000 = 6000 >= 2 h x 2500 = 5000
    fuel["block"] = 15000  # reserve 4800 < 5000
    f = _fuel(run(airports, data, alternates=(), fuel=fuel))
    assert f.status == Status.INVALID and any("2 h" in x for x in f.reasons)
    dest = next(a for a in fa.airports if a.icao == "DEST")
    assert dest.window_start == ETA - timedelta(hours=2) and dest.window_end == ETA + timedelta(hours=2)


def test_destination_alternate_window_from_earliest_latest_eta():
    airports, data = base()
    fa = run(airports, data, alternate_eta_windows={"ALT1": [200, 230]})
    a = next(x for x in fa.airports if x.icao == "ALT1")
    # OM-A 10.1.5.1.2: 1 h before earliest ETA to 1 h after latest ETA
    assert a.window_start == ETD + timedelta(minutes=140) and a.window_end == ETD + timedelta(minutes=290)


def test_alternate_window_follows_arrival():
    airports, data = base()
    fa = run(airports, data, alternates=("ALT1",), times_basis="STD/STA")
    # run() also sets alternate_times_min for ALT1 - drop it to test the automatic arrival +/- 1 h window
    fl = fa.flight
    fl.alternate_times_min = {}
    inputs = {k: AirportDataInput(k, m, t, n, entered_at=NOW) for k, (m, t, n) in data.items()}
    fa = assess_flight(fl, {a.icao: a for a in airports}.get, AC["A320"], inputs, rules_for_tests(), now=NOW)
    a = next(x for x in fa.airports if x.icao == "ALT1")
    assert a.window_start == ETA - timedelta(hours=1) and a.window_end == ETA + timedelta(hours=1)
    assert any("STA" in n for c in a.checks for n in c.details)


def test_destination_ceiling_counts_only_for_non_precision():
    """Operator 2026-12-24: at the destination a BKN / OVC layer below the DH / MDH changes the result only for a
    non-precision approach (OMA-10.1.5.4-02: precision = RVR / visibility only outside USA / Canada)."""
    rwys = [Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000, "", "HIRL CL")]
    ils = ap("DEST", rwys=rwys, apps=[Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")])
    loc = ap("DEST", rwys=rwys, apps=[Approach("27", "LOC", "LOC 27", 400, 1200, [], False, "NPA")])
    low = "27008KT 9999 BKN003"   # BKN 300 ft: below the LOC MDH 400 ft
    below_dh = "27008KT 9999 OVC001"  # OVC 100 ft: below the ILS DH 200 ft
    for airport, body, expected in ((ils, below_dh, Status.VALID), (ils, low, Status.VALID),
                                    (loc, low, Status.INVALID), (loc, "27008KT 9999 BKN006", Status.VALID)):
        airports, data = base(DEST=airport)
        data["DEST"] = (data["DEST"][0], taf("DEST", body), "NIL")
        w = chk(run(airports, data), "DEST", CheckCategory.WEATHER)
        assert w.status == expected, (airport.approaches[0].name, body, w.status, w.reasons)


def test_statute_mile_increments_are_added_in_statute_miles():
    # chart 1/2 SM + sheet 1/2 SM = 1 SM = 1609 m, not 805 + 805 = 1610 m (a 1 SM forecast failed by 1 m, 2026-12-25)
    from cleartogo.engine.minima import _vsum
    assert _vsum(805, 805) == 1609 and _vsum(805, 1609) == 2414
    assert _vsum(800, 800) == 1600 and _vsum(550, 805) == 1355     # metre values are added as they are
