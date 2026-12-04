"""North Atlantic tracks (operator 2026-11-30, OPR-NAT-001): parse the FAA NMS NAT messages and say whether tracks in
the flight's direction are valid when it crosses 30W. Fictional messages - no network in tests."""

import io
import json
from datetime import UTC, datetime

from dispatch_assistant.engine.nat import flight_direction, nat_for_flight, parse_nat_items, time_at_30w
from dispatch_assistant.online.nat_fetch import USER_AGENT, fetch_nat

EAST = {"notam_number_formatted": "CZQX1130/26", "last_updated": "291357", "transaction_type": "NAT_TRACK",
        "start_datetime": "2026-11-30T01:00:00Z", "end_datetime": "2026-11-30T08:00:00Z", "part_no": 1,
        "condition_message": "NAT-1/1 TRACKS FLS 340/400 INCLUSIVE\r\nNOV 30/0100Z TO NOV 30/0800Z\r\n"
                             "T NICSO 48/50 50/40 52/30 53/20 MALOT GISTI\r\nEAST LVLS 340 350 360\r\nWEST LVLS NIL\r\n"
                             "EUR RTS EAST NIL\r\nNAR N285B-\r\nREMARKS:\r\n1.TMI IS 334.\r\n"}
WEST = {"notam_number_formatted": "EGGX1130/26", "last_updated": "291950", "transaction_type": "NAT_TRACK",
        "start_datetime": "2026-11-30T11:30:00Z", "end_datetime": "2026-11-30T19:00:00Z", "part_no": 1,
        "condition_message": "NAT-1/1 TRACKS FLS 310/390 INCLUSIVE\r\n"
                             "A GOMUP 59/20 60/30 61/40 61/50 SAVRY\r\nEAST LVLS NIL\r\nWEST LVLS 320 340 360\r\n"
                             "B SUNOT 58/20 5830/30 59/40 59/50 PIDSO\r\nEAST LVLS NIL\r\nWEST LVLS 310 330\r\n"}


def test_parse_tracks():
    tracks, notes = parse_nat_items([EAST, WEST])
    assert [t.ident for t in tracks] == ["T", "A", "B"] and not notes
    t, a, b = tracks
    assert t.direction == "EAST" and t.east_levels == [340, 350, 360] and t.tmi == "334" and t.message == "CZQX1130/26"
    assert a.direction == "WEST" and a.west_levels == [320, 340, 360] and a.published == "291950"
    assert b.coords()[1] == (58.5, -30.0) and t.valid_from == datetime(2026, 11, 30, 1, 0, tzinfo=UTC)


def test_direction_and_time_at_30w():
    assert flight_direction(34.9, -73.8) == "WEST" and flight_direction(-73.8, 34.9) == "EAST"
    assert flight_direction(34.9, 2.5) == "" and flight_direction(None, -73.8) == ""
    std = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    t, why = time_at_30w(std, {"BIRD": "0523", "61N030W": "0600", "CZQX": "0712"}, "WEST")
    assert t == datetime(2026, 11, 30, 15, 0, tzinfo=UTC) and "61N030W" in why
    t, why = time_at_30w(std, {"EGGX": "0430", "CZQX": "0712"}, "WEST")
    assert t == datetime(2026, 11, 30, 13, 30, tzinfo=UTC) and "approximate" in why
    assert time_at_30w(std, {"LCCC": "0012"}, "WEST")[0] is None


def test_available_for_flight():
    tracks, _ = parse_nat_items([EAST, WEST])
    std, sta = datetime(2026, 11, 30, 9, 0, tzinfo=UTC), datetime(2026, 11, 30, 21, 0, tzinfo=UTC)
    a = nat_for_flight(tracks, "WEST", std, sta, {"EGGX": "0430"}, "N0452F340 DCT GOMUP NATA SAVRY", 340)
    assert a.status == "AVAILABLE" and [t.ident for t in a.available] == ["A", "B"]
    assert a.route_track == "A" and any("follows track A" in n for n in a.notes)
    # level not on the track
    a = nat_for_flight(tracks, "WEST", std, sta, {"EGGX": "0430"}, "N0452F380 GOMUP NATA SAVRY", 380)
    assert any("FL380 is not one of its westbound levels" in n for n in a.notes)
    # crossing 30W after the westbound validity -> none
    late = datetime(2026, 11, 30, 16, 0, tzinfo=UTC)
    a = nat_for_flight(tracks, "WEST", late, sta, {"EGGX": "0430"})
    assert a.status == "NONE" and not a.available
    # eastbound flight at night: track T; random route recognised
    a = nat_for_flight(tracks, "EAST", datetime(2026, 11, 29, 23, 0, tzinfo=UTC), sta, {"CZQX": "0300"},
                       "DCT 49N050W 51N040W 52N030W 53N020W DCT", 360)
    assert a.status == "AVAILABLE" and [t.ident for t in a.available] == ["T"]
    assert any("random route" in n for n in a.notes)
    # no time at 30W: only 'possible'; not a NAT flight; nothing downloaded
    assert nat_for_flight(tracks, "WEST", std, sta).status == "POSSIBLE"
    assert nat_for_flight(tracks, "", std, sta).status == "NOT NAT"
    assert nat_for_flight([], "WEST", std, sta, {"EGGX": "0430"}).status == "UNKNOWN"
    # only eastbound published: says the westbound tracks are not published yet
    a = nat_for_flight(parse_nat_items([EAST])[0], "WEST", std, sta, {"EGGX": "0430"})
    assert a.status == "NONE" and any("not published yet" in n for n in a.notes)


def test_fetch_never_raises():
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    seen = {}

    def ok(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        return Resp(json.dumps([EAST]).encode())
    r = fetch_nat(opener=ok)
    assert r.items == [EAST] and not r.errors and seen["ua"] == USER_AGENT

    def bad(req, timeout):
        raise OSError("offline")
    r = fetch_nat(opener=bad)
    assert r.items == [] and "offline" in r.errors[0]


def test_nat_window_in_dispatch_flow(tmp_path):
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.online.nat_fetch import NatFetch
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.nat_dialog import NatDialog
    from dispatch_assistant.ui.services import Services
    win = MainWindow(Services(tmp_path / "n.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("KJFK")
    p.std.setDateTime(QDateTime(QDate(2026, 11, 30), QTime(9, 0)))
    p.sta.setDateTime(QDateTime(QDate(2026, 11, 30), QTime(21, 0)))
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.afp.setPlainText("(FPL-ISR971-IS\n-A332/H-SDE2E3FGHIJ1J4J5M1RWXY/LB1D1\n-LLBG0900\n-N0452F340 DCT GOMUP NATA "
                       "SAVRY DCT\n-KJFK1200 KBOS\n-PBN/A1 DOF/261130 EET/EGGX0430 CZQX0712)")
    dlg = NatDialog(p)
    a = dlg.compute(fetcher=lambda u, t: NatFetch([EAST, WEST], datetime.now(UTC), u, []))
    assert a.status == "AVAILABLE" and "NAT TRACKS AVAILABLE" in dlg.head.text()
    assert all(w in dlg.legend.text() for w in ("Green", "Red", "Amber", "No colour"))
    assert dlg.table.rowCount() == 3 and dlg.table.item(0, 0).text() == "A"  # flight's direction first
    assert dlg.table.item(0, 6).text().startswith("AVAILABLE") and "in the flight plan" in dlg.table.item(0, 6).text()
    win.close()


def test_nat_button_colour(tmp_path):
    """Operator 2026-11-30: the 'NAT tracks' button is green when tracks are available, red when not; checked after
    Calculate for North Atlantic flights."""
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from PySide6.QtCore import QDate, QDateTime, QTime
    from dispatch_assistant.online.nat_fetch import NatFetch
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    win = MainWindow(Services(tmp_path / "c.db"))
    p = win.page("Dispatch Flow")
    p.dep.setText("LLBG"); p.dest.setText("KJFK")
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.afp.setPlainText("(FPL-ISR971-IS\n-A332/H-S/LB1\n-LLBG0900\n-N0452F340 DCT GOMUP NATA SAVRY DCT\n"
                       "-KJFK1200 KBOS\n-PBN/A1 DOF/261130 EET/EGGX0430)")
    fake = lambda u, t: NatFetch([EAST, WEST], datetime.now(UTC), u, [])  # noqa: E731
    for hour, st, colour in ((9, "AVAILABLE", "#2e9e5b"), (16, "NONE", "#c0392b")):
        p.std.setDateTime(QDateTime(QDate(2026, 11, 30), QTime(hour, 0)))
        p.sta.setDateTime(QDateTime(QDate(2026, 12, 1), QTime(hour - 2, 0)))
        p.auto_check_nat(fetcher=fake)
        assert p.nat_btn.property("nat_status") == st and colour in p.nat_btn.styleSheet()
    # not a North Atlantic flight / new flight: normal colour
    p.dest.setText("LGAV")
    p.auto_check_nat(fetcher=fake)
    assert p.nat_btn.styleSheet() == ""
    p.dest.setText("KJFK"); p.auto_check_nat(fetcher=fake)
    p.new_flight(confirm=False, open_drawer=False)
    assert p.nat_btn.styleSheet() == ""
    win.close()


def test_track_geometry_places_named_points_near_the_track():
    """Map (operator 2026-12-04): coordinate points exact; a named point takes the candidate nearest the track."""
    from dispatch_assistant.engine.nat import track_colour, track_geometry
    tracks, _ = parse_nat_items([WEST])
    a = tracks[0]
    lookup = {"GOMUP": [(-33.0, 151.0), (59.0, -10.0)]}.get  # same ident far away is ignored
    pts, missing = track_geometry(a, lambda i: lookup(i) or [])
    assert pts[0] == ("GOMUP", 59.0, -10.0) and pts[1] == ("59/20", 59.0, -20.0)
    assert pts[-1] == ("SAVRY", None, None) and missing == ["SAVRY"]
    pts, missing = track_geometry(a, lambda i: [(-33.0, 151.0)] if i == "GOMUP" else [])
    assert pts[0] == ("GOMUP", None, None) and "GOMUP" in missing  # only a far-away candidate: not placed
    assert len({track_colour(i) for i in range(12)}) == 12


def test_nat_tracks_on_the_map(tmp_path):
    import pytest
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dispatch_assistant.online.nat_fetch import NatFetch
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    win = MainWindow(Services(tmp_path / "m.db"))
    m = win.page("EDTO Map")
    m._nat_lookup = lambda: ((lambda i: []), None)  # no navigation data in tests
    at = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)  # westbound A, B valid 1130-1900Z; eastbound T ended 0800Z
    drawn = m.show_nat(fetcher=lambda u, t: NatFetch([EAST, WEST], at, u, []), now=at)
    assert [d["ident"] for d in drawn] == ["A", "B"]  # only tracks valid now are drawn (operator 2026-12-04)
    assert len({d["colour"] for d in drawn}) == 2  # a different colour per track
    assert "not valid now - not drawn" in m.nat_legend.text()
    assert m.canvas.nat and m.canvas.proj is not None and m.nat_btn.isChecked() and m.canvas.nat_message == ""
    txt = m.nat_legend.text()
    assert "3 published" in txt and "FAA NMS" in txt and "not placed" in txt
    m.canvas.resize(800, 600)
    m.canvas.grab()  # paints without error
    m.nat_btn.setChecked(False)
    assert m.canvas.nat == [] and m.nat_legend.isHidden()
    # tracks published but none valid now: 'NATS UNAVAILABLE', nothing drawn
    later = datetime(2026, 11, 30, 21, 0, tzinfo=UTC)
    assert m.show_nat(fetcher=lambda u, t: NatFetch([EAST, WEST], later, u, []), now=later) == []
    assert m.canvas.nat == [] and m.canvas.nat_message == "NATS UNAVAILABLE"
    # download failed / no track published: 'NATS UNAVAILABLE' on the map, nothing drawn (operator 2026-12-04)
    drawn = m.show_nat(fetcher=lambda u, t: NatFetch([], datetime.now(UTC), u, ["NAT track download failed: x"]))
    assert drawn == [] and m.canvas.nat == [] and m.canvas.nat_message == "NATS UNAVAILABLE"
    assert "download failed" in m.nat_legend.text() and m.nat_btn.isChecked()
    m.canvas.grab()  # the banner paints without a route or circles
    m.show_nat(fetcher=lambda u, t: NatFetch([], datetime.now(UTC), u, []))
    assert m.canvas.nat_message == "NATS UNAVAILABLE" and "No NAT track" in m.nat_legend.text()
    m.nat_btn.setChecked(False)
    assert m.canvas.nat_message == ""
    win.close()
