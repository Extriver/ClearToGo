"""SNOWTAM cross-check against the OM-A runway surface condition table (operator 2026-12-22). Advice only: the
reported RWYCC stays in use. FICTIONAL airports; table values = the rule's (OM-A 10.3.18.3.4.4)."""

from cleartogo.core.enums import CheckCategory, Status
from cleartogo.core.models import AirportDataInput, Flight
from cleartogo.engine import assess_flight
from cleartogo.engine.runway_condition import cross_check, table_code, table_rows
from cleartogo.rules import default_rules

from test_oma_rules import AC, ETA, ETD, NOW, base, chk, rules_for_tests, taf

ROWS, PROBLEMS = table_rows(next(r for r in default_rules()
                                 if r.rule_id == "OMA-10.3.18.3.4.4-01").parameters["surface_conditions"])


def test_table_rows_are_read():
    assert PROBLEMS == [] and len(ROWS) == 21


def test_table_codes():
    assert table_code(ROWS, "STANDING WATER", 6, None)[0] == 2
    assert table_code(ROWS, "standing water", 3, None)[0] is None       # not in the table (up to 3 mm = WET)
    assert table_code(ROWS, "SLUSH", 3, None)[0] == 5
    assert table_code(ROWS, "SLUSH", 4, None)[0] == 2
    assert table_code(ROWS, "SLUSH", 14, None)[0] is None                # deeper than the table
    assert table_code(ROWS, "DRY SNOW", 100, None)[0] == 3
    assert table_code(ROWS, "WET SNOW", 31, None)[0] is None
    assert table_code(ROWS, "COMPACTED SNOW", None, -15)[0] == 4
    assert table_code(ROWS, "COMPACTED SNOW", None, -14)[0] == 3
    assert table_code(ROWS, "COMPACTED SNOW", None, None)[0] == 3       # OAT unknown -> lowest row
    assert table_code(ROWS, "DRY SNOW", None, None)[0] == 3             # depth unknown -> lowest row
    assert table_code(ROWS, "WET SNOW OVER ICE", None, None)[0] == 0
    assert table_code(ROWS, "ICE", None, None)[0] == 1


def test_cross_check_finds_only_lower_codes_and_unknown_conditions():
    f = cross_check((5, 5, 5), ["WET", "STANDING WATER", "SLUSH"], ["NR", "06", "02"], ROWS, None)
    assert [(x.third, x.table) for x in f] == [("midpoint", 2)]
    f = cross_check((5, 5, 5), ["SPECIALLY PREPARED WINTER RUNWAY"], ["NR"], ROWS, None)
    assert len(f) == 3 and f[0].table is None and "not in the OM-A" in f[0].note
    assert cross_check((2, 2, 2), ["STANDING WATER"] * 3, ["06"] * 3, ROWS, None) == []   # agrees
    bad, probs = table_rows([["X", "", "", "", "", "seven"]])
    assert bad == [] and probs


def _run(snowtam, aircraft="A320", rules=None):
    airports, data = base()
    lookup = {a.icao: a for a in airports}
    inputs = {k: AirportDataInput(k, metar_raw=m, taf_raw=t, notam_raw=n, entered_at=NOW,
                                  snowtam_raw=snowtam if k == "DEST" else "") for k, (m, t, n) in data.items()}
    inputs["DEST"].taf_raw = taf("DEST", "36015KT 9999 SCT040")
    fl = Flight("T1", ETD.date(), "DEPA", "DEST", ["ALT1"], registration="4X-ABF", aircraft_type=aircraft, etd=ETD,
                eta=ETA, alternate_times_min={"ALT1": 30}, commander_category="EXPERIENCED")
    return assess_flight(fl, lookup.get, AC[aircraft], inputs, rules or rules_for_tests(), now=NOW)


SW = "(SNOWTAM 0007\nDEST\n{dt} 27 5/5/5 100/100/100 NR/06/NR WET/STANDING WATER/WET 45)"


def test_wind_check_warns_when_the_table_gives_a_lower_code():
    fa = _run(SW.format(dt=f"{NOW:%m%d%H%M}"))
    w = chk(fa, "DEST", CheckCategory.WIND)
    text = " ".join(w.reasons)
    assert ("SNOWTAM RWY 27 midpoint: standing water 6 mm = RWYCC 2 in the OM-A table (standing water more than "
            "3 mm up to 13 mm), the SNOWTAM reports 5 - at RWYCC 2: crosswind limit 20 kt") in text
    assert "advice; the reported RWYCC is used" in text
    assert w.status != Status.INVALID   # 15 kt crosswind: the reported RWYCC 5 (38 kt) stays in use


def test_no_warning_when_the_snowtam_agrees_or_without_table_rows():
    ok = SW.format(dt=f"{NOW:%m%d%H%M}").replace("5/5/5", "5/2/5")
    assert "OM-A table" not in " ".join(chk(_run(ok), "DEST", CheckCategory.WIND).reasons)
    from copy import deepcopy
    from cleartogo.rules import RuleSet
    rules = []
    for r in rules_for_tests():
        if r.rule_id == "OMA-10.3.18.3.4.4-01":
            r = deepcopy(r)
            r.parameters.pop("surface_conditions")   # older pack
        rules.append(r)
    fa = _run(SW.format(dt=f"{NOW:%m%d%H%M}"), rules=RuleSet(rules))
    assert "OM-A table" not in " ".join(chk(fa, "DEST", CheckCategory.WIND).reasons)
