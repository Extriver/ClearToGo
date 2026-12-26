"""Settings > Application shows who made ClearToGo (operator 2026-12-26)."""
from test_dispatch_flow import qapp  # noqa: F401


def test_settings_shows_the_author(qapp, tmp_path):
    from cleartogo import AUTHOR
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    assert AUTHOR == "Aviv Cohen"
    win = MainWindow(Services(tmp_path / "c.db"))
    page = win.page("Settings")
    assert "Aviv Cohen" in page.credit_lbl.text()
    win.close()


def test_header_block_time_shows_hours_and_minutes():
    """Operator 2026-12-26: '12h 18m'."""
    from datetime import datetime, timezone
    from cleartogo.ui.flight_header import block_text
    std = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    assert block_text(std, datetime(2026, 12, 27, 0, 18, tzinfo=timezone.utc)) == "12h 18m block"
    assert block_text(std, datetime(2026, 12, 26, 13, 5, tzinfo=timezone.utc)) == "1h 05m block"
    assert block_text(std, None) == ""
