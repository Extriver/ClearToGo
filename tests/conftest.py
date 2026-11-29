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
