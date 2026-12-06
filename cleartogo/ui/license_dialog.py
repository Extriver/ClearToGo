"""License key window: shown at start when ClearToGo has no valid license, and from Settings > License."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from .. import licensing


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
        self.activate_btn.clicked.connect(self.activate)
        close = QPushButton("Quit ClearToGo" if startup else "Close")
        close.clicked.connect(self.reject)
        btns.addWidget(self.activate_btn)
        btns.addWidget(close)
        lay.addLayout(btns)

    def activate(self, text: Optional[str] = None) -> bool:
        st = licensing.install(text if text is not None else self.key.toPlainText(), self.data)
        self.status = st
        if st.valid:
            self.accept()
            return True
        self.msg.setText(f"<span style='color:#c0392b;'>{st.reason}</span>")
        self.msg.setTextFormat(Qt.TextFormat.RichText)
        return False
