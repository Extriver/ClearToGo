from datetime import datetime, timezone

from dispatch_assistant.parsers.metar import parse_metar

REF = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)


def test_basic_icao_metar():
    m = parse_metar("METAR XDMA 161150Z 25008KT 9999 FEW030 BKN045 18/09 Q1015 NOSIG", REF)
    assert m.station == "XDMA"
    assert m.observed_at == datetime(2026, 11, 16, 11, 50, tzinfo=timezone.utc)
    assert m.wind.direction_deg == 250 and m.wind.speed_kt == 8
    assert m.visibility_m == 9999
    assert m.ceiling == (4500, True)
    assert m.temperature_c == 18 and m.dewpoint_c == 9
    assert m.qnh_hpa == 1015
    assert m.trend == "NOSIG"
    assert not m.unparsed
    assert not m.has_errors


def test_gusts_variation_rvr_weather():
    m = parse_metar("XDMB 161120Z 31015G28KT 280V340 0800 R30/0600V1000U +TSRA BR VV002 M02/M03 Q0998", REF)
    assert m.wind.gust_kt == 28
    assert (m.wind.variation_from, m.wind.variation_to) == (280, 340)
    assert m.visibility_m == 800
    assert m.rvr[0].runway == "30" and m.rvr[0].value_m == 600 and m.rvr[0].variable_max_m == 1000
    assert [w.raw for w in m.weather] == ["+TSRA", "BR"]
    assert m.weather[0].descriptor == "TS"
    assert m.ceiling == (200, True)
    assert m.temperature_c == -2 and m.dewpoint_c == -3


def test_cavok_and_mps_wind():
    m = parse_metar("METAR XDMC 161100Z 24005MPS CAVOK 20/08 Q1014", REF)
    assert m.cavok
    assert m.wind.speed_kt == 10  # 5 m/s ~ 9.7 kt
    assert m.ceiling == (None, True)


def test_us_format_fractional_visibility_and_altimeter():
    m = parse_metar("METAR KXYZ 161153Z 18010KT 1 1/2SM BR OVC006 08/07 A2992 RMK AO2", REF)
    assert 2400 <= m.visibility_m <= 2420
    assert m.altimeter_inhg == 29.92
    assert m.ceiling == (600, True)
    assert m.remarks == "AO2"


def test_unknown_group_is_reported_not_ignored():
    m = parse_metar("METAR XDMA 161150Z 25008KT 9999 FEW030 ZZTOP 18/09 Q1015", REF)
    assert "ZZTOP" in m.unparsed
    assert any("ZZTOP" == msg.token for msg in m.messages)


def test_missing_time_is_error():
    m = parse_metar("METAR XDMA 25008KT 9999", REF)
    assert m.has_errors
    assert m.observed_at is None


def test_month_rollover_resolution():
    ref = datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)
    m = parse_metar("METAR XDMA 302350Z 25008KT 9999 FEW030 18/09 Q1015", ref)
    assert m.observed_at == datetime(2026, 11, 30, 23, 50, tzinfo=timezone.utc)


def test_age_minutes():
    m = parse_metar("METAR XDMA 161030Z 25008KT 9999 FEW030 18/09 Q1015", REF)
    assert m.age_minutes(REF) == 90
