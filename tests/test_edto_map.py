import math

import pytest

from dispatch_assistant.data.geodata import airport_position
from dispatch_assistant.edto_map.geo import AzimuthalEquidistant, circle, distance_nm, parse_spec


def test_parse_spec():
    s = parse_spec("IA: LLBG LGAV EDDB\nea llbg,lgav\nXX: KJFK\nIA: LL1")
    assert s.kinds["IA"] == ["LLBG", "LGAV", "EDDB"] and s.kinds["EA"] == ["LLBG", "LGAV"]
    assert any("IA or EA" in e for e in s.errors) and any("LL1" in e for e in s.errors)


def test_geodesic_circle_radius():
    for lat, lon in ((32.0, 34.9), (63.98, -22.6), (70.0, 25.0)):
        for la, lo in circle(lat, lon, 833, 36):
            assert abs(distance_nm(lat, lon, la, lo) - 833) < 0.5


def test_projection_preserves_distance_from_centre():
    pr = AzimuthalEquidistant(52.0, 13.0)
    x, y = pr.project(32.0, 34.9)
    assert abs(math.hypot(x, y) - distance_nm(52.0, 13.0, 32.0, 34.9)) < 0.5
    assert pr.project(-52.0, -167.0) is None  # far side not drawn


def test_bundled_airport_positions():
    lat, lon, name, src = airport_position("LLBG")
    assert abs(lat - 32.01) < 0.05 and abs(lon - 34.89) < 0.05 and "OurAirports" in src
    assert airport_position("ZZZZ") is None


def test_map_page_draw(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services

    win = MainWindow(Services(tmp_path / "m.db"))
    pg = win.page("EDTO Map")
    pg.input.setPlainText("IA: LLBG LGAV EDDB\nEA: LLBG LGAV EDDB QQQQ")
    msgs = pg.draw()
    assert len(pg.canvas.circles) == 6 and len(pg.canvas.airports) == 3
    assert {c["radius_nm"] for c in pg.canvas.circles if c["kind"] == "IA"} == {421}
    assert {c["radius_nm"] for c in pg.canvas.circles if c["kind"] == "EA"} == {833}
    assert any("QQQQ" in m for m in msgs)
    pg.type.setCurrentText("A330")
    pg.draw()
    assert {c["radius_nm"] for c in pg.canvas.circles} == {419, 820}
    win.close()
    _ = app
