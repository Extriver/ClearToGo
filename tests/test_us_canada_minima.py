"""USA / Canada minima entry (units as printed on the charts) and Canadian en-route airports.

Operator decisions 2026-11-17: Canadian charts print RVR in feet like the USA (Q21); a Canadian airport used as an
EDTO airport gets the EDTO minima (10.5.1.7.2) first and the Canada table (10.1.5.4) on top of them (stacked); a
60-min en-route airport is NOT EDTO and gets the Canada table only. Since 2026-11-24: EDTO increment only; since
2026-12-16 (operator sheet OPR-USCAN-001): the USA / Canada sheet increments on top of the EDTO increment again. Approach minima are FICTIONAL test values.
"""

from datetime import timedelta

import pytest

from cleartogo.core.enums import AirportRole, CheckCategory, Status
from cleartogo.core.models import AirportInfo, Approach
from cleartogo.core.units import parse_entry, parse_height, split_entry, split_minimum

from test_oma_rules import ETD, ap, base, chk, run, taf


# ------------------------------------------------------------------ units as printed (USA / Canada)

@pytest.mark.parametrize("text,kind,metres,original", [
    ("RVR 18", "RVR", 549, "RVR 1800 FT"),      # hundreds of feet, as printed on US / Canadian charts
    ("RVR 1800", "RVR", 549, "RVR 1800 FT"),    # no unit -> feet at a US / Canadian airport
    ("R24", "RVR", 732, "RVR 2400 FT"),
    ("RVR 550M", "RVR", 550, "RVR 550 M"),      # an explicit unit always wins
    ("1/2", "VIS", 805, "1/2 SM"),
    ("3", "VIS", 4828, "3 SM"),
])
def test_us_canada_entry_units(text, kind, metres, original):
    v = parse_entry(text, "SM", "FT")
    assert (v.kind, v.metres, v.original) == (kind, metres, original)


def test_ambiguous_plain_number_refused_in_statute_miles():
    # '2400' / '800' at a US airport: RVR feet or metres? Not guessed - the unit must be typed
    assert parse_entry("2400", "SM", "FT") is None and parse_entry("800", "SM", "FT") is None
    assert parse_entry("800M", "SM", "FT").metres == 800


def test_european_defaults_unchanged():
    assert parse_entry("RVR 550").original == "RVR 550 M" and parse_entry("RVR 50").metres == 50  # CAT IIIB metres
    assert parse_entry("800").original == "800 M"
    assert split_entry("RVR 18", "SM", "FT") == ("RVR", "1800", "FT")  # stored in feet


def test_rvr_or_visibility_as_printed():
    assert split_minimum("RVR 18 or 1/2", "SM", "FT") == {"RVR": ("1800", "FT"), "VIS": ("1/2", "SM")}
    assert split_minimum("RVR 18 or RVR 24", "SM", "FT") is None  # two RVRs: not a chart minimum


@pytest.mark.parametrize("text,expected", [
    ("200", (200, None)), ("213'(200')", (200, 213)), ("DA 213 (200)", (200, 213)), ("MDA 480 (467)", (467, 480)),
    ("x", None)])
def test_height_as_printed(text, expected):
    assert parse_height(text) == expected


def test_airport_unit_defaults_from_country():
    assert AirportInfo("KJFK", "", country="US").unit_defaults == ("SM", "FT")
    assert AirportInfo("CYYR", "", country="CA").unit_defaults == ("SM", "FT")
    assert AirportInfo("LLBG", "", country="IL").unit_defaults == ("M", "M")
    assert AirportInfo("CYYR", "", country="CA", rvr_unit_default="M").unit_defaults == ("SM", "M")  # record wins


# ------------------------------------------------------------------ Canadian en-route airports

ILS = [Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I", vis_kind="VIS")]


def _enroute(icao, country, edto, body, apps=None, **fk):
    apps = [Approach(**a.__dict__) for a in (apps or ILS)]
    airports, data = base(**{icao: ap(icao, country=country, apps=apps, uses=("ALTERNATE",))})
    data[icao] = (data[icao][0], taf(icao, body), "NIL")
    if edto:
        fa = run(airports, data, registration_override="4X-ABI", edto=True, edto_diversion_time_min=110,
                 edto_alternates=[icao], edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
                 edto_alternate_windows={icao: [60, 120]}, **fk)
        return chk(fa, icao, CheckCategory.WEATHER, AirportRole.EDTO_ALTERNATE)
    fa = run(airports, data, enroute_alternates=[icao], enroute_alternate_windows={icao: [60, 120]})
    assert not any(c.category == CheckCategory.EDTO for c in fa.flight_checks if c.status == Status.INVALID)
    return chk(fa, icao, CheckCategory.WEATHER, AirportRole.ENROUTE_ALTERNATE)


def test_canadian_edto_airport_sheet_on_top_of_edto():
    # operator 2026-12-16: the Canada sheet increments ON TOP of the EDTO increment. CAT I lowest 1/2 SM (805 m,
    # sheet): EDTO 200+200 = 400 ft, 805+800 = 1605 m; one precision + 300 ft / + 1 SM (1609 m) = 700 ft / 3214 m,
    # not below 600 ft / 2 SM (3219 m) -> 700 ft / 3219 m
    assert _enroute("EDC1", "Canada", True, "27008KT 2SM BKN007").status == Status.VALID
    assert _enroute("EDC1", "Canada", True, "27008KT 2SM BKN006").status == Status.INVALID
    assert _enroute("EDC1", "Canada", True, "27008KT 1 3/4SM BKN007").status == Status.INVALID


def test_non_canadian_edto_airport_unchanged():
    # EDTO table only: 400 ft / 1600 m
    assert _enroute("EDX1", "Testland", True, "27008KT 1600 BKN004").status == Status.VALID
    assert _enroute("EDX1", "Testland", True, "27008KT 1500 BKN004").status == Status.INVALID


def test_canadian_60_min_airport_published_minima():
    # procedure 2026-11-24: 60-min en-route airport, any region - published minima, no table addition
    # (ILS 27 DH 200 / VIS 800 m raised to the sheet's CAT I 1/2 SM = 805 m; no ceiling requirement for a precision
    # approach outside the destination rule)
    w = _enroute("ENC1", "Canada", False, "27008KT 1/2SM BKN002")
    assert w.status == Status.VALID, w.reasons
    assert any("60-min en-route airport" in x for x in w.reasons + w.details)
    assert _enroute("ENC1", "Canada", False, "27008KT 0800 BKN002").status == Status.INVALID


# ------------------------------------------------------------------ US en-route airports (operator 2026-11-17)

def test_us_edto_airport_sheet_on_top_of_edto():
    # operator 2026-12-16: EDTO 400 ft / 1605 m (CAT I 1/2 SM, sheet), then USA one NAVAID + 400 ft / + 1 SM (1609 m)
    # = 800 ft / 3214 m
    w = _enroute("EDU1", "USA", True, "27008KT 2SM BKN008")
    assert w.status == Status.VALID, w.reasons
    assert _enroute("EDU1", "USA", True, "27008KT 2SM BKN007").status == Status.INVALID
    assert _enroute("EDU1", "USA", True, "27008KT 1 3/4SM BKN008").status == Status.INVALID


def test_us_edto_cat2_sheet_on_top_of_edto():
    # A320 4X-ABI, crew CAT II/III qualified. CAT II DH 100 / RVR 300 m, raised to the sheet's RVR 1200 ft (366 m):
    # EDTO 300 ft / 1166 m, then USA sheet CAT II + 300 ft / + 3/4 SM (1207 m) = 600 ft / 2373 m
    cat2 = [Approach("27", "ILS", "ILS 27 CAT II", 100, 300, [], True, "CAT II")]
    w = _enroute("EDU2", "USA", True, "27008KT 1200 BKN003", apps=cat2, crew_cat23_qualified=True)
    assert w.status == Status.INVALID
    assert "600 ft / 2373 m" in " ".join(w.details + w.reasons)
    assert _enroute("EDU2", "USA", True, "27008KT 2400 BKN006", apps=cat2,
                    crew_cat23_qualified=True).status == Status.VALID


def test_us_60_min_airport_published_minima():
    # procedure 2026-11-24: published (landing) minima; US airport: ceiling at least DH (200 ft), VIS 1/2 SM (sheet)
    assert _enroute("ENU1", "USA", False, "27008KT 1/2SM BKN002").status == Status.VALID
    assert _enroute("ENU1", "USA", False, "27008KT 0800 BKN002").status == Status.INVALID


def test_60_min_airport_outside_usa_canada_published_minima():
    # operator 2026-11-17 (Q30): published minima, no CAAI additions. ILS 27 DH 200 / VIS 800 m: landing minima
    # 800 m (no ceiling requirement outside USA/Canada for CAT I); the CAAI table would need the NPA minima
    w = _enroute("ENX1", "Testland", False, "27008KT 0800 BKN002")
    assert w.status == Status.VALID, w.reasons
    assert any("published minima" in x for x in w.reasons + w.details)
    assert _enroute("ENX1", "Testland", False, "27008KT 0700 BKN002").status == Status.INVALID
    # the same airport as a destination alternate keeps the CAAI table (CAT I needs the non-precision minima)
    airports, data = base(ALT1=ap("ALT1", apps=[Approach(**a.__dict__) for a in ILS]))
    data["ALT1"] = (data["ALT1"][0], taf("ALT1", "27008KT 0800 BKN002"), "NIL")
    assert chk(run(airports, data), "ALT1", CheckCategory.WEATHER).status != Status.VALID


# ------------------------------------------------------------------ circling: Israir +500 ft always, tables on top

CIRC = [Approach("27", "VOR", "VOR-A circling", 700, 2400, [], False, "CIRCLING", vis_kind="VIS")]


@pytest.mark.parametrize("country,edto,ok,low_ceiling,low_vis", [
    # Israir policy: MDH 700 -> 1000 ft, ceiling 1000+500 = 1500 ft, visibility 5000 m; then:
    ("Testland", True, "6500 BKN019", "6500 BKN018", "6400 BKN019"),   # EDTO +400 / +1500 -> 1900 ft / 6500 m
    # USA / Canada (operator 2026-12-16): the sheet on top of the EDTO minima - USA one NAVAID + 400 ft / + 1 SM ->
    # 2300 ft / 8109 m; Canada non-precision only + 300 ft / + 1 SM (floor 800 ft / 2 SM) -> 2200 ft / 8109 m
    ("USA", True, "8200 BKN023", "8200 BKN022", "8000 BKN023"),
    ("Canada", True, "8200 BKN022", "8200 BKN021", "8000 BKN022"),
])
def test_circling_500_ft_always_then_table_on_top(country, edto, ok, low_ceiling, low_vis):
    def st(body):
        return _enroute("CRC1", country, edto, f"27008KT {body}", apps=CIRC).status
    assert st(ok) == Status.VALID
    assert st(low_ceiling) == Status.INVALID and st(low_vis) == Status.INVALID


def test_approach_to_runway_not_in_runway_data_is_explained():
    # CYYR case 2026-11-17: an approach entered for runway 10 at an airport whose runways are 09/27 (test data) -
    # the result must say why there are no planning minima, not just 'missing data'
    w = _enroute("ENX2", "Canada", True, "27008KT 9999 BKN030",
                 apps=[Approach("10", "ILS", "ILS RWY 10", 300, 800, [], True, "CAT I", vis_kind="VIS")])
    assert w.status == Status.UNKNOWN
    assert any("runway 10 does not exist in the runway data" in x for x in w.reasons), w.reasons


def test_calculation_states_country_rules_and_conversion():
    """Operator 2026-11-28: for a US / Canadian airport the calculation says which country rule applied and which
    unit conversion was made; a non-US/Canadian airport has no such box."""
    import re
    from cleartogo.reports.html_report import minima_summary
    from test_audit_independent import U27, ILSV, assess
    *_, a = assess("ALT1", [U27], "27008KT 2SM BKN008", country="CA", edto=True)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", minima_summary(a)))
    assert "Canada airport (CA) - rules applied" in t and "1/2 SM = 805 m" in t
    assert "EDTO increment" in t and "Canada sheet on top" in t and "lowest TAF value that meets it: 2SM" in t
    *_, u = assess("ALT1", [U27], "27008KT 2SM BKN008", country="US")
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", minima_summary(u)))
    assert "USA alternate increments of the operator" in t and "1 1/2SM" in t
    *_, x = assess("ALT1", [ILSV], "27008KT 9999 BKN030", edto=True)
    assert "rules applied" not in minima_summary(x)


def test_approach_runway_missing_only_from_the_reference_list_is_unknown_not_invalid():
    """EINN case 2026-12-08: the bundled OurAirports list still says 06/24, the airport's runways are now 05/23. The
    reference list is NOT VERIFIED and may be out of date: an approach to RWY 05 is UNKNOWN (enter the runways), never
    INVALID or VALID. Entered runways that lack the runway keep INVALID."""
    from types import SimpleNamespace
    from cleartogo.core.models import REFERENCE_RUNWAYS, Runway
    from cleartogo.engine.checks import check_approaches
    app = Approach("05", "ILS", "ILS RWY 05", 200, 550, [], True, "CAT I", vis_kind="RVR")

    def result(source):
        rwys = [Runway("06", 52.0, 3199, 45, data_source=source), Runway("24", 232.0, 3199, 45, data_source=source)]
        ctx = SimpleNamespace(airport=SimpleNamespace(approaches=[app], runways=rwys), notam_effects=None,
                              usable_runways=rwys, runway_rows=[], icao="XRWY", landing_minima={}, approach_rows=[], flags={}, available_approaches=[],
                              role=SimpleNamespace(is_arrival=True))
        return check_approaches(ctx)
    ref = result(REFERENCE_RUNWAYS)
    text = " ".join(ref.reasons) + str(ref.details)
    assert ref.status == Status.UNKNOWN, (ref.status, text)
    assert "not in the reference runway list" in text and "Airports database" in text
    assert result("").status == Status.INVALID


def test_alternate_planning_ignores_the_wind_when_counting_approaches():
    """Operator 2026-12-16: at an EDTO alternate the forecast wind does not remove a runway from the planning minima
    ('weather doesn't count'). Canada, inexperienced captain, ILS 27 and ILS 36 (separate runways), wind 27035KT:
    runway 36 has a 35 kt crosswind but still counts. Hand calculation: captain 300 ft / 1 SM (1609 m) -> EDTO
    + 200 ft / + 800 m = 500 ft / 2409 m -> Canada sheet two precision, lower minima + 200 ft / + 1/2 SM (805 m) =
    700 ft / 3214 m (not the one-precision row: 800 ft / 4018 m)."""
    from test_audit_independent import C36, R4, U27, assess
    st, c, v, a = assess("ALT1", [U27, C36], "27035KT 2SM BKN007", country="CA", edto=True, inexp=True, rwys=R4)
    assert (c, v) == (700, 3214), a.flags.get("planning_min")
    assert "two precision" in (a.flags.get("planning_min") or {}).get("description", "")
    # every alternate (operator answer 2026-12-16): a destination alternate counts runway 36 too - captain 300 ft /
    # 1 SM, then two precision lower + 200 ft / + 1/2 SM = 500 ft / 2414 m (one precision would be 600 ft / 3219 m)
    st, c, v, a = assess("ALT1", [U27, C36], "27035KT 2SM BKN007", country="CA", inexp=True, rwys=R4)
    assert (c, v) == (500, 2414), a.flags.get("planning_min")
    assert "not suitable (wind)" not in " ".join(a.check(CheckCategory.WEATHER).details
                                                 + a.check(CheckCategory.WEATHER).reasons)
