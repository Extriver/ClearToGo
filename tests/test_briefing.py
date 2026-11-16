from datetime import datetime, timezone

from dispatch_assistant.parsers.briefing import split_briefing

REF = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)

TEXT = """
METAR LLBG 161120Z 29010KT 9999 FEW030 22/12 Q1014 NOSIG=
METAR LLBG 161150Z 29012KT 9999 FEW030 22/12 Q1014 NOSIG=
TAF LLBG 161100Z 1612/1718 29010KT 9999 FEW030
      BECMG 1618/1620 VRB03KT=
TAF AMD LCLK 161130Z 1612/1712 24010KT 9999 SCT025
TEMPO 1614/1618 4000 SHRA=

A1234/26 NOTAMN
Q) LLLL/QMRLC/IV/NBO/A/000/999/3200N03453E005
A) LLBG B) 2611160000 C) 2611200000
E) RWY 08/26 CLSD

B0010/26 NOTAMN
Q) LCCC/QICAS/I/NBO/A/000/999/3452N03336E025
A) LCLK B) 2611150000 C) 2611250000
E) ILS RWY 22 U/S
METAR LGAV 161150Z 03015KT CAVOK 18/05 Q1020=
SOME FREE TEXT HEADER
"""


def test_split_briefing():
    r = split_briefing(TEXT, ["LLBG", "LCLK"], REF)
    llbg, lclk = r.per_airport["LLBG"], r.per_airport["LCLK"]
    assert "161150Z" in llbg["metar"] and "161120Z" not in llbg["metar"]  # latest METAR used
    assert llbg["taf"].startswith("TAF LLBG") and "BECMG 1618/1620" in llbg["taf"]  # multi-line TAF joined
    assert "RWY 08/26 CLSD" in llbg["notam"] and "ILS RWY 22" not in llbg["notam"]
    assert lclk["taf"].startswith("TAF AMD LCLK") and "TEMPO" in lclk["taf"]
    assert "ILS RWY 22 U/S" in lclk["notam"] and lclk["metar"] == ""
    assert any("LGAV" in u for u in r.unassigned)  # not a flight airport - listed, not dropped
    assert any("FREE TEXT" in u for u in r.unassigned)
    assert any("latest" in n for n in r.notes)


def test_notam_for_two_airports():
    text = "A0001/26 NOTAMN\nQ) XXXX/QXXXX/IV/NBO/AE/000/999/\nA) LLBG LLER B) 2611160000 C) PERM\nE) TEST"
    r = split_briefing(text, ["LLBG", "LLER"], REF)
    assert r.per_airport["LLBG"]["notam"] and r.per_airport["LLER"]["notam"]


COMPANY = """BIKF -KEF - KEFLAVIK
01/19  10020 10/28  10056
SA 161830Z  07018KT 9999 BKN040 M01/M05 Q0996=
FT 161659Z  1618/1718 09018KT 9999 FEW040 TX02/1709Z
TNM03/1621Z
PROB40 TEMPO 1621/1711 -SHSN BKN012=

CYYR -YYR - GOOSE BAY
08/26  11052 15/33  9584
SA 161800Z  30010KT 15SM FEW030 FEW100 FEW240 BKN260 01/M05
A2985 RMK SC1AC1CC1CI6 DENSITY ALT -1389FT SLP110=
FT 161740Z  1618/1724 28008G18KT P6SM SCT020 BKN030 BKN120
TEMPO 1618/1621 BKN020 OVC120
FM162100 26008KT P6SM SCT020 BKN120
RMK NXT FCST BY 170000Z=
"""


def test_company_briefing_format():
    from dispatch_assistant.parsers.taf import parse_taf
    r = split_briefing(COMPANY, ["BIKF", "CYYR"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert not r.unassigned
    assert r.per_airport["BIKF"]["metar"].startswith("METAR BIKF 161830Z")
    assert r.per_airport["CYYR"]["metar"].endswith("SLP110=")  # continuation line joined
    t = parse_taf(r.per_airport["BIKF"]["taf"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert t.station == "BIKF" and not t.messages and [g.label for g in t.groups] == ["BASE", "PROB40 TEMPO"]
    t = parse_taf(r.per_airport["CYYR"]["taf"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert t.station == "CYYR" and not t.messages and [g.label for g in t.groups] == ["BASE", "TEMPO", "FM"]


def test_sa_ft_without_header_uses_default_station():
    from dispatch_assistant.parsers.briefing import normalize_briefing
    out = normalize_briefing("FT 161740Z 1618/1724 28008KT P6SM SCT020=", "CYYR")
    assert out.startswith("TAF CYYR 161740Z")


def test_runway_line_kept_for_airport():
    from dispatch_assistant.parsers.briefing import extract_runways, parse_runway_line
    r = split_briefing(COMPANY, ["BIKF", "CYYR"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert r.per_airport["CYYR"]["runways"] == "08/26 11052 15/33 9584"
    assert parse_runway_line(r.per_airport["CYYR"]["runways"]) == [("08", "26", 11052), ("15", "33", 9584)]
    text, rwys = extract_runways(COMPANY)
    assert rwys == {"BIKF": "01/19 10020 10/28 10056", "CYYR": "08/26 11052 15/33 9584"}
    assert "RUNWAYS" not in text and "TAF CYYR 161740Z" in text


def test_bare_taf_without_keyword_is_a_taf():
    from dispatch_assistant.parsers.taf import parse_taf
    text = ("KJFK 162030Z 1620/1724 30008KT P6SM FEW240 FM172200 27005KT P6SM SKC=\n"
            "KBOS 162030Z 1620/1724 25015G27KT P6SM BKN025\n"
            "BECMG 1714/1716 25015G27KT\n"
            "FM172100 25012G22KT P6SM BKN025 BKN060 TEMPO 1721/1724 P6SM\n"
            "-SHRASN BKN020\n"
            "RMK NXT FCST BY 170000Z=\n"
            "KBOS 162054Z 25012KT 10SM FEW040 05/M03 A2990=")
    ref = datetime(2026, 11, 16, 21, 0, tzinfo=timezone.utc)
    r = split_briefing(text, ["KJFK", "KBOS"], ref)
    assert r.per_airport["KJFK"]["taf"].startswith("TAF KJFK 162030Z 1620/1724")
    assert r.per_airport["KBOS"]["taf"].startswith("TAF KBOS") and "RMK NXT FCST" in r.per_airport["KBOS"]["taf"]
    assert r.per_airport["KBOS"]["metar"].startswith("KBOS 162054Z")  # bare METAR (no validity period) stays METAR
    t = parse_taf(r.per_airport["KJFK"]["taf"], ref)
    assert t.station == "KJFK" and not t.messages
