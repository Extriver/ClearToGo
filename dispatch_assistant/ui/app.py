"""Application bootstrap."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_NAME
from .main_window import MainWindow
from .services import Services
from .theme import apply_theme, saved_mode

ICON = Path(__file__).resolve().parent.parent / "resources" / "app.ico"


def app_icon() -> QIcon:
    """The application icon (tools/make_icon.py)."""
    return QIcon(str(ICON)) if ICON.exists() else QIcon()


def _windows_taskbar_id() -> None:
    """Own taskbar identity on Windows, so the taskbar shows the app icon instead of the Python one."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DispatchAssistant.ISRAIR.Dispatch")
        except (AttributeError, OSError):  # pragma: no cover - older Windows: default icon
            pass


def _excepthook(exc_type, exc, tb):  # pragma: no cover - UI safety net
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    sys.stderr.write(text)
    app = QApplication.instance()
    if app is not None:
        QMessageBox.critical(None, "Unexpected error",
                             "An unexpected error occurred. The operation was not completed.\n\n" + text[-2000:])


def run(argv: list[str] | None = None) -> int:
    # crisp scaling at fractional Windows display settings (125 %, 150 %, ...)
    _windows_taskbar_id()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("DispatchAssistant")
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    apply_theme(app, saved_mode(), save=False)
    sys.excepthook = _excepthook
    services = Services()
    win = MainWindow(services)
    win.show()
    return app.exec()
