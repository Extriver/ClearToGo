"""Flight package import + Flight Summary (operator 2026-12-24). FICTIONAL package in the same layout as the planning
system's files: X*** demo airports, flight XY123, DMO aircraft, made-up points, NOTAMs and figures."""

from datetime import datetime, timezone

import pytest
from PySide6 import QtWidgets

from cleartogo.parsers import flight_package as fp

UTC = timezone.utc
STAMP = "XY123_23DEC2026_(23DEC_{t})"

OFP = """          OPERATIONAL FLIGHTPLAN PG 1/5  PRTD 23DEC26 2214.34
XY123 /1          23DEC26   XAAA/XAA  2230 VRNT 3 RTNG MR2
DMOAB            DMOT01    XBBB/XBB  1100   VIA    OPT RANDOM
XY123                                12:30  FC 231800 241800

REMARKS
DISPATCH RELEASE
--
MEL: 33-21-01A//25-20-05A

ZFM   132412  170000 S
TOM   210812  233000 S

STANDARD

TAXI       600
-XBBB    64160  12:01
CONT5     3210   0:36
-XCCC     3150   0:38
FR        2070   0:30
MINBL    73630  13:47

CRITICAL FUEL SCENARIO        APPL RULE ETOPS 60/180 TAS 410/410
FICTA1 60MIN N62 35.4/W037 31.5
ALTN  GCD   FL   WIND    TMP   RF/SRP    MINF    TME     WX WNDW
XDDD  412   100  116/011 M14    32920    9449   1.12   0620-0844
RMK MINF INCL APU / ENG ANTI ICE 3.0 PC

AW     PSN               DST   MT  TM ETO  ATO  FL   WIND
R04    *XAAA 120 F       0  000  0
       DEMO DEPARTURE   5246
SID: FICT1A FICTA RW04
       FICTA             8  256  3               CLB
       3159N03445E   5238
Q99    FICTB            77  349 10
       3349N03405E   5105
DCT    *6430N          900  301 99
       6400N03000W    2000
DCT    FICTC            74  056 13
       4117S07258W    133
       FCT D110.00       9  100  2
       FICTION
STAR   *XBBB            20  100  4
       DEMO DESTINATION
DCT    FICTD            30  090  5
       4000N07000W     100
"""

ETOP = """$B
CRITICAL FUEL SCENARIO        APPL RULE ETOPS 60/180 TAS 410/410
FICTA1 60MIN N62 35.4/W037 31.5
ALTN  GCD   FL   WIND    TMP   RF/SRP    MINF    TME     WX WNDW
XDDD  412   100  116/011 M14    32920    9449   1.12   0500-0700
B
"""

AFP = """$B
(FPL-XY123-IS
-DMOT/H-SDE2E3FGHIJ3J5M1RWXY/LB1D1
-XAAA2230
-N0461F360 FICTA Q99 FICTB DCT 64N030W DCT FICTC
-XBBB1201 XCCC
-PBN/A1B1 DOF/261223 EET/XFIA0130 XFIB0600)
"""

MET = """                                                                             Dispatch MET
23DEC26 XY123 XAAA - XBBB                                                       page 1/2
_________________________________________________________________________________________

XAAA -XAA - DEMO DEPARTURE
SA 231820Z  VRB02KT CAVOK 17/11 Q1017 NOSIG=
FT 231702Z  2318/2418 VRB03KT CAVOK=

XBBB -XBB - DEMO DESTINATION
SA 231751Z  15019G28KT 10SM SCT041 BKN075 15/11 A3024=
FT 231720Z  2318/2424 14013KT P6SM BKN035
FM240600 15020G33KT 3/4SM +RA BR OVC005 WS020/16055KT=

XFIB -    - DEMO FIR
WS 231709Z  1 VALID 240500/240900 XFIB-
XFIB DEMO FIR SEV TURB FCST WI N5000 W03000 - N5500 W03000
FL300/380 MOV E 10KT NC=

XFIB -    - DEMO FIR
WS 231709Z  1 VALID 240500/240900 XFIB-
XFIB DEMO FIR SEV TURB FCST WI N5000 W03000 - N5500 W03000
FL300/380 MOV E 10KT NC=

XFIC -    - OTHER FIR
WA 231524Z  2 VALID 231600/232000 XFIC-
XFIC OTHER FIR MOD ICE FCST FL130/220 NC=
"""

NOTAM = """Official Pilot Briefing                                                              Page 1/3
                                                                                         Trans ID: 1
XY123 23DEC26 DMOAB DMOT01 XAAA 2230 XBBB 1100+              Creation Time: 23.12.2026 18:51UTC

GENERAL INFORMATION

    HANDLING AGENT                                              XYZ 00016/26 (15 SEP 26)

          *13 SEP 2026 00:00-01 JUN 2037 00:00*
          COMPANY NOTICE - PASSWORD DEMO1234

AERODROME INFORMATION

 XBBB / XBB

                                                                   *XBBBA5475/26 (22 DEC 26)

          *22 DEC 2026 20:02-26 DEC 2026 17:30*
          RWY 14/32 CLSD EXC TAX

    HANDLING AGENT                                              XYZ 00079/08 (01 JAN 08)

          *01 JAN 2008 00:00-01 JUN 2037 00:00*
          COMPANY TEXT THAT MUST NOT JOIN THE NOTAM ABOVE

                                                                   XBBBA6000/26 (20 DEC 26)

          *20 DEC 2026 10:00-21 DEC 2026 10:00*
          RWY 04 CLSD

                                                                   XBBBA6001/26 (20 DEC 26)

          *20 DEC 2026 10:00-05 JAN 2027 10:00*
          RWY 13L PAPI U/S

 XCCC / XCC

    A/D XCCC                                                    XCCXA0720/26 (23 DEC 26)

          *23 DEC 2026 12:00-30 DEC 2026 12:00*
          AD CLSD

 XDDD / XDD

    SNOWTAM                                                     XDDD 1286/26 (23 DEC 26)

          *23 DEC 2026 17:08-24 DEC 2026 01:08*
          12231707 10 1/1/1 100/100/100 NR/NR/NR ICE/ICE/ICE 55

ENROUTE INFORMATION

 XFIB / DEMO FIR

                                                                    XFIBA1194/26 (17 DEC 26)

          *17 DEC 2026 12:47-06 JAN 2027 23:59*
          ATS RTE Q99 FICTA - FICTB CLSD

                                                                    XFIBA1195/26 (17 DEC 26)

          *17 DEC 2026 12:47-06 JAN 2027 23:59*
          DME OTHER U/S
"""

WIND = """$B
    WINDS AND TEMP SUMMARY  XY123  PG 1/2 PRTD  23DEC26 1852.05UTC

DESCENT WINDS

FL300     234/081
FL050     180/060

ENROUTE WINDS

WAYPT    FL   TEMP   FILED     310        350        370        390
FICTA                       262/51M44  262/59M54  266/62M59  270/65M62
TOC      360  M57   262/62  252/50M45  260/60M54  262/65M60  266/70M63
FICTB    380  M63   234/101 222/85M49  234/104M58 234/102M62 236/97M63
"""

TRACK = """$B
NAT-1/3 TRACKS FLS 340/400 INCLUSIVE
DEC 24/0100Z TO DEC 24/0800Z
S DEMOA 49/50 52/40 54/30 55/20 DEMOB DEMOC
EAST LVLS 340 350 360
"""

MSG = "XY123 DEMO MESSAGE TO THE CREW\nCHECK THE SNOWTAM AT XDDD"


def _pdf(path, text):
    import fitz
    doc = fitz.open()
    doc.new_page().insert_text((40, 60), text)
    doc.save(str(path))
    doc.close()


@pytest.fixture
def package(tmp_path):
    d = tmp_path / "XY123"
    d.mkdir()
    for kind, text, t in (("OFP", OFP, "2214"), ("ETOP", ETOP, "1852"), ("AFP12", AFP, "1850"), ("MET", MET, "1851"),
                          ("NOTAM", NOTAM, "1851"), ("WIND", WIND, "1852"), ("TRACK", TRACK, "1852"),
                          ("MSG", MSG, "1900")):
        (d / f"{kind}_{STAMP.format(t=t)}.txt").write_text(text, encoding="utf-8")
    _pdf(d / "SIG_DEMO05 0000 24DEC26_XY123.pdf", "PROGNOSTIC CHART DEMO")
    _pdf(d / "SIG_DEMO05 0000 24DEC26_XY123 (1).pdf", "PROGNOSTIC CHART DEMO")    # the same chart twice
    _pdf(d / "GRAPH_demo.pdf", "WX:24DEC 04:44 UTC FL390")
    (d / "notes.txt").write_text("not a package document", encoding="utf-8")
    return d


def test_files_are_classified_by_name_then_text():
    assert fp.classify("OFP_XY123_x.PDF") == "OFP"
    assert fp.classify("AFP12_XY123.pdf") == "AFP"
    assert fp.classify("scan.pdf", "....  Official Pilot Briefing  ....") == "NOTAM"
    assert fp.classify("scan.pdf", "nothing known") == ""
    assert fp.printed_time("OFP_XY123_23DEC2026_(23DEC_2214).PDF") == datetime(2026, 12, 23, 22, 14, tzinfo=UTC)
    assert fp.printed_time("OFP_XY123_02JAN2027_(31DEC_2214).PDF").year == 2026   # printed the year before


def test_package_is_read(package):
    pkg = fp.read_package([str(package)])
    f = pkg.flight
    assert (f["number"], f["dep"], f["dest"], f["reg"], f["type"], f["block"]) == \
        ("XY123", "XAAA", "XBBB", "DMOAB", "DMOT01", "12:30")
    assert f["std_dt"] == datetime(2026, 12, 23, 22, 30, tzinfo=UTC)
    assert f["sta_dt"] == datetime(2026, 12, 24, 10, 31, tzinfo=UTC) and f["fpl_alts"] == ["XCCC"]
    assert pkg.fir_entry["XFIB"] == datetime(2026, 12, 24, 4, 30, tzinfo=UTC)
    assert ("MINBL", "73630", "13:47") in pkg.fuel and ("XCCC", "3150", "0:38") in pkg.fuel
    assert pkg.masses[0] == ("ZFM", "132412", "170000") and pkg.mel == ["33-21-01A", "25-20-05A"]
    assert "DISPATCH RELEASE" in pkg.remarks
    # EDTO table from the newest of OFP (22:14) / ETOP (18:52)
    assert pkg.edto_source.startswith("OFP_") and pkg.edto.airports[0].window_from == "0620"
    assert pkg.message.startswith("XY123 DEMO MESSAGE")
    assert any("notes.txt: not recognised" in p for p in pkg.problems)
    assert [p for p in pkg.problems if "notes.txt" not in p] == []


def test_met_airports_and_sigmets(package):
    pkg = fp.read_package([str(package)])
    assert set(pkg.airport_wx) == {"XAAA", "XBBB"} and "Dispatch MET" not in pkg.taf_text
    assert pkg.airport_wx["XBBB"]["taf"].startswith("231720Z 2318/2424")
    hl = fp.weather_highlights(pkg.airport_wx["XBBB"]["taf"], pkg.airport_wx["XBBB"]["metar"])
    assert hl[:3] == ["gusts up to 33 kt", "wind shear WS020/16055KT", "visibility down to 3/4 SM"]
    assert "ceiling down to 500 ft" in hl
    assert [s.fir for s in pkg.sigmets] == ["XFIB", "XFIC"]          # the SIGMET listed twice is shown once
    sig = {s.fir: s for s in pkg.sigmets}
    assert (sig["XFIB"].kind, sig["XFIB"].phenomenon, sig["XFIB"].levels) == ("SIGMET", "SEV TURB", "FL300/380")
    assert sig["XFIC"].kind == "AIRMET"
    std = pkg.flight["std_dt"]
    assert fp.sigmet_timing(sig["XFIB"], pkg.fir_entry.get("XFIB"), std).startswith("VALID when the flight enters")
    assert fp.sigmet_timing(sig["XFIC"], None, std) == "ends 2000Z, before departure"


def test_notams_closures_route_and_snowtam(package):
    pkg = fp.read_package([str(package)])
    ids = {n.nid: n for n in pkg.closures}
    assert ids["XBBBA5475/26"].why == "runway / aerodrome closure"
    assert ids["XBBBA6001/26"].why == "approach / lighting aid out of service"
    assert "XBBBA6000/26" not in ids                       # ended before the flight
    assert ids["XCCXA0720/26"].where == "XCCC"              # labelled header ('A/D XCCC') is read
    assert "COMPANY TEXT" not in ids["XBBBA5475/26"].text   # a company item ends the NOTAM before it
    assert [(n.nid, n.why) for n in pkg.route_notams] == [("XFIBA1194/26", "CLOSURE - route: FICTA, FICTB, Q99")]
    assert "XFIB" in pkg.route_firs
    assert "(SNOWTAM 1286" in pkg.notam_text and "ICE/ICE/ICE" in pkg.notam_text
    assert "PASSWORD" not in pkg.notam_text and all("PASSWORD" not in n.text for n in pkg.closures)


def test_winds_tracks_and_charts(package):
    pkg = fp.read_package([str(package)])
    assert pkg.descent_winds == [("300", "234/081"), ("050", "180/060")]
    assert fp.wind_extremes(pkg.winds) == ["strongest filed wind 234/101 kt at FICTB (FL380)",
                                           "lowest temperature -63 C at FICTB (FL380)"]
    assert pkg.nat_tracks == [("S", "DEMOA 49/50 52/40 54/30 55/20 DEMOB DEMOC")]
    kinds = [(c.kind, c.title) for c in pkg.charts]
    assert kinds == [("SIGWX", "SIGWX DEMO05 valid 24 Dec 0000Z"), ("WIND", "Wind chart FL390 at 24DEC 04:44Z")]


def test_missing_documents_are_reported(tmp_path):
    (tmp_path / f"WIND_{STAMP.format(t='1852')}.txt").write_text(WIND, encoding="utf-8")
    pkg = fp.read_package([str(tmp_path)])
    assert {"no OFP file in the package", "no AFP file in the package", "no MET file in the package",
            "no NOTAM file in the package"} <= set(pkg.problems)
    assert fp.read_package([str(tmp_path / "none")]).problems == ["no flight package file found"]


# ------------------------------------------------------------------------------------------------ UI
@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_import_fills_the_flight_and_opens_the_summary(qapp, tmp_path, monkeypatch, package):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    pkg = p.import_flight_package([str(package)], ask=False, calculate=False)
    assert p.flight_no.text() == "XY123" and p.dep.text() == "XAAA" and p.dest.text() == "XBBB"
    assert "XCCC" in [i for i, _r in p._flight_airports()]
    rows = {r[0]: r for r in p._edto_rows(raw=True)}
    assert rows["XDDD"][2:] == ("0620", "0844")
    assert "FT 231720Z" in p.wx.toPlainText() and "(SNOWTAM 1286" in p.notam_box.toPlainText()
    assert p.summary_btn.isEnabled() and p.flow_state()["package"] == [str(package)]
    dlg = p.open_summary()
    tabs = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert tabs == ["Overview", "Message", "Weather", "SIGWX (1)", "Winds", "Wind / route charts", "Closures (4)",
                    "NAT tracks"]
    dlg.close()
    assert pkg.flight["number"] == "XY123"
    p.new_flight(confirm=False, open_drawer=False)
    assert not p.summary_btn.isEnabled()


def test_ofp_route_log_gives_the_real_route(package):
    """Every route log point with its printed position, departure to destination (the alternate leg is not used);
    navaids printed without a position are left out."""
    pkg = fp.read_package([str(package)])
    names = [p[0] for p in pkg.route_points]
    assert names == ["FICTA", "FICTB", "64N030W", "FICTC"]
    fa = pkg.route_points[0]
    assert fa[1] == "" and abs(fa[2] - (31 + 59 / 60)) < 1e-9 and abs(fa[3] - (34 + 45 / 60)) < 1e-9
    assert pkg.route_points[1][1] == "Q99"
    fc = pkg.route_points[3]
    assert fc[2] < 0 and fc[3] < 0  # S / W


def test_map_finds_the_route_in_the_packages_folder(package):
    """The Map draws a flight plan on its own: the route comes from the package OFP whose own flight number,
    departure and destination match (file names may carry the number in another form)."""
    from cleartogo.data.package_inbox import ofp_route_for
    root = package.parent
    assert [p[0] for p in ofp_route_for(root, "XY123", "XAAA", "XBBB")] == ["FICTA", "FICTB", "64N030W", "FICTC"]
    assert ofp_route_for(root, "XY123", "XAAA", "XCCC") == []   # other destination
    assert ofp_route_for(root, "XY999", "XAAA", "XBBB") == []   # other flight
    assert ofp_route_for(root / "missing", "XY123", "XAAA", "XBBB") == []
