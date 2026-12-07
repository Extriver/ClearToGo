"""License key window: shown at start when ClearToGo has no valid license, and from Settings > License."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QMessageBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from .. import licensing
from ..online import keylist


class LicenseDialog(QDialog):
    def __init__(self, data: Path, parent=None, reason: str = "", startup: bool = False):
        super().__init__(parent)
        self.data = Path(data)
        self.status: Optional[licensing.LicenseStatus] = None
        self.setWindowTitle("ClearToGo - license")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        head = QLabel("<b>ClearToGo needs a license key</b>" if startup else "<b>ClearToGo license</b>")
        lay.addWidget(head)
        self.msg = QLabel(reason or licensing.installed_status(self.data).text)
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        lay.addWidget(QLabel("This computer's code - send it to your ClearToGo supplier to get a key for it:"))
        row = QHBoxLayout()
        self.code = QLineEdit(licensing.machine_code())
        self.code.setReadOnly(True)
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(self.code.text()), copy.setText("Copied")))
        row.addWidget(self.code, 1)
        row.addWidget(copy)
        lay.addLayout(row)
        lay.addWidget(QLabel("License key:"))
        self.key = QPlainTextEdit()
        self.key.setPlaceholderText("Paste the license key (CTG1....)")
        self.key.setMaximumHeight(110)
        lay.addWidget(self.key)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.activate_btn = QPushButton("Activate")
        self.activate_btn.setObjectName("Primary")
        self.activate_btn.clicked.connect(lambda: self.activate())  # clicked(bool) would pass False as the key text
        close = QPushButton("Quit ClearToGo" if startup else "Close")
        close.clicked.connect(self.reject)
        btns.addWidget(self.activate_btn)
        btns.addWidget(close)
        lay.addLayout(btns)
        if startup:  # an older version may not read the key list at all: look for a newer one here too (2026-12-07)
            QTimer.singleShot(500, lambda: install_newer_version(self.msg))

    def activate(self, text: Optional[str] = None) -> bool:
        text = text if text is not None else self.key.toPlainText()
        st = licensing.check(text)
        if st.valid and licensing.required():
            # A key works only while the License Manager lists it (operator 2026-12-07): checked before it is saved.
            kl = keylist.check(text, self.data)
            if kl.result != keylist.LISTED:
                st = licensing.LicenseStatus(False, kl.reason, st.license)
            if kl.result == keylist.UNAVAILABLE:  # list not readable (e.g. moved by an older version): newer version?
                install_newer_version(self.msg)
        if st.valid:
            st = licensing.install(text, self.data)
        self.status = st
        if st.valid:
            self.accept()
            return True
        self.msg.setText(f"<span style='color:#c0392b;'>{st.reason}</span>")
        self.msg.setTextFormat(Qt.TextFormat.RichText)
        return False


class VerifyDialog(QDialog):
    """The saved key could not be checked against the key list (no connection): only 'Try again' and 'Quit' - the key
    is never asked for again because of this (operator 2026-12-07). A newer ClearToGo version, if there is one, is
    installed from here (the main window, where updates are normally installed, does not open)."""
    NOT_LISTED = 2  # exec() result: the key turned out revoked / expired - a new key is needed

    def __init__(self, data: Path, key: str, reason: str, parent=None, try_update: bool = True):
        super().__init__(parent)
        self.data, self.key_text, self.try_update = Path(data), key, try_update
        self.last = keylist.KeyListCheck(keylist.UNAVAILABLE, reason)
        self.setWindowTitle("ClearToGo - license")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Verifying the license</b>"))
        self.msg = QLabel(reason)
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.retry_btn = QPushButton("Try again")
        self.retry_btn.setObjectName("Primary")
        self.retry_btn.clicked.connect(self.retry)
        close = QPushButton("Quit ClearToGo")
        close.clicked.connect(self.reject)
        btns.addWidget(self.retry_btn)
        btns.addWidget(close)
        lay.addLayout(btns)
        if try_update:
            QTimer.singleShot(500, self.install_newer_version)

    def retry(self) -> bool:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            kl = self.last = keylist.check(self.key_text, self.data)
        finally:
            QApplication.restoreOverrideCursor()
        if kl.result == keylist.LISTED:
            self.accept()
            return True
        self.msg.setText(kl.reason)
        if kl.result == keylist.NOT_LISTED:  # revoked or expired: 'Try again' cannot help
            self.done(self.NOT_LISTED)
            return False
        if self.try_update:
            self.install_newer_version()
        return False

    def install_newer_version(self) -> None:
        install_newer_version(self.msg)


def install_newer_version(msg: QLabel) -> None:
    """Install a newer ClearToGo version at once, if there is one (installed program only), and restart. Used by the
    license windows, which open before the main window where updates are normally installed."""
    from ..online import app_update
    res = app_update.check()
    if not res.available:
        return
    msg.setText(f"A newer ClearToGo version ({res.available}) was found - installing it and restarting...")
    QApplication.processEvents()
    err = app_update.download_and_restart(res)
    if err:
        msg.setText(err)


class LicenseWatch(QObject):
    """Every hour (operator 2026-12-07): a key revoked or deleted in the License Manager, or a key list that could not
    be reached for 7 days, closes ClearToGo. The key itself stays saved."""
    result = Signal(object)

    def __init__(self, window, data: Path, every_ms: int = 3600 * 1000):
        super().__init__(window)
        self.window, self.data = window, Path(data)
        self.result.connect(self._on_result)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(every_ms)

    def check(self, wait: bool = False) -> None:
        # The key saved now (a new key entered in Settings replaces the one of the start).
        t = threading.Thread(target=lambda: self.result.emit(
            keylist.check(licensing.installed_key(self.data), self.data)), daemon=True)
        t.start()
        if wait:
            t.join()

    def _on_result(self, kl) -> None:
        if kl.result == keylist.LISTED:
            return
        self.timer.stop()
        QMessageBox.warning(self.window, "ClearToGo - license", kl.reason + "\n\nClearToGo will close now.")
        QApplication.quit()
