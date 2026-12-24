"""Test environment: headless Qt with the Windows fonts, so UI measurements match the real application."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir("C:/Windows/Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")


import pytest


@pytest.fixture(autouse=True)
def _close_leftover_windows():
    """Delete the windows a test leaves open: otherwise every later app-wide restyle (theme switch, smoke test)
    re-polishes all of them and the suite slows to a crawl."""
    yield
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for w in app.topLevelWidgets():
        w.hide()
        w.deleteLater()  # no close(): a test may already have closed what its closeEvent uses
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Tests never download (OPR-WXN-001): the TAF download returns 'nothing' unless a test passes its own fetcher."""
    try:
        from cleartogo.online import taf_fetch
    except ImportError:
        return
    from datetime import UTC, datetime

    def offline(codes, url=taf_fetch.DEFAULT_URL, timeout_s=15.0, **_k):
        return taf_fetch.TafFetch({}, datetime.now(UTC), url, ["network disabled in tests"], list(codes))
    monkeypatch.setattr(taf_fetch, "fetch_tafs", offline)
    try:
        from cleartogo.online import nat_fetch
    except ImportError:
        return

    def nat_offline(url=nat_fetch.DEFAULT_URL, timeout_s=15.0, **_k):
        return nat_fetch.NatFetch([], datetime.now(UTC), url, ["network disabled in tests"])
    monkeypatch.setattr(nat_fetch, "fetch_nat", nat_offline)
    from cleartogo.online import runway_fetch
    monkeypatch.setattr(runway_fetch, "fetch_runways",
                        lambda *a, **k: runway_fetch.RunwayFetch(source="offline", errors=["network disabled in tests"]))
    from cleartogo.online import keylist

    def keylist_offline():
        raise OSError("network disabled in tests")
    monkeypatch.setattr(keylist, "download", keylist_offline)
    from cleartogo.online import temp_fetch
    monkeypatch.setattr(temp_fetch, "fetch_temperature",
                        lambda *a, **k: temp_fetch.TempFetch(source="offline", errors=["network disabled in tests"]))


@pytest.fixture(autouse=True)
def _no_reference_runways(request, monkeypatch):
    """The bundled OurAirports runway list (operator 2026-12-05) is off in tests unless a test is marked
    ``reference_runways``: most tests use real ICAO codes with runways entered (or deliberately none)."""
    if request.node.get_closest_marker("reference_runways"):
        return
    try:
        from cleartogo.data import geodata
    except ImportError:
        return
    monkeypatch.setattr(geodata, "reference_runways", lambda icao: [])


@pytest.fixture(autouse=True)
def _fresh_user_settings(tmp_path_factory):
    """Every test gets empty per-user settings in a temporary INI file: the user's real settings (registry: theme,
    panels, remembered trip kit link) are never read or changed, and the tests behave as on a new computer (the
    GitHub release build)."""
    try:
        from PySide6.QtCore import QSettings
    except ImportError:
        yield
        return
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path_factory.mktemp("settings")))
    yield


@pytest.fixture(autouse=True)
def _dispatcher_named(request, monkeypatch):
    """The dispatcher name is required on every Dispatch Flow flight (operator 2026-12-13). Tests start with a name,
    except the ones that check the requirement (marker 'dispatcher_not_named')."""
    if request.node.get_closest_marker("dispatcher_not_named"):
        return
    from cleartogo.ui.pages import dispatch_flow
    monkeypatch.setattr(dispatch_flow, "DEFAULT_DISPATCHER", "Test Dispatcher")


@pytest.fixture(autouse=True)
def _no_packages_folder(monkeypatch):
    """Tests never look at the real flight packages folder (operator data): a test passes its own folder."""
    try:
        from cleartogo.ui.pages import dispatch_flow
    except ImportError:
        return
    monkeypatch.setattr(dispatch_flow, "packages_folder", lambda auto_only=True: None)
