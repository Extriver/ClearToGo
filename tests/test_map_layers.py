"""Map Layers (operator 2026-12-26): airports (all), VOR / NDB, countries, airways, flight airports by TAF result."""
from test_dispatch_flow import qapp  # noqa: F401


def _page(tmp_path):
    from PySide6.QtCore import QSettings
    QSettings().remove("map/layers")
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win = MainWindow(Services(tmp_path / "c.db"))
    return win, win.page("EDTO Map")


def test_bundled_layer_data_is_present():
    from cleartogo.data.geodata import all_airports, all_navaids, countries
    assert len(all_airports()) > 10000 and len(all_navaids()) > 5000
    c = countries()
    assert len(c["borders"]) > 100 and any(n[0] == "Greece" for n in c["labels"])


def test_layers_menu_is_remembered_and_drawn(qapp, tmp_path):
    from PySide6.QtCore import QSettings
    win, m = _page(tmp_path)
    assert set(m.layer_actions) == {"route", "circles", "weather", "airports", "vor", "ndb", "airways", "countries"}
    assert m.canvas.layers["airports"] and not m.canvas.layers["ndb"]
    m.set_layer("ndb", True)
    assert m.layer_actions["ndb"].isChecked() and '"ndb": true' in str(QSettings().value("map/layers"))
    win.close()
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    win2 = MainWindow(Services(tmp_path / "c2.db"))
    assert win2.page("EDTO Map").canvas.layers["ndb"]  # remembered
    win2.close()
    QSettings().remove("map/layers")


def test_zoom_thins_layers_and_flight_weather_tooltip(qapp, tmp_path):
    from PySide6.QtCore import QPointF
    win, m = _page(tmp_path)
    m.canvas.resize(1200, 800)
    m.input.setPlainText("IA: LGAV LLBG")
    m.draw()
    m.canvas.flight_wx = {"LLBG": {"status": "VALID", "text": "<b>LLBG</b> departure - OK"}}
    m.canvas.zoom = 0.05  # whole world: airports / VORs would be a blur - not drawn, the map says so
    m.canvas.grab()
    assert "Zoom in to see" in m.canvas.hidden_note and "airports" in m.canvas.hidden_note
    m.canvas.fit()
    m.canvas.zoom = 4
    m.canvas.grab()
    assert "airports" not in m.canvas.hidden_note
    a = next(a for a in m.canvas.airports if a["icao"] == "LLBG")
    q = m.canvas._geo(a["lat"], a["lon"])
    assert "LLBG" in m.canvas.weather_at(q) and m.canvas.weather_at(q + QPointF(200, 200)) == ""
    m.set_layer("weather", False)
    assert m.canvas.weather_at(q) == ""
    win.close()
