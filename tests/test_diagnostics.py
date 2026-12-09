"""Save diagnostics (operator 2026-12-10): a text file for support - useful facts, and never a license key, OM-A text,
flight / weather data or a path with the Windows user name. Nothing is sent."""

from datetime import date

import pytest

from cleartogo import diagnostics, licensing


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_report_helps_support_and_hides_what_it_must(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cleartogo.data.database import Database
    from cleartogo.data.repository import Repository
    from cleartogo.data.demo import seed_reference_data
    profile = tmp_path / "Users" / "jane.doe"
    data = profile / "AppData" / "Local" / "ClearToGo-data"
    data.mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("LOCALAPPDATA", str(profile / "AppData" / "Local"))
    monkeypatch.setenv("APPDATA", str(profile / "AppData" / "Roaming"))
    priv = Ed25519PrivateKey.generate()
    monkeypatch.setattr(licensing, "PUBLIC_KEY", licensing._b64e(priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)))
    key = licensing.sign(licensing.License("L-77", "Test Air", date(2026, 12, 1), None), priv)
    licensing.install(key, data)
    db = data / "cleartogo.db"
    database = Database(db)
    repo = Repository(database)
    seed_reference_data(repo)
    secret_rule = repo.list_rules()[0]
    database.engine.dispose()
    diagnostics.log_error("Traceback: something failed in " + str(data / "x.py"), data)
    text = diagnostics.report(data, db)
    assert "ClearToGo diagnostics" in text and "Version:" in text and "Windows:" in text
    assert f"Computer code: {licensing.machine_code()}" in text
    assert "license L-77, Test Air, no expiry" in text
    assert "Rules:" in text and "Airports:" in text
    assert "something failed" in text
    assert key not in text and key.split(".")[2] not in text  # never the license key
    assert secret_rule.description and secret_rule.description not in text  # no rule contents
    assert "jane.doe" not in text and r"%LOCALAPPDATA%\ClearToGo-data" in text  # no user name in paths


def test_error_log_stays_small(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics, "LOG_MAX", 4000)
    for i in range(200):
        diagnostics.log_error(f"error number {i} " + "x" * 50, tmp_path)
    log = (tmp_path / diagnostics.ERROR_LOG).read_text(encoding="utf-8")
    assert len(log.encode()) <= 4000 and "error number 199" in log and "error number 0 " not in log
    assert log.startswith("--- ")  # cut at an entry, not in the middle of one


def test_settings_button_writes_the_file(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(tmp_path / "data"))
    win = MainWindow(Services(tmp_path / "d.db"))
    page = win.page("Settings")
    out = page.save_diagnostics(str(tmp_path / "diag.txt"))
    assert out and "ClearToGo diagnostics" in (tmp_path / "diag.txt").read_text(encoding="utf-8")
