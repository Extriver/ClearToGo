"""Updates of the installed application (OPR-UPD-001, operator 2026-12-04 / 2026-12-05).

- Automatic check at start and every hour (operator 2026-12-05): a newer version shows 'Update to x.y.z' in the status bar.
- Settings > 'Check for updates' (and the status bar button): a newer version is installed at once, without a
  question (operator 2026-12-05, same logic as the SMS application). A pop-up announces it, shows the download,
  counts down a few seconds and the application restarts into the new version. If the download or the install fails
  the pop-up says so and the application stays usable.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout

from ..online import app_update
from ..online.app_update import UpdateCheck

AUTO_INSTALL_SECONDS = 3  # countdown after the download: time to notice the restart


class UpdateDialog(QDialog):
    """'Updating' pop-up: download progress, short countdown, then install and restart. No choice to make."""

    progress = Signal(int)
    downloaded = Signal(object, str)  # manager, error
    failed = Signal(str)

    def __init__(self, parent, result: UpdateCheck, downloader: Callable, applier: Callable,
                 seconds: Optional[int] = None):
        super().__init__(parent)
        self.result, self.downloader, self.applier = result, downloader, applier
        self.seconds = AUTO_INSTALL_SECONDS if seconds is None else seconds
        self.error = ""
        self.setWindowTitle("Updating Dispatch Assistant")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>Updating to version {result.available}</b>"
                      + (f"<br>Installed: {result.current}" if result.current else ""))
        lay.addWidget(head)
        self.msg = QLabel("Downloading the new version...")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        lay.addWidget(self.bar)
        note = QLabel("The application restarts by itself when the update is installed. Your data is not changed.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        self.close_btn.hide()  # only when the update failed
        lay.addWidget(self.close_btn, alignment=Qt.AlignmentFlag.AlignRight)
        self.progress.connect(self.bar.setValue)
        self.downloaded.connect(self._on_downloaded)
        self.failed.connect(self._on_failed)
        self._manager = None
        self._left = 0
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def start(self, wait: bool = False) -> None:
        def work():
            try:
                mgr, err = self.downloader(self.result, lambda p: self.progress.emit(int(p)))
            except Exception as exc:  # noqa: BLE001 - never crash the application for the updater
                mgr, err = None, f"The update could not be downloaded: {exc}"
            self.downloaded.emit(mgr, err)

        t = threading.Thread(target=work, daemon=True)
        t.start()
        if wait:
            t.join()

    def keyPressEvent(self, e) -> None:  # noqa: N802 - Qt API: Esc does not cancel a running update
        if e.key() == Qt.Key.Key_Escape and self.close_btn.isHidden():
            return
        super().keyPressEvent(e)

    def _on_downloaded(self, mgr, err: str) -> None:
        if err:
            self._on_failed(err)
            return
        self._manager = mgr
        self.bar.setValue(100)
        self._left = max(0, self.seconds)
        self._tick()  # shows the countdown, or installs at once when there is none
        if self.seconds > 0:
            self._timer.start()

    def _tick(self) -> None:
        if self._left > 0:
            self.msg.setText(f"Downloaded. Installing and restarting in {self._left} s...")
            self._left -= 1
            return
        self._timer.stop()
        self.msg.setText("Installing and restarting...")
        err = self.applier(self._manager, self.result)
        if err:
            self._on_failed(err)

    def _on_failed(self, err: str) -> None:
        self._timer.stop()
        self.error = err
        self.msg.setText(err + "\nYou can keep working; try 'Check for updates' again later.")
        self.close_btn.show()


class UpdateController(QObject):
    checked = Signal(object, bool)  # UpdateCheck, manual

    def __init__(self, window, checker: Optional[Callable[[], UpdateCheck]] = None,
                 downloader: Optional[Callable] = None, applier: Optional[Callable] = None):
        super().__init__(window)
        self.window = window
        self.checker = checker or app_update.check
        self.downloader = downloader or (lambda r, progress: app_update.download(r, progress))
        self.applier = applier or app_update.apply_and_restart
        self.last: Optional[UpdateCheck] = None
        self.busy = False
        self.dialog: Optional[UpdateDialog] = None
        self.button = QPushButton()
        self.button.setObjectName("Primary")
        self.button.hide()
        self.button.clicked.connect(lambda: self.install())
        window.statusBar().addPermanentWidget(self.button)
        self.checked.connect(self._on_checked)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.check(False))

    def start(self, first_delay_ms: int = 8000) -> None:
        """Automatic checks: shortly after start, then every hour (installed application only)."""
        QTimer.singleShot(first_delay_ms, lambda: self.check(False))
        self.timer.start(app_update.CHECK_EVERY_H * 3600 * 1000)

    def check(self, manual: bool = True, wait: bool = False) -> None:
        """``manual`` (Settings > 'Check for updates'): a newer version is installed at once, no question."""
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
            self.button.setToolTip(res.text + " Click to install it now - the application restarts.")
            self.button.show()
        else:
            self.button.hide()
        if hasattr(self.window, "on_update_checked"):
            self.window.on_update_checked(res)
        if manual:
            if res.available:
                self.install()
            else:
                QMessageBox.information(self.window, "Updates", res.text)

    def install(self, wait: bool = False) -> Optional[UpdateDialog]:
        """Install the version found: 'Updating' pop-up, download, countdown, restart. No question."""
        res = self.last
        if not res or not res.available:
            return None
        if self.dialog is not None and self.dialog.isVisible():
            return self.dialog
        dlg = UpdateDialog(self.window, res, self.downloader, self.applier)
        self.dialog = dlg
        dlg.show()
        dlg.start(wait=wait)
        return dlg
