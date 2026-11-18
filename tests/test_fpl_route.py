"""EDTO map route from a pasted ATC flight plan (operator 2026-11-18).

Waypoint names / coordinates in the learning tests are FICTIONAL test values (TSTAA...), except real ICAO codes used
for the bundled airport lookup and the bundled navaid list (BOS, ORW).
"""

import os
import zipfile

import pytest

from dispatch_assistant.edto_map.route import (WaypointStore, aircraft_family, parse_fpl, parse_latlon,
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
    assert aircraft_family(r.aircraft) == "A330" and aircraft_family("A20N") == "A320"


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
    import dispatch_assistant.config as config
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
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
