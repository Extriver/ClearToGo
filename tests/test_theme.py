"""Day / Night theme (operator 2026-11-17): every colour comes from the palette; the switch restyles the app."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from dispatch_assistant import palette  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def temp_settings(tmp_path):
    """Keep the saved theme out of the real per-user settings (registry)."""
    from PySide6.QtCore import QSettings
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    yield
    palette.set_mode(palette.DEFAULT_MODE)


def test_palettes_complete_and_resolve():
    assert set(palette.PALETTES["day"]) == set(palette.PALETTES["night"])
    palette.set_mode("day")
    assert palette.resolve("color:var(--invalid)") == f"color:{palette.PALETTES['day']['invalid']}"
    assert palette.status_color("VALID") == palette.PALETTES["day"]["valid"]
    palette.set_mode("night")
    assert palette.status_color("UNKNOWN") == palette.PALETTES["night"]["unknown"]
    palette.set_mode("nonsense")
    assert palette.mode() == palette.DEFAULT_MODE


def test_switch_restyles_app_and_is_saved(qapp, tmp_path, temp_settings):
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    from dispatch_assistant.ui.theme import saved_mode

    win = MainWindow(Services(tmp_path / "theme.db"))
    win.navigate("Settings")
    page = win.page("Settings")
    night = next(b for b in page.theme_group.buttons() if b.property("mode") == "night")
    day = next(b for b in page.theme_group.buttons() if b.property("mode") == "day")
    night.setChecked(True)
    assert palette.mode() == "night" and saved_mode() == "night"
    assert palette.PALETTES["night"]["bg"] in qapp.styleSheet()
    day.setChecked(True)
    assert palette.mode() == "day" and saved_mode() == "day" and palette.PALETTES["day"]["bg"] in qapp.styleSheet()
    win.close()


def test_no_unresolved_colour_tokens_in_report():
    from test_oma_rules import base, run
    from dispatch_assistant.reports.html_report import render_html
    airports, data = base()
    for mode in palette.PALETTES:
        palette.set_mode(mode)
        html = render_html(run(airports, data))
        assert "var(--" not in html and palette.PALETTES[mode]["border"] in html
    palette.set_mode(palette.DEFAULT_MODE)
