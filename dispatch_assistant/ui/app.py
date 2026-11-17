"""Application bootstrap."""

from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_NAME
from .main_window import MainWindow
from .services import Services
from .theme import apply_theme, saved_mode


def _excepthook(exc_type, exc, tb):  # pragma: no cover - UI safety net
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    sys.stderr.write(text)
    app = QApplication.instance()
    if app is not None:
        QMessageBox.critical(None, "Unexpected error",
                             "An unexpected error occurred. The operation was not completed.\n\n" + text[-2000:])


def run(argv: list[str] | None = None) -> int:
    # crisp scaling at fractional Windows display settings (125 %, 150 %, ...)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("DispatchAssistant")
    app.setStyle("Fusion")
    apply_theme(app, saved_mode(), save=False)
    sys.excepthook = _excepthook
    services = Services()
    win = MainWindow(services)
    win.show()
    return app.exec()
