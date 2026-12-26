"""Application bootstrap."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from .. import APP_NAME
from .main_window import MainWindow
from .services import Services
from .theme import TitleBarStyler, apply_theme, saved_mode

ICON = Path(__file__).resolve().parent.parent / "resources" / "app.ico"
RUN_BAT = Path(__file__).resolve().parent.parent.parent / "run.bat"
APP_ID = "ClearToGo.App"  # run from the source (run.bat)
# Installed: the ID Velopack gives its Start menu / desktop shortcuts (vpk pack --packId ClearToGo). The window must
# carry the same ID, or Windows cannot tie the taskbar button to the shortcut and shows a placeholder icon on a new
# computer (operator 2026-12-09).
INSTALLED_APP_ID = "velopack.ClearToGo"


def taskbar_app_id() -> str:
    return INSTALLED_APP_ID if getattr(sys, "frozen", False) else APP_ID


def _relaunch_values() -> list[tuple[int, str]]:
    """PKEY_AppUserModel_* values (pid, text) for the main window: ID, start command, name, icon."""
    if getattr(sys, "frozen", False):
        from ..config import program_exe
        exe = program_exe()
        stub = exe.parent.parent / exe.name  # Velopack's launcher next to 'current': survives updates
        start = stub if stub.exists() else exe
        return [(5, INSTALLED_APP_ID), (2, f'"{start}"'), (4, APP_NAME), (3, f"{exe},0")]  # icon built into the exe
    values = [(5, APP_ID), (4, APP_NAME), (3, f"{ICON},0")]
    if RUN_BAT.exists():
        values.insert(1, (2, f'"{RUN_BAT}"'))  # pinned to the taskbar: starts the app as run.bat does
    return values


def app_icon() -> QIcon:
    """The application icon (tools/make_icon.py)."""
    return QIcon(str(ICON)) if ICON.exists() else QIcon()


def _windows_taskbar_id() -> None:
    """Own taskbar identity on Windows, so the taskbar shows the app icon instead of the Python one."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(taskbar_app_id())
        except (AttributeError, OSError):  # pragma: no cover - older Windows: default icon
            pass


def windows_taskbar_icon(win, values: list[tuple[int, str]] | None = None) -> bool:
    """Windows 11 shows a placeholder on the taskbar for an own app ID unless the window carries its relaunch
    properties (app ID, icon, start command, name) - operator 2026-12-04: 'fix this icon'. Set on the main window
    through its property store (shell32 SHGetPropertyStoreForWindow). Never raises; True if the icon was set."""
    if sys.platform != "win32" or not (ICON.exists() or getattr(sys, "frozen", False)):
        return False
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort),
                        ("d4", ctypes.c_ubyte * 8)]

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        class PROPVARIANT(ctypes.Structure):  # VT_LPWSTR only
            _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                        ("r3", ctypes.c_ushort), ("p", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

        def guid(text: str) -> GUID:
            return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)

        iid = guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")  # IPropertyStore
        store = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p]
        hr = shell32.SHGetPropertyStoreForWindow(int(win.winId()), ctypes.byref(iid), ctypes.byref(store))
        if hr != 0 or not store:
            return False
        vtbl = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
                                       ctypes.POINTER(PROPVARIANT))(vtbl[6])
        commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        fmt = guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")  # PKEY_AppUserModel_*
        ok = True
        try:
            for pid, text in (values or _relaunch_values()):
                buf = ctypes.create_unicode_buffer(text)
                pv = PROPVARIANT(31, 0, 0, 0, ctypes.cast(buf, ctypes.c_void_p), None)
                ok &= set_value(store, ctypes.byref(PROPERTYKEY(fmt, pid)), ctypes.byref(pv)) == 0
            ok &= commit(store) == 0
        finally:
            release(store)
        return ok
    except Exception:  # noqa: BLE001 - cosmetic: never stop the application
        return False


def _log_error(text: str) -> None:
    """Write to stderr when there is one. Started without a console (pythonw) stderr can be missing, and a console
    in a legacy code page cannot print every character: neither may stop the error dialog from being shown."""
    try:
        if sys.stderr is not None:
            sys.stderr.write(text)
    except (OSError, ValueError):  # UnicodeEncodeError is a ValueError
        pass
    from ..diagnostics import log_error
    log_error(text)  # kept for Settings > 'Save diagnostics...' (operator 2026-12-10)


def _apply_restore() -> str | None:
    """A data backup imported in Settings replaces the data now, before the database is opened."""
    from ..config import data_dir
    from ..data.backup import apply_pending_restore
    return apply_pending_restore(data_dir())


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


def license_gate(dialog_factory=None, verify_factory=None):
    """The installed application opens only with a valid license key (operator 2026-12-06, ``licensing``). Returns the
    license status, or None when there is no valid key and the user closed the license window."""
    from .. import licensing
    from ..config import data_dir
    if not licensing.required():
        return licensing.LicenseStatus(True, "Running from the source code - no license needed.")
    licensing.BACKUP_DIRS = licensing.default_backup_dirs()  # key kept per computer, not only per profile (2026-12-07)
    st = licensing.installed_status(data_dir())
    from .license_dialog import LicenseDialog, VerifyDialog
    if st.valid:
        # The saved key is kept across updates; it must still be in the License Manager's list (2026-12-07).
        from ..online import keylist
        key = licensing.installed_key(data_dir())
        kl = keylist.check(key, data_dir())
        if kl.result == keylist.LISTED:
            return st
        if kl.result == keylist.UNAVAILABLE:  # no connection: 'Try again', never 'enter the key'
            dlg = (verify_factory or VerifyDialog)(data_dir(), key, kl.reason)
            res = dlg.exec()
            if res == QDialog.DialogCode.Accepted:
                return st
            if res != VerifyDialog.NOT_LISTED:  # quit
                return None
            kl = dlg.last
        st = licensing.LicenseStatus(False, kl.reason)  # revoked, deleted or expired: a new key is needed
    dlg = (dialog_factory or LicenseDialog)(data_dir(), reason=st.reason, startup=True)
    if dlg.exec() == LicenseDialog.DialogCode.Accepted and dlg.status is not None and dlg.status.valid:
        return dlg.status
    return None


def _migrate_from_dispatch_assistant() -> str:
    """Rebrand (operator 2026-12-06): first start of the installed ClearToGo copies the old installation's data and
    user settings. Never stops the start-up."""
    import os
    copied = ""
    try:
        from .theme import migrate_old_settings
        migrate_old_settings()
        if getattr(sys, "frozen", False) and not os.environ.get("CLEARTOGO_DATA_DIR"):
            from ..config import data_dir
            from ..data.rebrand import migrate_old_data
            copied = migrate_old_data(data_dir())
    except Exception as exc:  # noqa: BLE001
        _log_error(f"Copy from Dispatch Assistant failed: {exc}")
    return copied


def run(argv: list[str] | None = None) -> int:
    from ..online.app_update import startup_hook
    startup_hook()  # installed application: Velopack install / update steps first (OPR-UPD-001)
    # crisp scaling at fractional Windows display settings (125 %, 150 %, ...)
    _windows_taskbar_id()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ClearToGo")
    app.setStyle("Fusion")
    copied_from = _migrate_from_dispatch_assistant()
    app.setWindowIcon(app_icon())
    apply_theme(app, saved_mode(), save=False)
    TitleBarStyler.install(app)  # title bars in the app colours (Windows 11)
    from .theme import CalendarStyler
    CalendarStyler.install(app)  # clean calendar pop-ups (operator 2026-12-26)
    from .animations import install as _animations
    _animations(app)  # tab / page fade and button press (operator 2026-12-25)
    sys.excepthook = _excepthook
    lic = license_gate()
    if lic is None:  # no valid license key and the user quit the license window
        return 0
    try:
        restored = _apply_restore()
        services = Services()
        win = MainWindow(services)
    except Exception as exc:  # noqa: BLE001 - damaged / locked / unreadable database: say so, never start half-loaded
        # run.bat starts pythonw (no console): without this dialog the application simply did not appear
        _log_error("".join(traceback.format_exception(exc)))
        QMessageBox.critical(None, f"{APP_NAME} cannot start", startup_error_text(exc))
        return 1
    windows_taskbar_icon(win)  # before show: the taskbar button is created with the right identity and icon
    win.show()
    try:  # Start menu shortcut of the Setup Builder, if the install / update hook could not make it
        from .. import shortcuts
        from ..config import data_dir
        from .. import __version__ as _ver
        shortcuts.ensure(data_dir(), _ver)
    except Exception:  # noqa: BLE001 - never stops ClearToGo
        pass
    from .. import licensing
    if licensing.required():
        from ..config import data_dir
        from .license_dialog import LicenseWatch
        win._license_watch = LicenseWatch(win, data_dir())
    if lic.warn:
        win.statusBar().showMessage(lic.text, 0)
    if restored:
        QMessageBox.information(win, "Data restored", "The data backup was restored:" + chr(10) + restored + chr(10) * 2
                                + "The previous data was kept in the data folder ('before-restore-...').")
    if copied_from:
        QMessageBox.information(win, "Welcome to ClearToGo", "Dispatch Assistant is now ClearToGo." + chr(10) * 2
                                + "Your data and settings were copied from the old installation:" + chr(10)
                                + copied_from + chr(10) * 2 + "You can uninstall 'Dispatch Assistant' (Windows Settings > "
                                "Apps) once ClearToGo works - your data stays in ClearToGo.")
    return app.exec()


SETUP_BUILDER_ARG = "--setup-builder"


def setup_builder_relaunch() -> list[tuple[int, str]]:
    """Taskbar identity of the Setup Builder window: its own ID, name and icon; installed: started again with
    'ClearToGo.exe --setup-builder' (the Start menu shortcut, cleartogo/shortcuts.py)."""
    from setupbuilder.app import APP_ID, ICON_FILE, TITLE
    values = [(5, APP_ID), (4, TITLE), (3, f"{ICON_FILE},0")]
    if getattr(sys, "frozen", False):
        from ..config import program_exe
        values.insert(1, (2, f'"{program_exe()}" {SETUP_BUILDER_ARG}'))
    return values


def run_setup_builder(argv: list[str] | None = None) -> int:
    """ClearToGo Setup Builder in the installed program (operator 2026-12-12): every customer gets it, and it opens
    only with a valid ClearToGo license key - the same check (key + key list) as ClearToGo. No other network use."""
    from setupbuilder.app import APP_ID, MainWindow as BuilderWindow, prepare
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except (AttributeError, OSError):  # pragma: no cover
            pass
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setOrganizationName("ClearToGo")
    app.setStyle("Fusion")
    from setupbuilder.app import icon
    app.setWindowIcon(icon())
    apply_theme(app, saved_mode(), save=False)  # the license window in ClearToGo's look
    sys.excepthook = _excepthook
    if license_gate() is None:  # no valid license key and the user closed the license window
        return 0
    app.setStyleSheet("")  # the Setup Builder has its own (light) design
    prepare(app)
    try:
        win = BuilderWindow()
    except Exception as exc:  # noqa: BLE001 - say why instead of not appearing
        _log_error("".join(traceback.format_exception(exc)))
        QMessageBox.critical(None, "ClearToGo Setup Builder cannot start", f"{type(exc).__name__}: {exc}")
        return 1
    windows_taskbar_icon(win, setup_builder_relaunch())
    win.show()
    return app.exec()
