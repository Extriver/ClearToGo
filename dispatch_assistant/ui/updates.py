"""Update prompt of the installed application (OPR-UPD-001, operator 2026-12-04): checks the public releases
repository at start and once a day; 'Update to x.y.z' in the status bar installs the new version and restarts."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QMessageBox, QPushButton

from ..online import app_update
from ..online.app_update import UpdateCheck


class UpdateController(QObject):
    checked = Signal(object, bool)  # UpdateCheck, manual
    install_failed = Signal(str)

    def __init__(self, window, checker: Optional[Callable[[], UpdateCheck]] = None,
                 installer: Optional[Callable[[UpdateCheck], str]] = None):
        super().__init__(window)
        self.window = window
        self.checker = checker or app_update.check
        self.installer = installer or (lambda r: app_update.download_and_restart(r))
        self.last: Optional[UpdateCheck] = None
        self.busy = False
        self.button = QPushButton()
        self.button.setObjectName("Primary")
        self.button.hide()
        self.button.clicked.connect(self.install)
        window.statusBar().addPermanentWidget(self.button)
        self.checked.connect(self._on_checked)
        self.install_failed.connect(self._on_failed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.check(False))

    def start(self, first_delay_ms: int = 8000) -> None:
        """Automatic checks: shortly after start, then every 24 h (installed application only)."""
        QTimer.singleShot(first_delay_ms, lambda: self.check(False))
        self.timer.start(app_update.CHECK_EVERY_H * 3600 * 1000)

    def check(self, manual: bool = True, wait: bool = False) -> None:
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                res = self.checker()
            except Exception as exc:  # noqa: BLE001 - checker never raises; belt and braces
                res = UpdateCheck(installed=True, error=str(exc))
            self.checked.emit(res, manual)

        t = threading.Thread(target=work, daemon=True)
        t.start()
        if wait:
            t.join()

    def _on_checked(self, res: UpdateCheck, manual: bool) -> None:
        self.busy = False
        self.last = res
        if res.available:
            self.button.setText(f"Update to {res.available}")
            self.button.setToolTip(res.text + " Click to install it and restart the application.")
            self.button.show()
        else:
            self.button.hide()
        if manual:
            QMessageBox.information(self.window, "Updates", res.text)
        if hasattr(self.window, "on_update_checked"):
            self.window.on_update_checked(res)

    def install(self, confirm: bool = True) -> None:
        res = self.last
        if not res or not res.available:
            return
        if confirm and QMessageBox.question(
                self.window, "Install update",
                f"Install version {res.available} now?" + chr(10) * 2
                + "The application closes, updates and starts again. Your data is not changed."
        ) != QMessageBox.StandardButton.Yes:
            return
        self.button.setEnabled(False)
        self.button.setText(f"Downloading {res.available}...")

        def work():
            err = self.installer(res)
            if err:
                self.install_failed.emit(err)

        threading.Thread(target=work, daemon=True).start()

    def _on_failed(self, err: str) -> None:
        self.button.setEnabled(True)
        if self.last and self.last.available:
            self.button.setText(f"Update to {self.last.available}")
        QMessageBox.warning(self.window, "Update", err)
