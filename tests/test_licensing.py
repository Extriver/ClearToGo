"""ClearToGo license keys (operator 2026-12-06). Tests use their own key pair - the operator's private key is never
needed (it is not in the project)."""

from datetime import date

import pytest

from cleartogo import licensing

pytest.importorskip("cryptography")
TODAY = date(2026, 12, 6)


@pytest.fixture
def keys(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    priv = Ed25519PrivateKey.generate()
    pub = licensing._b64e(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    monkeypatch.setattr(licensing, "PUBLIC_KEY", pub)
    return priv, pub


def _key(priv, **kw):
    lic = licensing.License(kw.pop("license_id", "T-1"), kw.pop("customer", "Test Air"), kw.pop("issued", TODAY), **kw)
    return licensing.sign(lic, priv)


def test_embedded_public_key_is_real():
    import base64
    assert not licensing.PUBLIC_KEY.startswith("__")
    assert len(base64.urlsafe_b64decode(licensing.PUBLIC_KEY + "=")) == 32


def test_valid_expiring_and_any_computer(keys):
    priv, _ = keys
    k = _key(priv, expires=date(2027, 1, 1))
    st = licensing.check(k, today=TODAY, machine="AAAA-BBBB-CCCC-DDDD")
    assert st.valid and st.days_left == 26 and st.warn and "Test Air" in st.text and "Expires in 26" in st.text
    assert licensing.check(k, today=date(2027, 1, 1)).valid  # last day included
    exp = licensing.check(k, today=date(2027, 1, 2))
    assert not exp.valid and "expired on 01 Jan 2027" in exp.reason
    forever = licensing.check(_key(priv), today=date(2040, 1, 1))
    assert forever.valid and forever.days_left is None and not forever.warn


def test_key_for_named_computers_only(keys):
    priv, _ = keys
    k = _key(priv, machines=["aaaa-bbbb-cccc-dddd", "1111-2222-3333-4444"])
    assert licensing.check(k, today=TODAY, machine="AAAA-BBBB-CCCC-DDDD").valid
    assert licensing.check("\n".join([k[:40], k[40:]]), today=TODAY, machine="1111222233334444").valid  # wrapped
    other = licensing.check(k, today=TODAY, machine="9999-9999-9999-9999")
    assert not other.valid and "not for this computer" in other.reason


def test_forged_or_damaged_keys_refused(keys):
    priv, _ = keys
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = _key(priv, expires=date(2027, 1, 1))
    pre, data, sig = k.split(".")
    import base64
    import json
    d = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
    d["expires"] = "2099-12-31"  # customer edits the expiry
    data2 = licensing._b64e(json.dumps(d, separators=(",", ":"), sort_keys=True).encode())
    assert "not valid" in licensing.check(f"{pre}.{data2}.{sig}", today=TODAY).reason
    assert "not valid" in licensing.check(_key(Ed25519PrivateKey.generate()), today=TODAY).reason  # other signer
    assert "not a ClearToGo" in licensing.check("hello", today=TODAY).reason
    assert "No license key" in licensing.check("  ", today=TODAY).reason


def test_install_keeps_only_valid_keys(keys, tmp_path):
    priv, _ = keys
    assert not licensing.install("CTG1.bad.key", tmp_path).valid
    assert licensing.installed_key(tmp_path) == ""
    k = _key(priv)
    assert licensing.install(k, tmp_path).valid and licensing.installed_status(tmp_path).valid


def test_machine_code_stable_and_anonymous():
    a = licensing.machine_code("guid-1")
    assert a == licensing.machine_code("guid-1") != licensing.machine_code("guid-2")
    assert len(a) == 19 and a.count("-") == 3 and "guid" not in a.lower()
    assert len(licensing.machine_code()) == 19


def test_startup_gate(keys, tmp_path, monkeypatch):
    """Installed application: no valid key -> license window; quitting it does not open ClearToGo."""
    from cleartogo.ui import app as ui_app
    priv, _ = keys
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(tmp_path))
    assert licensing.required() is False  # source code: no license needed
    assert ui_app.license_gate().valid
    monkeypatch.setenv("CLEARTOGO_REQUIRE_LICENSE", "1")
    shown = []

    class Quit:
        DialogCode = None
        status = None

        def __init__(self, data, reason="", startup=False):
            shown.append(reason)

        def exec(self):
            return 0
    assert ui_app.license_gate(Quit) is None and "No license key" in shown[-1]
    k = _key(priv)
    licensing.install(k, tmp_path)
    from cleartogo.online import keylist
    from tests.test_keylist import signed_list
    from datetime import datetime, timezone
    monkeypatch.setattr(keylist, "download", lambda: (signed_list(priv, datetime.now(timezone.utc), k), None))
    assert ui_app.license_gate(Quit).valid and len(shown) == 1  # valid, listed key: no window


def test_settings_license_group(keys, tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui.main_window import MainWindow
    from cleartogo.ui.services import Services
    priv, _ = keys
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(tmp_path))
    win = MainWindow(Services(tmp_path / "s.db"))
    page = next(p for p in win.pages if type(p).__name__ == "SettingsPage")
    page.refresh()
    assert "Computer code" in page.license_lbl.text() and "no license needed" in page.license_lbl.text()
    assert not page.enter_license("CTG1.x.y")
    assert page.enter_license(_key(priv, customer="ISRAIR"))
    assert "Licensed to ISRAIR" in page.license_lbl.text()
    assert page.copy_computer_code() == licensing.machine_code()
    win.close()


def test_every_changed_letter_is_refused(keys):
    """2026-12-07: a key changed in its last letter (base64's unused bits, e.g. ...6DA -> ...6DB) was accepted.
    Now every single-letter change of a key is refused."""
    priv, _ = keys
    k = _key(priv, expires=date(2027, 12, 7))
    assert licensing.check(k, today=TODAY).valid
    abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    accepted = [(i, c) for i in range(len(k)) if k[i] != "." for c in abc
                if c != k[i] and licensing.check(k[:i] + c + k[i + 1:], today=TODAY).valid]
    assert accepted == []


def test_key_survives_a_lost_data_folder_and_another_windows_user(keys, tmp_path, monkeypatch):
    """2026-12-07: the key is entered once per computer - a lost data folder or another Windows user of the same
    computer finds it in a backup copy and gets it back."""
    priv, _ = keys
    user1, user2, common = tmp_path / "user1", tmp_path / "user2", tmp_path / "common"
    monkeypatch.setattr(licensing, "BACKUP_DIRS", [common])
    k = _key(priv)
    assert licensing.install(k, user1).valid
    (user1 / licensing.LICENSE_FILE).unlink()                      # profile cleared
    assert licensing.installed_status(user1).valid
    assert (user1 / licensing.LICENSE_FILE).is_file()              # copied back
    assert licensing.installed_status(user2).valid                 # another Windows user, same computer
    (user1 / licensing.LICENSE_FILE).write_text("CTG1.bad.key", encoding="utf-8")
    assert licensing.installed_key(user1) == k                     # a broken copy does not hide the valid one
    assert (user1 / licensing.LICENSE_FILE).read_text(encoding="utf-8").strip() == k


def test_backup_dirs_only_for_the_real_data_folder(monkeypatch):
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", "C:/somewhere")
    assert licensing.default_backup_dirs() == []
    monkeypatch.delenv("CLEARTOGO_DATA_DIR")
    monkeypatch.setenv("PROGRAMDATA", "C:/ProgramData")
    assert any(str(d).replace("\\", "/") == "C:/ProgramData/ClearToGo" for d in licensing.default_backup_dirs())
