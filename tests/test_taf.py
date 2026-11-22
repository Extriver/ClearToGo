from datetime import datetime, timezone

from dispatch_assistant.parsers.taf import parse_taf

REF = datetime(2026, 11, 16, 11, 0, tzinfo=timezone.utc)
UTC = timezone.utc

TAF = ("TAF XDMB 161040Z 1612/1712 30012G22KT 9999 SCT025 BKN040 "
       "TEMPO 1615/1618 2000 -RA BR BKN003 "
       "BECMG 1620/1622 18005KT 6000 BKN015 "
       "PROB30 TEMPO 1700/1704 0800 FG "
       "FM170600 27010KT CAVOK")


def test_header_and_groups():
    t = parse_taf(TAF, REF)
    assert t.station == "XDMB"
    assert t.issued_at == datetime(2026, 11, 16, 10, 40, tzinfo=UTC)
    assert t.valid_from == datetime(2026, 11, 16, 12, tzinfo=UTC)
    assert t.valid_to == datetime(2026, 11, 17, 12, tzinfo=UTC)
    kinds = [g.label for g in t.groups]
    assert kinds == ["BASE", "TEMPO", "BECMG", "PROB30 TEMPO", "FM"]
    assert t.groups[3].probability == 30
    assert t.groups[4].start == datetime(2026, 11, 17, 6, tzinfo=UTC)
    assert not t.unparsed and not t.has_errors


def test_window_uses_time_not_first_line():
    t = parse_taf(TAF, REF)
    # window inside TEMPO period
    periods = t.periods_overlapping(datetime(2026, 11, 16, 16, tzinfo=UTC), datetime(2026, 11, 16, 17, tzinfo=UTC))
    temp = [p for p in periods if p.is_temporary]
    prev = [p for p in periods if not p.is_temporary]
    assert len(temp) == 1 and temp[0].conditions.visibility_m == 2000
    assert temp[0].conditions.ceiling == (300, True)
    # temporary overlay keeps prevailing wind
    assert temp[0].conditions.wind.speed_kt == 12
    assert all(p.conditions.visibility_m == 9999 for p in prev)


def test_becmg_transition_considers_both_states():
    t = parse_taf(TAF, REF)
    periods = t.periods_overlapping(datetime(2026, 11, 16, 20, 30, tzinfo=UTC),
                                    datetime(2026, 11, 16, 21, 30, tzinfo=UTC))
    vis = sorted(p.conditions.visibility_m for p in periods if not p.is_temporary)
    assert vis == [6000, 9999]
    # after transition only new state
    periods = t.periods_overlapping(datetime(2026, 11, 16, 23, tzinfo=UTC), datetime(2026, 11, 16, 23, 30, tzinfo=UTC))
    prev = [p for p in periods if not p.is_temporary]
    assert len(prev) == 1 and prev[0].conditions.visibility_m == 6000
    assert prev[0].conditions.wind.direction_deg == 180
    # BECMG did not specify weather -> clouds replaced, wind replaced
    assert prev[0].conditions.ceiling == (1500, True)


def test_fm_replaces_everything():
    t = parse_taf(TAF, REF)
    periods = t.periods_overlapping(datetime(2026, 11, 17, 7, tzinfo=UTC), datetime(2026, 11, 17, 8, tzinfo=UTC))
    assert len(periods) == 1
    assert periods[0].conditions.cavok
    assert periods[0].source_label == "FM"


def test_prob_group_window():
    t = parse_taf(TAF, REF)
    periods = t.periods_overlapping(datetime(2026, 11, 17, 1, tzinfo=UTC), datetime(2026, 11, 17, 2, tzinfo=UTC))
    prob = [p for p in periods if p.probability == 30]
    assert prob and prob[0].conditions.visibility_m == 800


def test_coverage():
    t = parse_taf(TAF, REF)
    assert t.covers(datetime(2026, 11, 16, 13, tzinfo=UTC), datetime(2026, 11, 16, 15, tzinfo=UTC))
    assert not t.covers(datetime(2026, 11, 17, 11, tzinfo=UTC), datetime(2026, 11, 17, 13, tzinfo=UTC))


def test_hour_24_and_month_rollover():
    ref = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)
    t = parse_taf("TAF XDMA 301700Z 3018/0124 25010KT 9999 SCT030", ref)
    assert t.valid_from == datetime(2026, 11, 30, 18, tzinfo=UTC)
    assert t.valid_to == datetime(2026, 12, 2, 0, tzinfo=UTC)


def test_nil_and_errors():
    assert parse_taf("TAF XDMA 161040Z NIL", REF).nil
    t = parse_taf("TAF XDMA 161040Z 25010KT 9999", REF)
    assert t.has_errors


def test_no_cloud_group_is_ceiling_unknown():
    """Audit 2026-11-22 (SYS-001): a forecast with no cloud group at all (e.g. a cut-off paste) has an UNKNOWN
    ceiling - it is never read as "no ceiling". NSC / SKC / CAVOK still mean no ceiling."""
    ref = datetime(2026, 11, 22, 11, 0, tzinfo=timezone.utc)
    cut = parse_taf("TAF XDMA 221100Z 2212/2318 22010KT 3000 BR", ref)
    assert cut.groups[0].conditions.ceiling == (None, False)
    for sky in ("NSC", "SKC", "CAVOK"):
        body = "22010KT CAVOK" if sky == "CAVOK" else f"22010KT 9999 {sky}"
        assert parse_taf(f"TAF XDMA 221100Z 2212/2318 {body}", ref).groups[0].conditions.ceiling == (None, True)
    assert parse_taf("TAF XDMA 221100Z 2212/2318 22010KT 9999 FEW030", ref).groups[0].conditions.ceiling == (None, True)
    # a TEMPO without clouds keeps the base clouds
    w0, w1 = datetime(2026, 11, 22, 14, tzinfo=timezone.utc), datetime(2026, 11, 22, 16, tzinfo=timezone.utc)
    t = parse_taf("TAF XDMA 221100Z 2212/2318 22010KT 9999 BKN004 TEMPO 2213/2217 3000 BR", ref)
    assert all(p.conditions.ceiling == (400, True) for p in t.periods_overlapping(w0, w1))
