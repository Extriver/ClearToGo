from datetime import datetime, timezone

from cleartogo.parsers.briefing import split_briefing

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
    from cleartogo.parsers.taf import parse_taf
    r = split_briefing(COMPANY, ["BIKF", "CYYR"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert not r.unassigned
    assert r.per_airport["BIKF"]["metar"].startswith("METAR BIKF 161830Z")
    assert r.per_airport["CYYR"]["metar"].endswith("SLP110=")  # continuation line joined
    t = parse_taf(r.per_airport["BIKF"]["taf"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert t.station == "BIKF" and not t.messages and [g.label for g in t.groups] == ["BASE", "PROB40 TEMPO"]
    t = parse_taf(r.per_airport["CYYR"]["taf"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert t.station == "CYYR" and not t.messages and [g.label for g in t.groups] == ["BASE", "TEMPO", "FM"]


def test_sa_ft_without_header_uses_default_station():
    from cleartogo.parsers.briefing import normalize_briefing
    out = normalize_briefing("FT 161740Z 1618/1724 28008KT P6SM SCT020=", "CYYR")
    assert out.startswith("TAF CYYR 161740Z")


def test_runway_line_kept_for_airport():
    from cleartogo.parsers.briefing import extract_runways, parse_runway_line
    r = split_briefing(COMPANY, ["BIKF", "CYYR"], datetime(2026, 11, 16, 19, 0, tzinfo=timezone.utc))
    assert r.per_airport["CYYR"]["runways"] == "08/26 11052 15/33 9584"
    assert parse_runway_line(r.per_airport["CYYR"]["runways"]) == [("08", "26", 11052), ("15", "33", 9584)]
    text, rwys = extract_runways(COMPANY)
    assert rwys == {"BIKF": "01/19 10020 10/28 10056", "CYYR": "08/26 11052 15/33 9584"}
    assert "RUNWAYS" not in text and "TAF CYYR 161740Z" in text


def test_bare_taf_without_keyword_is_a_taf():
    from cleartogo.parsers.taf import parse_taf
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


PILOT_BRIEFING = """Official Pilot Briefing  Trans ID: 000000
  TST001 17NOV26 4XTST 330243 KJFK 1930 LLBG 0610+

GENERAL INFORMATION

  COMPANY ITEM  ISR 00001/26 (01 NOV 26)
*01 NOV 2026 00:00-01 JUN 2037 00:00*
COMPANY TEXT - NOT A NOTAM

AERODROME INFORMATION

KJFK / JFK



     KJFKA9159/26 (17 NOV 26)


*17 NOV 2026 12:08-17 NOV 2026 21:00*
RWY 13L/31R CLSD




LLBG / TLV

     *LLADA0904/26 (16 NOV 26)
*16 NOV 2026 20:00-18 NOV 2026 09:00*
D)16 2000-2359, 17 0001-0300 0500-0900 2000-2359, 18 0001-0300
0500-0900
E)RWY 12 CLSD FOR TKOF ONLY, EXC RWY INT DUE CRANE.
     LLADA0895/26 (12 NOV 26)
*18 NOV 2026 04:00-18 NOV 2026 12:00*
RWY 08/26 CLSD EXC RWY INT, DUE WIP.

ENROUTE INFORMATION

     KZNYA1234/26 (17 NOV 26)
*17 NOV 2026 00:00-18 NOV 2026 00:00*
AIRSPACE ITEM - NOT AN AERODROME NOTAM
"""


def test_pilot_briefing_notams_assigned_by_aerodrome_section():
    from cleartogo.parsers.briefing import convert_pilot_briefing, is_pilot_briefing
    from cleartogo.parsers.notam import NotamCategory, parse_notams
    assert is_pilot_briefing(PILOT_BRIEFING)
    conv, n = convert_pilot_briefing(PILOT_BRIEFING)
    assert n == 3 and "COMPANY TEXT" not in conv and "AIRSPACE ITEM" not in conv
    r = split_briefing(PILOT_BRIEFING, ["KJFK", "LLBG"], datetime(2026, 11, 17, 14, 0, tzinfo=timezone.utc))
    assert any("3 aerodrome NOTAM" in x for x in r.notes)
    jfk = parse_notams(r.per_airport["KJFK"]["notam"])
    assert [x.notam_id for x in jfk] == ["A9159/26"] and jfk[0].category == NotamCategory.RUNWAY_CLOSURE
    tlv = {x.notam_id: x for x in parse_notams(r.per_airport["LLBG"]["notam"])}
    # issued by LLAD but listed under LLBG -> belongs to LLBG; schedule (D) kept
    a = tlv["A0904/26"]
    assert a.locations == ["LLBG"] and a.start == datetime(2026, 11, 16, 20, 0, tzinfo=timezone.utc)
    assert a.end == datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc) and a.schedule.startswith("16 2000-2359")
    # closed for take-off only: not a landing closure -> restriction for review
    assert a.category == NotamCategory.RUNWAY_OTHER and a.requires_manual_review
    assert tlv["A0895/26"].category == NotamCategory.RUNWAY_CLOSURE and tlv["A0895/26"].runways == ["08", "26"]
    # text that is not a pilot briefing is not touched
    assert convert_pilot_briefing("TAF KJFK 162030Z 1620/1724 30008KT P6SM FEW240=")[1] == 0


# ------------------------------------------------------------------ audit 2026-11-22: full briefing package

PACKAGE = """                                                                             Dispatch MET
17NOV26 DMO563 XDMA - XDMB                                                        page 1/1

XDMA -DMA - DEMO ALPHA
09/27  9094
SA 170350Z  15004KT 9999 BKN018 23/18 Q1013 NOSIG=
FT 162313Z  1700/1724 VRB04KT 9999 SCT020
TEMPO 1700/1707 BKN017=

XDMB -DMB - DEMO BRAVO
12/30  12467
FT 162300Z  1700/1724 VRB03KT 9999 FEW025=

XDMB -DMB - DEMO BRAVO
12/30  12467
FT 170500Z  1706/1806 05012KT 9999 FEW030=

                                                                                        Page 9
Official Pilot Briefing                                                               Page 1/2
                                                                                         Trans ID: 163436
DMO563 17NOV26 DMOAA 32023N XDMA 0700 XDMB 0915               Creation Time: 17.11.2026 04:01UTC

AERODROME INFORMATION
XDMA / DMA
     *XDZZA0468/26 (10 NOV 26)
*10 NOV 2026 06:47-30 NOV 2026 23:59*
E)ILS RWY 09 ON TEST DUE TO FLIGHT CALIBRATION.


                                                                                        Page 10
Official Pilot Briefing                                                               Page 2/2
                                                                                         Trans ID: 163436
DMO563 17NOV26 DMOAA 32023N XDMA 0700 XDMB 0915               Creation Time: 17.11.2026 04:01UTC


             ACTUAL PERIOD TO BE PROVIDED BY ATC.
XDMB / DMB
     *XDZZA0500/26 (10 NOV 26)
*10 NOV 2026 06:47-30 NOV 2026 23:59*
E)RWY 12/30 CLSD
ENROUTE INFORMATION
     *XDZZA0999/26 (10 NOV 26)
*10 NOV 2026 06:47-30 NOV 2026 23:59*
E)AIRSPACE RESERVATION
"""


def test_full_briefing_package_keeps_weather_and_notams():
    """A package with the weather pages AND the pilot briefing: each airport gets its latest TAF, its runway line
    and its aerodrome NOTAMs; the page header repeated on every page is not NOTAM text (FICTIONAL airports)."""
    from cleartogo.parsers.notam import parse_notams
    ref = datetime(2026, 11, 17, 6, 0, tzinfo=timezone.utc)
    res = split_briefing(PACKAGE, ["XDMA", "XDMB"], ref)
    a, b = res.per_airport["XDMA"], res.per_airport["XDMB"]
    assert a["taf"].startswith("TAF XDMA 162313Z") and "TEMPO 1700/1707 BKN017" in a["taf"]
    assert b["taf"].startswith("TAF XDMB 170500Z")  # the later of the two
    assert any("XDMB: 2 TAFs" in n for n in res.notes)
    assert a["runways"] == "09/27 9094" and b["runways"] == "12/30 12467"
    na, nb = parse_notams(a["notam"]), parse_notams(b["notam"])
    assert [n.notam_id for n in na] == ["A0468/26"] and [n.notam_id for n in nb] == ["A0500/26"]
    text = " ".join(na[0].text.split())
    assert text == "ILS RWY 09 ON TEST DUE TO FLIGHT CALIBRATION. ACTUAL PERIOD TO BE PROVIDED BY ATC."
    assert "TRANS ID" not in a["notam"].upper() and "PILOT BRIEFING" not in a["notam"].upper()
    assert not res.unassigned  # flight plan / header text of the package is not reported line by line


def test_newest_taf_that_covers_the_period_is_used():
    """Operator 2026-12-26: a TAF downloaded after the departure time (valid from the next day) must not replace the
    briefing TAF that covers the departure."""
    from datetime import timedelta
    from cleartogo.core.models import Flight
    from cleartogo.engine.windows import taf_periods
    from cleartogo.rules.library import default_rules
    from cleartogo.rules.rule import RuleSet
    old = "TAF XAAA 251102Z 2512/2612 28008KT CAVOK="
    new = "TAF XAAA 252302Z 2600/2624 VRB03KT 8000 SCT015="
    ref = datetime(2026, 12, 25, 13, tzinfo=timezone.utc)
    std = datetime(2026, 12, 25, 14, tzinfo=timezone.utc)
    text = old + "\n\n" + new
    # without periods: the newest (unchanged behaviour)
    assert split_briefing(text, ["XAAA"], ref).per_airport["XAAA"]["taf"] == new
    fl = Flight(flight_number="XY123", flight_date=std.date(), departure="XAAA", destination="XBBB", etd=std, eta=std + timedelta(hours=4))
    periods = taf_periods(fl, RuleSet(default_rules()))
    assert periods["XAAA"][0] == std
    res = split_briefing(text, ["XAAA"], ref, periods)
    assert res.per_airport["XAAA"]["taf"] == old
    assert any("newest one valid for the assessed period" in n for n in res.notes)
    # a departure the next day: the newer TAF covers it and is used
    late = std + timedelta(hours=20)
    periods = {"XAAA": (late, late + timedelta(minutes=1))}
    assert split_briefing(text, ["XAAA"], ref, periods).per_airport["XAAA"]["taf"] == new
    # no TAF covers the period: the newest, as before (the checks then report it)
    far = std + timedelta(days=3)
    assert split_briefing(text, ["XAAA"], ref, {"XAAA": (far, far)}).per_airport["XAAA"]["taf"] == new
