"""Flight verdict and 'to resolve' list of the flights board / flight screen (redesign 2026-12-24). Fictional data."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from cleartogo.core.enums import Status
from cleartogo.engine.flight_todo import (LABEL, flight_result, overall, review_list, split_by_verdict,
                                         todo_items)

T0 = datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)


def _row(icao, role, status, result="", why=(), conditions=(), window=None):
    a = None
    if window:
        a = SimpleNamespace(window_start=window[0], window_end=window[1])
    return SimpleNamespace(icao=icao, role=role, status=status, result=result, why=list(why),
                           conditions=list(conditions), acknowledged=[], assessment=a)


def test_overall_follows_the_status_precedence():
    rows = [_row("XAAA", "DEP", Status.VALID), _row("XBBB", "DEST", Status.CONDITIONAL)]
    assert overall(rows) == Status.CONDITIONAL and LABEL[overall(rows)] == "CHECK"
    rows.append(_row("XCCC", "ALTN", Status.UNKNOWN))
    assert overall(rows) == Status.UNKNOWN
    rows.append(_row("XDDD", "EDTO", Status.INVALID))
    assert overall(rows) == Status.INVALID and LABEL[Status.INVALID] == "NO-GO"
    assert overall([]) is None


def test_todo_lists_the_worst_first_with_the_next_step():
    rows = [_row("XAAA", "DEP", Status.VALID),
            _row("XBBB", "DEST", Status.CONDITIONAL, "SUITABLE (CONDITIONS)", conditions=["2 NOTAMs to review."]),
            _row("XDDD", "EDTO", Status.INVALID, "NOT SUITABLE",
                 why=["TAF TEMPO 0800 FG: visibility 800 m below required 1500 m."])]
    items = todo_items(rows)
    assert [i["icao"] for i in items] == ["XDDD", "XBBB"]          # INVALID before CONDITIONAL; VALID not listed
    assert items[0]["action"] == "replace" and items[0]["row"] == 2
    assert items[0]["text"] == "TAF TEMPO 0800 FG: visibility 800 m below required 1500 m."
    assert items[1]["action"] == "notams" and ".." not in items[1]["text"] and ".;" not in items[1]["text"]


def test_tankering_is_advice_only():
    rows = [_row("XBBB", "DEST", Status.VALID)]
    tank = SimpleNamespace(status=Status.CONDITIONAL, verdict="NOT RECOMMENDED", moisture=["-RA"])
    items = todo_items(rows, tank)
    assert len(items) == 1 and items[0]["kind"] == "advice" and "Visible moisture" in items[0]["text"]
    assert flight_result(rows, tank)["verdict"] == "VALID"          # never changes the dispatch result


def test_flight_result_keeps_the_windows_for_the_board():
    rows = [_row("XAAA", "DEP", Status.VALID, window=(T0, T0)),
            _row("XDDD", "EDTO", Status.INVALID, "NOT SUITABLE", window=(T0 + timedelta(hours=9),
                                                                        T0 + timedelta(hours=11)))]
    res = flight_result(rows)
    assert res["verdict"] == "INVALID" and res["todo"][0][0] == "INVALID"
    assert res["windows"][1][:3] == ["XDDD", "EDTO", "INVALID"] and res["windows"][0][3] == res["windows"][0][4]


def test_taf_view_marks_the_failing_group_red():
    from cleartogo.reports.html_report import taf_section
    raw = "TAF XDDD 241700Z 2418/2518 24012KT 9999 SCT020 TEMPO 2506/2509 0800 FG BKN002="
    ws, we = datetime(2026, 12, 25, 6, 20, tzinfo=timezone.utc), datetime(2026, 12, 25, 8, 44, tzinfo=timezone.utc)
    tl = [{"start": "2026-12-24T18:00:00+00:00", "end": "2026-12-25T18:00:00+00:00", "kind": "BASE",
           "temporary": False, "raw": "24012KT 9999 SCT020", "status": "VALID"},
          {"start": "2026-12-25T06:00:00+00:00", "end": "2026-12-25T09:00:00+00:00", "kind": "TEMPO",
           "temporary": True, "raw": "TEMPO 2506/2509 0800 FG BKN002", "status": "INVALID"}]
    a = SimpleNamespace(taf_raw=raw, window_start=ws, window_end=we,
                        flags={"taf_timeline": tl, "planning_min": {"vis_m": 1500, "ceiling_ft": 700}})
    html = taf_section(a)
    assert html.count("fails: needs 1500 m / 700 ft") == 1 and "in window" in html
    a.flags["taf_timeline"][1]["status"] = "VALID"
    assert "fails" not in taf_section(a)
    # OM-A 10.1.7.4 'may be disregarded' (e.g. persistent TEMPO at the destination): amber, not NO GO
    a.flags["taf_timeline"][1]["status"] = "CONDITIONAL"
    html = taf_section(a)
    assert "fails" not in html and html.count("below minima (1500 m / 700 ft) - may be disregarded only with "
                                              "SOM + PIC approval") == 1 and "var(--cond_bg)" in html


def test_caution_notams_stay_on_the_result_without_changing_the_verdict():
    """Operator 2026-12-24: CAUTION NOTAMs are kept on the result - named on the airport's item, or as a CAUTION item
    when the airport is GO. Information only: the verdict still comes from the airport results."""
    def notams(*texts):
        return SimpleNamespace(window_start=None, window_end=None, flags={}, notam_items=[
            {"id": f"A000{k}/26", "raw": f"A000{k}/26 NOTAMN\nA) XAAA B) 2612010000 C) 2612312359\nE) {t}",
             "activity": "ACTIVE", "type": "NEW"} for k, t in enumerate(texts, 1)])
    dep = _row("XAAA", "DEP", Status.VALID)
    dep.assessment = notams("RWY 04/22 CLSD", "TWY B CLSD")
    dest = _row("XBBB", "DEST", Status.CONDITIONAL, "SUITABLE (CONDITIONS)", conditions=["Wind not checked."])
    dest.assessment = notams("ILS RWY 22 U/S")
    altn = _row("XCCC", "ALTN", Status.VALID)
    altn.assessment = notams("TWY B CLSD")
    rows = [dep, dest, altn]
    items = todo_items(rows)
    assert [(i["icao"], i["kind"]) for i in items] == [("XBBB", "airport"), ("XAAA", "caution")]
    assert items[0]["text"].startswith("Wind not checked") and "\nCAUTION NOTAM: A0001/26" in items[0]["text"]
    assert items[0]["action"] == "notams"
    assert "A0001/26" in items[1]["text"] and "RWY 04/22 CLSD" in items[1]["text"] and "TWY" not in items[1]["text"]
    assert overall(rows) == Status.CONDITIONAL and flight_result(rows)["verdict"] == "CONDITIONAL"


def test_no_go_shows_only_the_reasons_and_folds_the_rest():
    rows = [_row("XAAA", "DEP", Status.CONDITIONAL, conditions=["NOTAM A1/26 to review: CRANE.",
                                                               "Wind shear forecast: WS020/19080KT."]),
            _row("XBBB", "ALTN", Status.INVALID, "NOT SUITABLE", why=["Visibility 800 m below required 1500 m."]),
            _row("XCCC", "EDTO", Status.UNKNOWN, "UNKNOWN", why=["No TAF."])]
    for r in rows:
        r.assessment = SimpleNamespace(notam_items=[], flags={})
    tank = SimpleNamespace(status=Status.CONDITIONAL, verdict="NOT RECOMMENDED", moisture=[])
    why, also = split_by_verdict(todo_items(rows, tank))
    assert [x["icao"] for x in why] == ["XBBB", "XCCC"]               # only what stops the dispatch
    assert [x["icao"] for x in also] == ["XAAA", ""]                  # nothing dropped (SYS-002)
    why, _ = split_by_verdict(todo_items(rows[:1], tank))             # CHECK flight: the box has no cards
    assert why == []
    lst = review_list(rows, tank)                                      # the checklist: not the NO-GO airports
    assert [x["icao"] for x in lst] == ["XAAA", ""]
    assert lst[0]["tags"][0][:2] == ("Wind shear forecast", "check")
    assert lst[0]["tags"][1][:2] == ("1 NOTAM to review", "notam") and lst[0]["can_tick"] and not lst[0]["reviewed"]
    assert lst[1]["title"] == "Fuel tankering (advice)" and not lst[1]["can_tick"]
    rows[0].acknowledged = list(rows[0].conditions)                     # ticked 'Reviewed'
    rows[0].status = Status.VALID
    assert review_list(rows)[0]["reviewed"]


def test_an_airport_with_two_roles_is_one_checklist_line():
    # operator 2026-12-25 ('why 2 separate KJFK?'): destination + EDTO airport = one line, NOTAMs counted once
    dest = _row("XBBB", "DEST", Status.CONDITIONAL, conditions=["NOTAM A1/26 to review: CRANE.",
                                                                "Approach category: no Vref."])
    edto = _row("XBBB", "EDTO", Status.CONDITIONAL, conditions=["NOTAM A1/26 to review: CRANE.",
                                                                "NOTAM A2/26 to review: PAPI U/S.",
                                                                "Approach category: no Vref."])
    for r in (dest, edto):
        r.assessment = SimpleNamespace(notam_items=[], flags={})
    lst = review_list([dest, edto])
    assert len(lst) == 1 and lst[0]["rows"] == [0, 1] and lst[0]["title"] == "destination + EDTO airport"
    assert [t[0] for t in lst[0]["tags"]] == ["Approach category", "2 NOTAMs to review"]
    assert lst[0]["can_tick"] and not lst[0]["reviewed"]
    dest.acknowledged = list(dest.conditions)                            # only one role ticked: not reviewed
    assert not review_list([dest, edto])[0]["reviewed"]


def test_the_reason_is_short_and_readable():
    from cleartogo.engine.flight_todo import _notam_short, tidy
    r = ("TAF PROB30 25/1000Z-25/1200Z (PROB30 persistent (persistent phenomena (haze/mist/fog/dust/continuous "
         "precipitation))): visibility 800 m below required visibility 1500 m [PROB30 2510/2512 1/2SM FG] - applicable.")
    assert tidy(r) == "Visibility 800 m below required 1500 m - TAF PROB30 2510/2512 1/2SM FG"
    assert tidy("Wind shear forecast: WS020/19080KT.") == "Wind shear forecast: WS020/19080KT."
    # a briefing footer that ran on into the NOTAM text is cut off
    assert _notam_short("XAA NAV ILS RWY 26 U/S XY123 24DEC26 DMOAB 330243 XAAA 2230 XBBB 1100+ CREATION TIME: x") \
        == "XAA NAV ILS RWY 26 U/S"
    rows = [_row("XBBB", "ALTN", Status.INVALID, "NOT SUITABLE", why=[r])]
    assert todo_items(rows)[0]["text"] == "Visibility 800 m below required 1500 m - TAF PROB30 2510/2512 1/2SM FG."


def test_airport_list_has_every_airport_once_worst_first():
    # layout A (operator 2026-12-25): the left column lists every airport once, the NO-GO reason on its line
    from cleartogo.engine.flight_todo import airport_list
    rows = [_row("XAAA", "DEP", Status.VALID),
            _row("XBBB", "DEST", Status.CONDITIONAL, conditions=["Approach category: no Vref."]),
            _row("XBBB", "EDTO", Status.VALID),
            _row("XCCC", "ALTN", Status.INVALID, "NOT SUITABLE", why=["Visibility 800 m below required 1500 m."])]
    for r in rows:
        r.assessment = SimpleNamespace(notam_items=[], flags={})
    lst = airport_list(rows)
    assert [x["icao"] for x in lst] == ["XCCC", "XBBB", "XAAA"]
    assert lst[0]["reason"].startswith("Visibility 800 m below required 1500 m") and not lst[0]["can_tick"]
    assert lst[1]["rows"] == [1, 2] and lst[1]["title"] == "destination + EDTO airport" and lst[1]["can_tick"]
    assert lst[1]["status"] == Status.CONDITIONAL and lst[2]["status"] == Status.VALID and not lst[2]["tags"]


def test_unsuitable_60_min_airport_is_a_warning_not_a_no_go():
    # Q38 (operator 2026-12-26): 'warn that the 60 minutes en-route airport does not fit'
    from cleartogo.engine.flight_todo import airport_list, overall, split_by_verdict, todo_items
    rows = [_row("XAAA", "DEP", Status.VALID), _row("XBBB", "DEST", Status.VALID),
            _row("XCCC", "60 MIN", Status.INVALID, "NOT SUITABLE", why=["Visibility 800 m below required 1600 m"])]
    for r in rows:
        r.assessment = None
    assert overall(rows) == Status.CONDITIONAL
    items = todo_items(rows)
    why, also = split_by_verdict(items)
    assert why == []
    warn = [x for x in also if x["kind"] == "warning"]
    assert len(warn) == 1 and "60-min en-route airport does not fit" in warn[0]["text"]
    assert "800 m" in warn[0]["text"] and warn[0]["action"] == "replace"
    left = {x["icao"]: x for x in airport_list(rows)}
    assert left["XCCC"]["status"] == Status.INVALID and left["XCCC"]["reason"]   # the airport keeps its result
    rows[1].status = Status.INVALID                                              # a real NO-GO still wins
    assert overall(rows) == Status.INVALID
