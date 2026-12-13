"""NOTAM decoder (operator 2026-12-13): plain language for reading only, the original kept unchanged; runway and
aerodrome closures in red. FICTIONAL NOTAMs."""

import os
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from cleartogo.parsers.notam import parse_notam  # noqa: E402
from cleartogo.parsers.notam_decode import decode, decode_schedule, decode_text  # noqa: E402



@pytest.fixture(scope="module")
def qapp():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


NOW = datetime(2026, 12, 13, 13, 0, tzinfo=timezone.utc)
RWY = ("A0201/26 NOTAMN\nQ) XDZZ/QMRLC/IV/NBO/A/000/999/3200N03454E005\nA) XDMA B) 2612100000 C) 2612200000\n"
       "D) DAILY 2200-0600\nE) RWY 09/27 CLSD DUE TO MAINT")
AD = ("E0512/26 NOTAMN\nQ) XDZZ/QFALC/IV/NBO/A/000/999/3115N03430E005\nA) XDMC B) 2612130000 C) 2612200600 EST\n"
      "E) AD CLSD TO ALL TFC EXC EMERG DUE TO RWY RESURFACING WIP")
ILS = ("B0455/26 NOTAMN\nQ) XDZZ/QICAS/I/NBO/A/000/999/3130N03500E025\nA) XDMB B) 2612121100 C) 2612151100 EST\n"
       "E) ILS RWY 12 U/S")
CNL = "A0203/26 NOTAMC A0190/26\nQ) XDZZ/QOBXX/IV/M/A/000/005/3200N03454E005\nA) XDMA B) 2612131100\nE) CRANE REMOVED"


def test_q_code_text_and_details_in_plain_language():
    d = decode(ILS, NOW, {"XDMB": "Demo Bravo"}.get)
    assert d.subject == "instrument landing system (ILS)" and d.condition == "unserviceable"
    assert d.plain_text == "ILS RWY 12 unserviceable" and d.title == "ILS RWY 12 unserviceable"
    assert ("ILS", "instrument landing system") in d.glossary and d.chip == "IN FORCE"
    lines = dict(d.lines)
    assert lines["Airport / location"] == "XDMB (Demo Bravo)" and lines["Traffic"] == "IFR"
    assert lines["Area"] == "31°30'N 35°00'E, radius 25 NM" and lines["Levels"] == "all levels"
    assert "(estimated)" in lines["Valid"] and d.when_status.startswith("in force now")


def test_the_original_is_never_changed():
    n = parse_notam(AD)
    before = n.raw
    decode(n, NOW)
    assert n.raw == before and n.text == "AD CLSD TO ALL TFC EXC EMERG DUE TO RWY RESURFACING WIP"


def test_unknown_words_are_kept_as_written_and_reported_never_guessed():
    words, unknown = decode_text("RWY 09 CLSD DUE TO ZXQW BLAH")
    text = "".join(w.text for w in words)
    assert "ZXQW" in text and "BLAH" in text and unknown == ["ZXQW", "BLAH"]
    assert not any(w.known for w in words if w.original in ("ZXQW", "BLAH"))
    words, unknown = decode_text("TWY B BTN TWY B2 AND B4 CLSD DUE TO CONSTRUCTION")
    assert "".join(w.text for w in words) == "TWY B between TWY B2 and B4 closed due to construction"
    assert unknown == []
    assert "".join(w.text for w in decode_text("CRANE 450M S OF THR RWY 27, HGT 180FT AMSL")[0]) == \
        "Crane 450 m south of THR RWY 27, height 180 ft AMSL"


def test_unknown_q_code_is_said_not_guessed():
    d = decode("X1/26 NOTAMN Q) XDZZ/QZZZZ/IV/NBO/A/000/999/ A) XDMA B) 2612100000 C) 2612200000 E) TEXT", NOW)
    assert not d.q_known and "not in the decoder's ICAO list" in dict(d.lines)["Subject (Q-code)"]


def test_daily_schedule_decides_in_force_now():
    assert decode(RWY, NOW).when_status.startswith("valid, not active now - next active at 22:00 UTC today")
    assert decode(RWY, NOW.replace(hour=23)).when_status.startswith("in force now (scheduled period ends in 7 h")
    assert decode(RWY, NOW.replace(hour=3)).when_status.startswith("in force now")
    assert decode_schedule("MON-FRI 0600-1800") == "Monday to Friday 06:00-18:00 UTC"
    assert decode_schedule("DAILY 2200-0600") == "Every day 22:00-06:00 UTC"


def test_cancellation_says_what_it_cancels():
    d = decode(CNL, NOW)
    assert d.title == "Cancels A0190/26 - crane removed" and d.chip == "CANCELLATION"


def test_closures_are_red_in_the_decoder(qapp):
    from cleartogo.ui.notam_decoder import NotamDecoderDialog, decoded_html, is_closure
    dlg = NotamDecoderDialog("\n\n".join([RWY, ILS, AD, CNL]), focus_id="E0512/26", now=NOW)
    assert [is_closure(d) for d in dlg.decoded] == [True, False, True, False]
    assert dlg.current.notam.notam_id == "E0512/26"  # opened at the NOTAM asked for
    text = dlg.view.toPlainText()
    assert "AD CLSD TO ALL TFC EXC EMERG" in text  # original as received
    assert "Aerodrome closed to all traffic except emergency" in text  # plain language
    assert "CLOSED" in decoded_html(dlg.decoded[0]) and "CLOSED" not in decoded_html(dlg.decoded[1])
    assert "\u25cf" in dlg.list.itemWidget(dlg.list.item(0)).text()
    assert "\u25cf" not in dlg.list.itemWidget(dlg.list.item(1)).text()
    assert decode(RWY, NOW).title == "RWY 09/27 closed" and decode(AD, NOW).title == "Aerodrome closed"
    assert "ORIGINAL NOTAM" in text.upper() and "Every day 22:00-06:00 UTC" in decoded_html(dlg.decoded[0])
    dlg.close()


def test_closures_red_in_the_notam_list_and_decode_link_only_in_the_program():
    from cleartogo.reports.html_report import _notam_rows
    rows = [{"id": "A0201/26", "label": "RUNWAY CLOSED", "validity": "", "possible": False, "text": "RWY 09/27 CLSD",
             "closure": True},
            {"id": "B0455/26", "label": "ILS / LOC / GP", "validity": "", "possible": False, "text": "ILS RWY 12 U/S"}]
    html = _notam_rows(rows, "var(--accent)", False)
    first, second = html.split("<tr")[1:3]
    assert "var(--invalid_bg)" in first and "color:var(--invalid)" in first
    assert "var(--invalid" not in second
    assert "decode:" not in html  # exported report: no program link
    assert html.count("decode:") == 0 and _notam_rows(rows, "x", False, decode=True).count("decode:") == 2


def test_notam_page_decode_button(qapp):
    from cleartogo.ui.pages.notam import NotamPage
    p = NotamPage(None, None)
    p.input.setPlainText(RWY + "\n\n" + ILS)
    p.analyse()
    p.table.selectRow(1)
    dlg = p.decode()
    assert dlg.current.notam.notam_id == "B0455/26" and len(dlg.decoded) == 2
    dlg.close()


def test_runway_pairs_and_sentence_case():
    from cleartogo.parsers.notam_decode import runway_pairs
    assert runway_pairs(["09", "27", "12"]) == ["09/27", "12"] and runway_pairs(["03L", "21R"]) == ["03L/21R"]
    words, _ = decode_text("RWY 09 CLSD. TWY A CLSD")
    assert "".join(w.text for w in words) == "RWY 09 closed. TWY A closed"
    assert "".join(w.text for w in decode_text("ACFT ABV FL100 PPR")[0]) == "Aircraft above FL100 PPR"


def test_closures_red_on_the_notam_page(qapp):
    from cleartogo.palette import c
    from cleartogo.ui.pages.notam import NotamPage
    p = NotamPage(None, None)
    p.input.setPlainText(RWY + "\n\n" + ILS)
    p.analyse()
    ids = [p.items[r].notam.notam_id for r in range(p.table.rowCount())]
    red = {ids[r]: p.table.item(r, 0).background().color().name().upper() == c("invalid_bg").upper()
           for r in range(p.table.rowCount())}
    assert red == {"A0201/26": True, "B0455/26": False}
