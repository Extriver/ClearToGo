"""The ClearToGo title bar (operator 2026-12-26: mockup A 'one bar, app colours' + the flight's GO / NO-GO)."""
from test_dispatch_flow import qapp  # noqa: F401

from cleartogo.core.enums import Status


def test_title_bar_shows_section_flight_and_result(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    bar = win.title_bar
    assert bar is not None and bar.clock.text().endswith("UTC")
    assert not win.clock.isVisible()                     # the clock moved to the title bar
    win.navigate("Weather")
    assert bar.section.text() == "Weather"
    win.navigate("Airport Database")
    assert "Reference" in bar.section.text() and "Airport Database" in bar.section.text()
    win.navigate("Dispatch Flow")
    assert bar.section.text() == "Flights"
    assert p.last is not None and bar.flight.isVisibleTo(bar)
    assert "XY123" in bar.flight.text.text() and "LLBG \u2192 KJFK" in bar.flight.text.text()
    assert bar.flight.badge.text() in ("GO", "NO-GO", "CHECK", "NOT CONFIRMED")
    assert bar.flight.badge.text() == p.verdict_lbl.text()   # the same result as the flight screen
    p.new_flight(confirm=False, open_drawer=False)
    assert not bar.flight.isVisibleTo(bar)
    win.close()


def test_title_bar_words_and_theme(qapp):
    from PySide6.QtWidgets import QWidget
    from cleartogo.ui.title_bar import TitleBar
    host = QWidget()
    bar = TitleBar(host)
    for st, word in ((Status.VALID, "GO"), (Status.INVALID, "NO-GO"), (Status.CONDITIONAL, "CHECK"),
                     (Status.UNKNOWN, "NOT CONFIRMED")):
        bar.set_flight("XY123  XAAA \u2192 XBBB", st)
        assert bar.flight.badge.text() == word
    bar.set_flight("XY123  XAAA \u2192 XBBB", None)
    assert bar.flight.badge.text() == "NOT CALCULATED"
    assert bar.is_caption(bar.section.geometry().center())               # labels move the window
    assert not bar.is_caption(bar.buttons["close"].geometry().center())  # buttons do not
    bar.restyle()
    host.close()
