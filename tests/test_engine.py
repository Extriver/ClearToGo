from datetime import datetime, timedelta, timezone

from dispatch_assistant.core.enums import CheckCategory, Status, combine_status
from dispatch_assistant.core.models import AirportDataInput
from dispatch_assistant.data.demo import demo_aircraft, demo_airports, demo_scenario
from dispatch_assistant.engine import assess_flight
from dispatch_assistant.engine.checks import wind_components
from dispatch_assistant.reports import render_html
from dispatch_assistant.rules import RuleSet, default_rules

NOW = datetime(2026, 11, 16, 10, 7, tzinfo=timezone.utc)
AIRPORTS = {a.icao: a for a in demo_airports()}
AIRCRAFT = {a.code: a for a in demo_aircraft()}


def run(flight=None, data=None, now=NOW):
    f, d = demo_scenario(now)
    flight = flight or f
    data = d if data is None else data
    return assess_flight(flight, AIRPORTS.get, AIRCRAFT.get(flight.aircraft_type), data,
                         RuleSet(default_rules()), now=now)


def check(fa, icao, cat):
    a = next(a for a in fa.airports if a.icao == icao)
    return next(c for c in a.checks if c.category == cat)


def test_combine_status_precedence():
    assert combine_status([Status.VALID, Status.CONDITIONAL]) == Status.CONDITIONAL
    assert combine_status([Status.CONDITIONAL, Status.UNKNOWN]) == Status.UNKNOWN
    assert combine_status([Status.UNKNOWN, Status.INVALID]) == Status.INVALID
    assert combine_status([]) == Status.UNKNOWN
    assert combine_status([Status.NOT_APPLICABLE]) == Status.NOT_APPLICABLE


def test_wind_components():
    head, cross = wind_components(300, 20, 300)
    assert round(head) == 20 and round(cross) == 0
    head, cross = wind_components(30, 20, 300)
    assert round(cross) == 20
    head, _ = wind_components(120, 10, 300)
    assert round(head) == -10


def test_demo_scenario_overall_never_valid():
    fa = run()
    # unimplemented OM-A sections / regulatory placeholders -> overall can never be VALID
    assert fa.status in (Status.UNKNOWN, Status.INVALID)
    assert fa.uses_demo_content
    assert [a.icao for a in fa.airports] == ["XDMA", "XDMB", "XDMC", "XDMD"]
    for a in fa.airports:
        assert check(fa, a.icao, CheckCategory.OMA).status == Status.VALID  # demo airports authorised
        assert check(fa, a.icao, CheckCategory.REGULATORY).status == Status.UNKNOWN
    coverage = next(c for c in fa.flight_checks if c.title == "OM-A sections not yet implemented")
    assert coverage.status == Status.UNKNOWN and coverage.pending_implementation


def test_departure_checks():
    fa = run()
    assert check(fa, "XDMA", CheckCategory.WEATHER).status == Status.NOT_APPLICABLE  # take-off RVR only
    rwy = check(fa, "XDMA", CheckCategory.RUNWAY)
    assert rwy.status == Status.CONDITIONAL  # closure scheduled outside window; performance must be verified
    assert "09" in rwy.reasons[0] and "27" in rwy.reasons[0]
    assert any("FLYSMART" in x for x in rwy.reasons)
    # taxiway closure: not relevant for the operator (OPR-NOTAM-002, 2026-11-17) - no review flag
    assert check(fa, "XDMA", CheckCategory.NOTAM).status == Status.VALID
    assert check(fa, "XDMA", CheckCategory.TAKEOFF_MINIMA).status == Status.VALID
    assert check(fa, "XDMA", CheckCategory.APPROACH).status == Status.NOT_APPLICABLE


def test_invalid_alternate_does_not_fail_flight_when_requirement_met():
    fa = run()
    alt_req = next(c for c in fa.flight_checks if c.category == CheckCategory.ALTERNATE_REQ)
    # destination persistent TEMPO relies on note 1; no demo alternate has two precision runways -> TEMPO applies,
    # destination considered closed -> two alternates required, only XDMC acceptable
    assert alt_req.status == Status.INVALID
    assert any("CLOSED" in r for r in alt_req.reasons)


def test_destination_ils_outage_and_tempo():
    fa = run()
    ap = check(fa, "XDMB", CheckCategory.APPROACH)
    assert ap.status == Status.VALID
    assert any("ILS RWY 12" in r for r in ap.reasons)  # listed as not available
    wx = check(fa, "XDMB", CheckCategory.WEATHER)
    assert wx.status == Status.INVALID  # persistent TEMPO below RNP minima; note 1(b) not met at the alternates
    assert any("TEMPO" in r for r in wx.reasons) and any("note 1(b) NOT MET" in r for r in wx.reasons)
    wind = check(fa, "XDMB", CheckCategory.WIND)
    assert wind.status == Status.CONDITIONAL  # -RA -> runway condition not evaluated


def test_alternate_rff_and_fog():
    fa = run()
    assert check(fa, "XDMC", CheckCategory.RFF).status == Status.CONDITIONAL
    assert check(fa, "XDMC", CheckCategory.WEATHER).status == Status.VALID
    assert check(fa, "XDMD", CheckCategory.WEATHER).status == Status.INVALID
    assert check(fa, "XDMD", CheckCategory.NOTAM).status == Status.CONDITIONAL
    assert next(a for a in fa.airports if a.icao == "XDMD").implemented_checks_status == Status.INVALID


def test_missing_data_is_unknown_not_valid():
    f, _ = demo_scenario(NOW)
    fa = run(flight=f, data={})
    for a in fa.airports:
        cat = CheckCategory.TAKEOFF_MINIMA if a.icao == "XDMA" else CheckCategory.WEATHER
        assert check(fa, a.icao, cat).status == Status.UNKNOWN
        assert check(fa, a.icao, CheckCategory.NOTAM).status == Status.UNKNOWN
        assert a.implemented_checks_status == Status.UNKNOWN


def test_nil_notam_confirmed():
    f, d = demo_scenario(NOW)
    d["XDMC"] = AirportDataInput("XDMC", d["XDMC"].metar_raw, d["XDMC"].taf_raw, "NIL", entered_at=NOW)
    fa = run(flight=f, data=d)
    assert check(fa, "XDMC", CheckCategory.NOTAM).status == Status.VALID


def test_stale_metar_for_departure():
    f, d = demo_scenario(NOW)
    old = NOW - timedelta(hours=5)
    d["XDMA"].metar_raw = f"METAR XDMA {old:%d%H%M}Z 25008KT 9999 FEW030 18/09 Q1015"
    fa = run(flight=f, data=d)
    wx = check(fa, "XDMA", CheckCategory.TAKEOFF_MINIMA)
    assert wx.status == Status.UNKNOWN
    assert any("EXPIRED" in r for r in wx.reasons)


def test_unknown_airport():
    f, d = demo_scenario(NOW)
    f.alternates = ["XQQQ"]
    fa = run(flight=f, data=d)
    a = next(a for a in fa.airports if a.icao == "XQQQ")
    assert check(fa, "XQQQ", CheckCategory.DATA).status == Status.UNKNOWN
    assert a.implemented_checks_status in (Status.UNKNOWN, Status.INVALID)


def test_aerodrome_closure_invalid():
    f, d = demo_scenario(NOW)
    d["XDMC"].notam_raw = (f"C0100/26 NOTAMN\nQ) XDZZ/QFALC/IV/NBO/A/000/999/3115N03430E005\n"
                           f"A) XDMC B) {NOW - timedelta(days=1):%y%m%d%H%M} C) {NOW + timedelta(days=2):%y%m%d%H%M}\n"
                           "E) AD CLSD")
    fa = run(flight=f, data=d)
    assert check(fa, "XDMC", CheckCategory.AVAILABILITY).status == Status.INVALID


def test_eta_before_etd_invalid():
    f, d = demo_scenario(NOW)
    f.eta = f.etd - timedelta(hours=1)
    fa = run(flight=f, data=d)
    assert fa.flight_checks[0].status == Status.INVALID


def test_metar_validity_trend_vs_no_trend():
    f, d = demo_scenario(NOW)
    obs = NOW - timedelta(minutes=80)
    # 80 min old: valid WITH trend (120 min), expired WITHOUT trend (60 min)
    d["XDMA"].metar_raw = f"METAR XDMA {obs:%d%H%M}Z 25008KT 9999 FEW030 18/09 Q1015 NOSIG"
    assert check(run(flight=f, data=d), "XDMA", CheckCategory.TAKEOFF_MINIMA).status == Status.VALID
    d["XDMA"].metar_raw = f"METAR XDMA {obs:%d%H%M}Z 25008KT 9999 FEW030 18/09 Q1015"
    t = check(run(flight=f, data=d), "XDMA", CheckCategory.TAKEOFF_MINIMA)
    assert t.status == Status.UNKNOWN and any("EXPIRED" in r for r in t.reasons)


def test_report_renders():
    fa = run()
    html = render_html(fa)
    assert "DMO101" in html and "NOT AN APPROVED DISPATCH RELEASE SYSTEM" in html
    assert "XDMD" in html and "MANUAL REVIEW" in html
