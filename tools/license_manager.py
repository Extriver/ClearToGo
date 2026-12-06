"""ClearToGo License Manager - the OPERATOR's tool for making license keys (never part of the installed application).

    license_manager.bat            (or: .venv\\Scripts\\python.exe tools\\license_manager.py)

The private signing key is kept in %USERPROFILE%\\ClearToGo-license-keys\\private_key.pem - outside the project, never
committed or sent anywhere. Whoever has that file can make ClearToGo license keys: keep a backup on company media.
Every key made is listed in issued.csv in the same folder.
"""

from __future__ import annotations

import csv
import secrets
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cleartogo import licensing  # noqa: E402

KEYS_DIR = Path.home() / "ClearToGo-license-keys"
PRIVATE = "private_key.pem"
LOG = "issued.csv"


def create_keys(folder: Path = KEYS_DIR) -> str:
    """Make the signing key pair once. Returns the public key (to put in cleartogo/licensing.py)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / PRIVATE
    if path.exists():
        raise FileExistsError(f"{path} already exists - a new key would make every issued license invalid.")
    key = Ed25519PrivateKey.generate()
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    return public_key_text(key)


def public_key_text(key) -> str:
    from cryptography.hazmat.primitives import serialization
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return licensing._b64e(raw)


def load_private(folder: Path = KEYS_DIR):
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key((folder / PRIVATE).read_bytes(), password=None)


def issue(customer: str, expires: Optional[date], machines: list[str], note: str = "",
          folder: Path = KEYS_DIR, today: Optional[date] = None) -> str:
    """Make a license key and record it in issued.csv. Returns the key text."""
    customer = customer.strip()
    if not customer:
        raise ValueError("Enter the customer name.")
    today = today or datetime.now(timezone.utc).date()
    if expires and expires < today:
        raise ValueError("The expiry date is in the past.")
    lic = licensing.License(f"{today:%Y%m%d}-{secrets.token_hex(3).upper()}", customer, today, expires,
                            [m.strip() for m in machines if m.strip()], note.strip())
    key = licensing.sign(lic, load_private(folder))
    log = folder / LOG
    new = not log.exists()
    with log.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["license_id", "customer", "issued", "expires", "computers", "note", "key"])
        w.writerow([lic.license_id, lic.customer, lic.issued, lic.expires or "never", " ".join(lic.machines) or "any",
                    lic.note, key])
    return key


# ---------------------------------------------------------------- window

def main() -> int:
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import (QApplication, QCheckBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QLabel,
                                   QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)
    app = QApplication.instance() or QApplication(sys.argv)
    if not (KEYS_DIR / PRIVATE).exists():
        QMessageBox.critical(None, "ClearToGo License Manager", f"No signing key in {KEYS_DIR}.")
        return 1
    dlg = QDialog()
    dlg.setWindowTitle("ClearToGo License Manager")
    dlg.resize(640, 520)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(f"Signing key: {KEYS_DIR / PRIVATE}  (keep it secret, keep a backup)"))
    form = QFormLayout()
    customer = QLineEdit()
    customer.setPlaceholderText("Airline / customer name")
    never = QCheckBox("No expiry")
    until = QDateEdit(QDate.currentDate().addYears(1))
    until.setCalendarPopup(True)
    never.toggled.connect(lambda on: until.setEnabled(not on))
    exp_row = QHBoxLayout()
    exp_row.addWidget(until)
    exp_row.addWidget(never)
    exp_row.addStretch(1)
    machines = QPlainTextEdit()
    machines.setPlaceholderText("Computer codes from the customer's ClearToGo (Settings > License), one per line.\n"
                                "Leave empty = the key works on any computer.")
    machines.setMaximumHeight(90)
    note = QLineEdit()
    form.addRow("Customer", customer)
    form.addRow("Valid until", exp_row)
    form.addRow("Computers", machines)
    form.addRow("Note", note)
    lay.addLayout(form)
    make = QPushButton("Create license key")
    lay.addWidget(make)
    out = QPlainTextEdit()
    out.setReadOnly(True)
    lay.addWidget(out, 1)
    copy = QPushButton("Copy key")
    copy.clicked.connect(lambda: (QApplication.clipboard().setText(out.toPlainText()), copy.setText("Copied")))
    lay.addWidget(copy)

    def create():
        try:
            d = until.date()
            key = issue(customer.text(), None if never.isChecked() else date(d.year(), d.month(), d.day()),
                        machines.toPlainText().splitlines(), note.text())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(dlg, "License key", str(exc))
            return
        out.setPlainText(key)
        copy.setText("Copy key")
        st = licensing.check(key, machine=(machines.toPlainText().split() or [None])[0])
        QMessageBox.information(dlg, "License key", "Key created and recorded in issued.csv.\n\n" + st.text)

    make.clicked.connect(create)
    dlg.show()
    return app.exec()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--create-keys":
        print(create_keys())
    else:
        sys.exit(main())
