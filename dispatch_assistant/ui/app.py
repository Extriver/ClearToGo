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
from .theme import TitleBarStyler, apply_theme, saved_mode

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


def _log_error(text: str) -> None:
    """Write to stderr when there is one. Started without a console (pythonw) stderr can be missing, and a console
    in a legacy code page cannot print every character: neither may stop the error dialog from being shown."""
    try:
        if sys.stderr is not None:
            sys.stderr.write(text)
    except (OSError, ValueError):  # UnicodeEncodeError is a ValueError
        pass


def startup_error_text(exc: BaseException) -> str:
    from ..config import database_path
    return ("The application database could not be loaded, so no assessment can be made." + chr(10) * 2
            + f"Database: {database_path()}" + chr(10) * 2
            + f"Error: {type(exc).__name__}: {str(exc)[:600]}" + chr(10) * 2
            + "The file may be damaged, changed by another program, or in use. Restore a backup copy of the file, "
              "or move it away to start with an empty database. Nothing was changed.")


def _excepthook(exc_type, exc, tb):  # pragma: no cover - UI safety net
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    _log_error(text)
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
    TitleBarStyler.install(app)  # title bars in the app colours (Windows 11)
    sys.excepthook = _excepthook
    try:
        services = Services()
        win = MainWindow(services)
    except Exception as exc:  # noqa: BLE001 - damaged / locked / unreadable database: say so, never start half-loaded
        # run.bat starts pythonw (no console): without this dialog the application simply did not appear
        _log_error("".join(traceback.format_exception(exc)))
        QMessageBox.critical(None, f"{APP_NAME} cannot start", startup_error_text(exc))
        return 1
    win.show()
    return app.exec()
