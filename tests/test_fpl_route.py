"""EDTO map route from a pasted ATC flight plan (operator 2026-11-18).

Waypoint names / coordinates in the learning tests are FICTIONAL test values (TSTAA...), except real ICAO codes used
for the bundled airport lookup and the bundled navaid list (BOS, ORW).
"""

import os
import zipfile

import pytest

from cleartogo.edto_map.route import (WaypointStore, parse_fpl, parse_latlon,
                                               parse_ofp_coordinates, resolve)

FPL = """(FPL-ISR971-IS
-A332/H-SE1E2E3HJ2J3J5M1VYDGILORWXP2Z/LB1D1
-LLBG2230
-N0459F340 TSTAA/N0459F340 W13 TSTBB DCT TSTCC/N0458F360 UL619
 TSTDD UL620 TSTEE DCT 60N020W DCT 5930N03000W/M080F400 DCT
 TSTFF/N0464F400 DCT BOS DCT ORW DCT
-KJFK1139 KBOS
-PBN/A1B1 DOF/261117 REG/4XBAK RALT/BIKF CYYT RMK/PAX CHARTER-OCC)"""

OFP = """<FlightPlan xmlns="http://aeec.aviation-ia.net/633"><Waypoints>
<Waypoint countryICAOCode="LL" sequenceId="2" waypointId="TSTAA"><Coordinates longitude="1" latitude="1">N03232.6 E03413.8</Coordinates></Waypoint>
<Waypoint sequenceId="3" waypointId="TSTBB"><Coordinates>N3349.0 E03405.0</Coordinates></Waypoint>
</Waypoints></FlightPlan>"""


def test_parse_fpl_fields_and_route():
    r = parse_fpl(FPL)
    assert (r.callsign, r.aircraft, r.departure, r.destination) == ("ISR971", "A332", "LLBG", "KJFK")
    assert r.alternates == ["KBOS"] and r.enroute_alternates == ["BIKF", "CYYT"]
    assert (r.dof, r.registration) == ("261117", "4XBAK") and not r.errors
    names = [i.name for i in r.items]
    assert names == ["LLBG", "TSTAA", "TSTBB", "TSTCC", "TSTDD", "TSTEE", "60N020W", "5930N03000W", "TSTFF", "BOS",
                     "ORW", "KJFK"]
    vias = {i.name: i.via for i in r.items}
    assert vias["TSTBB"] == "W13" and vias["TSTDD"] == "UL619" and vias["TSTEE"] == "UL620" and vias["ORW"] == "DCT"
    from cleartogo.data.fleet import family_of_type
    assert family_of_type(r.aircraft, ["A320", "A330"]) == "A330" and family_of_type("A20N", ["A320", "A330"]) == "A320"
    assert family_of_type(r.aircraft, ["B737"]) == ""  # only this computer's fleet
    assert family_of_type("B38M", ["B737", "B787"]) == "B737" and family_of_type("B789", ["B737", "B787"]) == "B787"


def test_parse_fpl_rejects_text_without_flight_plan():
    assert parse_fpl("hello").errors


@pytest.mark.parametrize("tok,expected", [
    ("60N020W", (60.0, -20.0)), ("5930N03000W", (59.5, -30.0)), ("4620N07805W", (46.33333, -78.08333)),
    ("3015S15030E", (-30.25, 150.5)), ("9900N02000W", None), ("DAFNA", None)])
def test_latlon_points(tok, expected):
    assert parse_latlon(tok) == expected


def test_ofp_coordinates_two_or_three_degree_digits():
    assert parse_ofp_coordinates("N04028.2 E05003.1") == (40.47, 50.05167)
    assert parse_ofp_coordinates("N3200.5 E03452.1") == (32.00833, 34.86833)
    assert parse_ofp_coordinates("rubbish") is None


def test_learn_waypoints_from_efb_packages(tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    with zipfile.ZipFile(folder / "4XBAK_TEST_F.zip", "w") as z:
        z.writestr("OFP_1.xml", OFP)
        z.writestr("readme.pdf", b"%PDF")
    (folder / "broken.zip").write_bytes(b"not a zip")
    store = WaypointStore(tmp_path / "wp.json")
    files, pts = store.scan_folder(folder)
    assert pts == 2 and store.points["TSTAA"] == [32.54333, 34.23]
    assert store.scan_folder(folder) == (0, 0)  # unchanged files are not read again
    again = WaypointStore(tmp_path / "wp.json")  # cached on disk
    assert "TSTBB" in again.points


def test_resolve_places_known_points_only(tmp_path):
    store = WaypointStore(tmp_path / "wp.json")
    store.learn_text(OFP)
    airports = {"LLBG": (32.0114, 34.8867), "KJFK": (40.6398, -73.7789)}
    pts = {p.name: p for p in resolve(parse_fpl(FPL), lambda c: airports.get(c), store)}
    assert pts["LLBG"].source == "airport" and pts["TSTAA"].source == "EFB flight plan"
    assert pts["60N020W"].source == "coordinates" and (pts["60N020W"].lat, pts["60N020W"].lon) == (60.0, -20.0)
    assert pts["BOS"].source.startswith("navaid") and abs(pts["BOS"].lat - 42.357) < 0.01  # Boston, nearest to route
    for name in ("TSTCC", "TSTDD", "TSTEE", "TSTFF"):  # no position anywhere -> not placed, never guessed
        assert not pts[name].placed and pts[name].source == ""


def test_edto_map_draws_route_and_ralt_circles(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    from pathlib import Path
    import cleartogo.config as config
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))  # never scan the real Downloads
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path / "data")
    win = MainWindow(Services(tmp_path / "map.db"))
    page = win.page("EDTO Map")
    page.fpl.setPlainText(FPL)
    assert page.draw() == []
    c = page.canvas
    assert page.type.currentText() == "A330"
    assert {x["icao"] for x in c.circles if x["kind"] == "EA"} == {"BIKF", "CYYT"}
    assert [r.name for r in c.route][:2] == ["LLBG", "TSTAA"] and sum(r.placed for r in c.route) >= 6
    info = page.info.text()
    assert "Not placed (no position known): TSTAA" in info and "RALT" in info
    win.close()


# ------------------------------------------------------------------ navigation database (X-Plane 12 format, FICTIONAL)

HDR = "I\n1200 Version - test data, FICTIONAL\n\n"


def _navdata(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cycle_info.txt").write_text("AIRAC cycle    : 2699\nValid (from/to): 29/OCT/2026 - 25/NOV/2026\n")
    (folder / "earth_fix.dat").write_text(HDR + "\n".join([
        " 33.000000000   34.000000000  TSTAA ENRT LL 2115159 TSTAA",
        " 34.000000000   33.000000000  TSTBB ENRT LC 2115159 TSTBB",
        " 35.000000000   32.500000000  TSTMM ENRT LT 2115159 TSTMM",  # on airway UL619 between TSTBB and TSTCC
        " 36.000000000   32.000000000  TSTCC ENRT LT 2115159 TSTCC",
        " 10.000000000   10.000000000  TSTCC ENRT DN 2115159 TSTCC",  # same name in Africa - must not be chosen
        " 45.000000000  -60.000000000  TSTFF ENRT CY 2115159 TSTFF",
        " 32.100000000   34.800000000  TSTZZ LLBG LL 2115159 TSTZZ",  # terminal only
    ]) + "\n99\n")
    (folder / "earth_nav.dat").write_text(HDR + "\n".join([
        " 3  42.357450000  -70.989547222       18    11270   130    -16.000  BOS ENRT K6 BOSTON VOR/DME",
        "12  42.357450000  -70.989547222       18    11270   130      0.000  BOS ENRT K6 BOSTON VOR/DME",
    ]) + "\n99\n")
    (folder / "earth_awy.dat").write_text(HDR + "\n".join([
        "TSTBB LC 11 TSTMM LT 11 N 2 285 660 UL619",
        "TSTMM LT 11 TSTCC LT 11 N 2 285 660 UL619",
    ]) + "\n99\n")


def test_navdata_places_every_point_and_follows_airways(tmp_path):
    from datetime import date
    from cleartogo.edto_map.navdata import load
    _navdata(tmp_path / "nav")
    nd = load(tmp_path / "nav")
    assert nd.cycle == "2699" and "AIRAC 2699" in nd.label(date(2026, 11, 18))
    assert "EXPIRED" in nd.label(date(2026, 12, 1))
    fpl = parse_fpl("(FPL-TST1-IS-A332/H-S/C-LLBG1200-N0450F350 TSTAA DCT TSTBB UL619 TSTCC DCT TSTFF DCT BOS "
                    "-KJFK0900 KBOS-DOF/261118)")
    airports = {"LLBG": (32.0, 34.9), "KJFK": (40.6, -73.8)}
    pts = resolve(fpl, lambda c: airports.get(c), None, nd)
    names = [p.name for p in pts]
    assert names == ["LLBG", "TSTAA", "TSTBB", "TSTMM", "TSTCC", "TSTFF", "BOS", "KJFK"]  # TSTMM from the airway
    by = {p.name: p for p in pts}
    assert all(p.placed for p in pts)
    assert by["TSTCC"].lat == 36.0  # the Turkish TSTCC on the route, not the African one
    assert by["TSTMM"].source == "airway UL619" and "airway UL619 followed" in by["TSTCC"].source
    assert by["BOS"].source == "Navigraph VOR K6"
    assert nd.candidates("TSTZZ")[0][2].startswith("Navigraph terminal")  # terminal fixes only as a last resort


def test_no_navdata_folder_is_fine(tmp_path):
    from cleartogo.edto_map.navdata import cached, load
    assert load(tmp_path / "missing") is None and cached(tmp_path / "missing") is None


def test_eet_times_from_item18():
    from cleartogo.edto_map.route import fir_eets, fmt_eet
    r = parse_fpl(FPL.replace("RALT/BIKF CYYT", "EET/LCCC0012 60N020W0629 RALT/BIKF CYYT"))
    assert r.eet == {"LCCC": "0012", "60N020W": "0629"} and fmt_eet("0629") == "+6:29"
    assert fir_eets(r, {"60N020W"}) == ["LCCC +0:12"]
    pts = {p.name: p for p in resolve(r, lambda c: None, None)}
    assert pts["60N020W"].eet == "0629"


def test_fpl_times_from_items_13_16_and_dof():
    from datetime import date, datetime, timezone
    from cleartogo.edto_map.route import fpl_times
    r = parse_fpl(FPL)  # LLBG2230, KJFK1139, DOF/261117
    off, arr, note = fpl_times(r)
    assert off == datetime(2026, 11, 17, 22, 30, tzinfo=timezone.utc)
    assert arr == datetime(2026, 11, 18, 10, 9, tzinfo=timezone.utc) and "no taxi time" in note
    no_dof = parse_fpl(FPL.replace("DOF/261117 ", ""))
    off, _, note = fpl_times(no_dof, today=date(2026, 12, 1))
    assert off.date() == date(2026, 12, 1) and "today's date" in note
    no_eet = parse_fpl(FPL.replace("-KJFK1139 KBOS", "-KJFK KBOS"))
    off, arr, note = fpl_times(no_eet)
    assert off is not None and arr is None and "enter STA" in note


# ------------------------------------------------------------------ route only (no '(FPL-' message), operator 2026-11-20

def test_route_only_text_is_parsed():
    from cleartogo.edto_map.route import is_fpl, parse_route_only
    txt = "TSTAA/N0470F340 DCT TSTBB UL619 TSTCC DCT 57N020W/M080F380 DCT 5530N04000W DCT TSTFF DCT"
    assert not is_fpl(txt) and is_fpl(FPL)
    r = parse_route_only(txt)
    assert not r.errors and r.departure == "" and r.destination == ""
    assert [i.name for i in r.items] == ["TSTAA", "TSTBB", "TSTCC", "57N020W", "5530N04000W", "TSTFF"]
    assert r.items[2].via == "UL619"
    given = parse_route_only(txt, "LLBG", "KJFK")  # e.g. from the Dispatch Flow flight
    assert [i.name for i in given.items][0] == "LLBG" and given.items[-1].name == "KJFK"
    written = parse_route_only("LLBG2230 " + txt + " KJFK", "XAAA", "XBBB")  # written in the text wins
    assert (written.departure, written.eobt, written.destination) == ("LLBG", "2230", "KJFK")
    assert parse_route_only("   ").errors and parse_route_only("DCT").errors


def test_edto_map_draws_route_only_paste_automatically(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    from pathlib import Path
    import cleartogo.config as config
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path / "data")
    win = MainWindow(Services(tmp_path / "map.db"))
    flow = win.page("Dispatch Flow")
    flow.dep.setText("LLBG")
    flow.dest.setText("KJFK")
    page = win.page("EDTO Map")
    page.fpl.setPlainText("TSTAA DCT 57N020W DCT 57N030W DCT 5530N04000W DCT TSTFF DCT")
    assert page._redraw.isActive()  # pasting starts the automatic redraw
    page._redraw.timeout.emit()
    names = [r.name for r in page.canvas.route]
    assert names[0] == "LLBG" and names[-1] == "KJFK" and "57N030W" in names
    assert sum(r.placed for r in page.canvas.route) >= 5  # airports + coordinates
    assert "Route only (LLBG-KJFK)" in page.info.text()
    page.canvas.set_data([], [], [])
    page.refresh()  # opening the page draws it again
    assert page.canvas.route
    win.close()


def test_map_draws_the_ofp_route_log(tmp_path, monkeypatch):
    """Flight package OFP route log -> the Map draws every point at its printed position (no navdata needed)."""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from pathlib import Path
    import cleartogo.config as config
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path / "data")
    win = MainWindow(Services(tmp_path / "ofp.db"))
    page = win.page("EDTO Map")
    page.set_ofp_route("LLBG", "KJFK", [("TSTAA", "", 32.0, 34.7), ("TSTXX", "W13", 33.8, 34.1),
                                        ("TSTFF", "DCT", 45.0, -60.0)])
    page.fpl.setPlainText(FPL)
    page.draw()
    route = page.canvas.route
    assert [r.name for r in route] == ["LLBG", "TSTAA", "TSTXX", "TSTFF", "KJFK"] and all(r.placed for r in route)
    assert "OFP route log" in page.info.text() and "Not placed" not in page.info.text()
    page.set_ofp_route("LLBG", "LCLK", [("TSTAA", "", 32.0, 34.7)])  # another flight's route is not used
    page.draw()
    assert [r.name for r in page.canvas.route][:2] == ["LLBG", "TSTAA"] and "TSTXX" not in [r.name for r in page.canvas.route]
    win.close()
