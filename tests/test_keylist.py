"""License key list (operator 2026-12-07, OPR-LIC-001): a key works only while the License Manager lists it; offline the
last list for 7 days; the computer clock and files on the computer cannot extend a key (security audit 2026-12-07).
Own throwaway signing key; nothing is downloaded."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from cleartogo import licensing
from cleartogo.online import keylist

pytest.importorskip("cryptography")
T0 = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def keys(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    priv = Ed25519PrivateKey.generate()
    pub = licensing._b64e(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    monkeypatch.setattr(licensing, "PUBLIC_KEY", pub)
    monkeypatch.setattr(keylist, "download", lambda: (_ for _ in ()).throw(OSError("no network")))
    return priv


def _key(priv, lid="T-1", expires=None):
    return licensing.sign(licensing.License(lid, "Test Air", date(2026, 12, 1), expires), priv)


def signed_list(priv, published, *keys, prefix="CTGL1", product="ClearToGo"):
    """Same text the License Manager publishes (core.key_list)."""
    payload = {"v": 1, "p": product, "published": published.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "keys": sorted(keylist.fingerprint(k) for k in keys)}
    data = licensing._b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    return f"{prefix}.{data}.{licensing._b64e(priv.sign(f'{prefix}.{data}'.encode()))}"


def serve(monkeypatch, text, server_time=None):
    monkeypatch.setattr(keylist, "download", lambda: (text, server_time))


def offline(monkeypatch):
    def fail():
        raise OSError("no network")
    monkeypatch.setattr(keylist, "download", fail)


def test_fingerprint_is_the_license_managers():
    assert keylist.fingerprint("a b\nc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_key_works_only_while_listed(keys, tmp_path, monkeypatch):
    priv = keys
    a, b = _key(priv, "A"), _key(priv, "B")
    serve(monkeypatch, signed_list(priv, T0, a))
    assert keylist.check(a, tmp_path, T0).result == keylist.LISTED
    assert keylist.check(b, tmp_path, T0).result == keylist.NOT_LISTED  # never added / deleted
    serve(monkeypatch, signed_list(priv, T0 + timedelta(hours=1)))  # a revoked
    r = keylist.check(a, tmp_path, T0 + timedelta(hours=1))
    assert r.result == keylist.NOT_LISTED and "no longer active" in r.reason
    # An older copy never brings a revoked key back.
    serve(monkeypatch, signed_list(priv, T0, a))
    assert keylist.check(a, tmp_path, T0 + timedelta(hours=2)).result == keylist.NOT_LISTED


def test_fake_lists_are_refused(keys, tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    priv = keys
    a = _key(priv)
    other = Ed25519PrivateKey.generate()
    for text in (signed_list(other, T0, a),                         # another signing key (fake server)
                 signed_list(priv, T0, a, prefix="OCCL1"),          # another product's list
                 signed_list(priv, T0, a, product="OCC Hub"),
                 a, "", "CTGL1.x.y", "<html>rate limit</html>"):
        serve(monkeypatch, text)
        assert keylist.check(a, tmp_path / "x", T0).result == keylist.UNAVAILABLE
    # Changed last letter of a genuine list's signature: refused.
    good = signed_list(priv, T0, a)
    last = good[-1]
    serve(monkeypatch, good[:-1] + ("A" if last != "A" else "B"))
    assert keylist.check(a, tmp_path / "y", T0).result == keylist.UNAVAILABLE


def test_cached_list_edited_on_disk(keys, tmp_path, monkeypatch):
    priv = keys
    a, b = _key(priv, "A"), _key(priv, "B")
    serve(monkeypatch, signed_list(priv, T0, a))
    keylist.check(a, tmp_path, T0)
    p = tmp_path / keylist.LIST_FILE
    head, data, sig = p.read_text().strip().split(".")
    d = json.loads(licensing._b64d(data))
    d["keys"].append(keylist.fingerprint(b))
    p.write_text(f"{head}.{licensing._b64e(json.dumps(d).encode())}.{sig}")
    offline(monkeypatch)
    assert keylist.check(b, tmp_path, T0 + timedelta(hours=1)).result != keylist.LISTED


def test_offline_seven_days_then_connect(keys, tmp_path, monkeypatch):
    priv = keys
    a = _key(priv)
    serve(monkeypatch, signed_list(priv, T0, a))
    assert keylist.check(a, tmp_path, T0).result == keylist.LISTED
    offline(monkeypatch)
    assert keylist.check(a, tmp_path, T0 + timedelta(days=6)).result == keylist.LISTED
    r = keylist.check(a, tmp_path, T0 + timedelta(days=8))
    assert r.result == keylist.UNAVAILABLE and "no need to enter it again" in r.reason
    assert keylist.check(a, tmp_path / "new", T0).result == keylist.UNAVAILABLE  # never downloaded


def test_clock_and_files_cannot_extend_the_license(keys, tmp_path, monkeypatch):
    priv = keys
    expired, ok = _key(priv, "E", expires=date(2026, 11, 30)), _key(priv, "OK")
    back = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    # Online with the clock set back a month: GitHub's time counts.
    serve(monkeypatch, signed_list(priv, T0, expired, ok), server_time=T0)
    assert licensing.check(expired, today=back.date()).valid  # the computer clock alone is fooled
    r = keylist.check(expired, tmp_path, back)
    assert r.result == keylist.NOT_LISTED and "expired" in r.reason
    assert keylist.check(ok, tmp_path, back).result == keylist.LISTED
    # Offline with the clock set back: refused.
    offline(monkeypatch)
    assert keylist.check(expired, tmp_path, back).result == keylist.UNAVAILABLE
    assert keylist.check(ok, tmp_path, T0 + timedelta(days=3)).result == keylist.LISTED
    r = keylist.check(ok, tmp_path, T0 + timedelta(days=1))  # clock moved back again
    assert r.result == keylist.UNAVAILABLE and "clock" in r.reason
    # Offline 60 days with the state file written by hand, or with its date changed and the seal kept: refused.
    far = T0 + timedelta(days=60)
    st = tmp_path / keylist.STATE_FILE
    sealed = st.read_text().strip()
    st.write_text(far.isoformat())
    assert keylist.check(ok, tmp_path, far).result == keylist.UNAVAILABLE
    st.write_text(f"{far.isoformat()}|{far.isoformat()}|{sealed.rsplit('|', 1)[1]}")
    assert keylist.check(ok, tmp_path, far).result == keylist.UNAVAILABLE


def test_state_kept_in_every_backup_folder(keys, tmp_path, monkeypatch):
    """Putting back an old copy of one state file does not turn the time back: the newest copy counts."""
    priv = keys
    a = _key(priv)
    monkeypatch.setattr(licensing, "BACKUP_DIRS", [tmp_path / "roam", tmp_path / "prog"])
    serve(monkeypatch, signed_list(priv, T0, a), server_time=T0)
    keylist.check(a, tmp_path / "data", T0)
    old = (tmp_path / "data" / keylist.STATE_FILE).read_text()
    offline(monkeypatch)
    keylist.check(a, tmp_path / "data", T0 + timedelta(days=5))
    (tmp_path / "data" / keylist.STATE_FILE).write_text(old)  # one file put back
    assert keylist.check(a, tmp_path / "data", T0 + timedelta(hours=1)).result == keylist.UNAVAILABLE
    for d in ("data", "roam", "prog"):
        assert (tmp_path / d / keylist.STATE_FILE).is_file()


def test_the_list_is_read_without_an_access_code():
    """2026-12-07: the list is public (signed, fingerprints only): no access code in the program to extract."""
    import importlib.util
    import inspect
    assert importlib.util.find_spec("cleartogo.online.keylist_token") is None
    assert keylist.URL.startswith("https://raw.githubusercontent.com/Extriver/license-lists-public/")
    assert "Authorization" not in inspect.getsource(keylist._download_from_github)


def test_malformed_lists_never_crash(keys, tmp_path, monkeypatch):
    import random
    rnd = random.Random(7)
    a = _key(keys)
    good = signed_list(keys, T0, a)
    for i in range(3000):
        kind = i % 3
        if kind == 0:
            text = "".join(chr(rnd.randint(1, 0xD7FF)) for _ in range(rnd.randint(0, 300)))
        elif kind == 1:
            text = "CTGL1." + licensing._b64e(("{\"v\":1,\"keys\":" + "[" * rnd.randint(1, 3000)).encode()) + ".AAAA"
        else:
            j = rnd.randrange(len(good))
            text = good[:j] + chr(rnd.randint(32, 126)) + good[j + 1:]
        assert keylist.parse_list(text) is None or text == good
    serve(monkeypatch, "\x00" * 10)
    assert keylist.check(a, tmp_path, T0).result == keylist.UNAVAILABLE


def test_startup_gate_with_the_key_list(keys, tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui import app as ui_app
    from cleartogo.ui.license_dialog import LicenseDialog, VerifyDialog
    priv = keys
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CLEARTOGO_REQUIRE_LICENSE", "1")
    a = _key(priv)
    asked, verify = [], []

    class KeyWindow:
        DialogCode = LicenseDialog.DialogCode
        status = None

        def __init__(self, data, reason="", startup=False):
            asked.append(reason)

        def exec(self):
            return 0

    class Verify:
        def __init__(self, data, key, reason):
            verify.append(reason)

        def exec(self):
            return 0

    serve(monkeypatch, signed_list(priv, T0, a))
    licensing.install(a, tmp_path)
    assert ui_app.license_gate(KeyWindow, Verify).valid and not asked and not verify     # listed: opens
    offline(monkeypatch)
    assert ui_app.license_gate(KeyWindow, Verify).valid and not verify                   # offline, within 7 days
    (tmp_path / keylist.STATE_FILE).unlink()
    assert ui_app.license_gate(KeyWindow, Verify) is None and verify and not asked       # cannot verify: no key prompt
    serve(monkeypatch, signed_list(priv, datetime.now(timezone.utc)))                    # revoked
    assert ui_app.license_gate(KeyWindow, Verify) is None and "no longer active" in asked[-1]

    # The license window refuses a genuine key that is not listed, and does not save it.
    b = _key(priv, "B")
    dlg = LicenseDialog(tmp_path / "other")
    assert not dlg.activate(b) and "no longer active" in dlg.status.reason
    assert not (tmp_path / "other" / licensing.LICENSE_FILE).exists()

    # 'Try again' in the verify window: listed -> opens.
    serve(monkeypatch, signed_list(priv, datetime.now(timezone.utc), a))
    v = VerifyDialog(tmp_path, a, "no connection", try_update=False)
    assert v.retry() and v.result() == QtWidgets.QDialog.DialogCode.Accepted


def test_hourly_watch_closes_on_a_revoked_key(keys, tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui import license_dialog
    priv = keys
    a = _key(priv)
    licensing.install(a, tmp_path)
    shown, quit_ = [], []
    monkeypatch.setattr(license_dialog.QMessageBox, "warning", lambda *x: shown.append(x[2]))
    monkeypatch.setattr(license_dialog.QApplication, "quit", lambda: quit_.append(1))
    w = QtWidgets.QMainWindow()
    watch = license_dialog.LicenseWatch(w, tmp_path, every_ms=10_000_000)
    serve(monkeypatch, signed_list(priv, datetime.now(timezone.utc), a))
    watch.check(wait=True)
    app.processEvents()
    assert not shown and not quit_
    serve(monkeypatch, signed_list(priv, datetime.now(timezone.utc)))
    watch.check(wait=True)
    app.processEvents()
    assert quit_ and "no longer active" in shown[-1]
    w.close()


def test_the_activate_button_uses_the_pasted_key(keys, tmp_path, monkeypatch):
    """1.0.50 bug (2026-12-07): the button's clicked(bool) reached activate() as the key text (False), so every key got
    'No license key entered.'. Click the real button."""
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from cleartogo.ui.license_dialog import LicenseDialog
    a = _key(keys)
    serve(monkeypatch, signed_list(keys, datetime.now(timezone.utc), a))
    dlg = LicenseDialog(tmp_path)
    dlg.key.setPlainText(a)
    dlg.activate_btn.click()
    assert dlg.status.valid, dlg.status.reason
    assert licensing.installed_key(tmp_path) == "".join(a.split())


# ---------------------------------------------------------------- setup wizard (operator 2026-12-09)

def _setup(argv, monkeypatch, data):
    from cleartogo import setup_steps
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(data))
    return setup_steps.main([str(a) for a in argv])


def test_setup_wizard_activates_the_key_like_the_license_window(keys, tmp_path, monkeypatch):
    """ClearToGo-Setup.exe asks for the key during installation: same checks (incl. the key list), key from a file."""
    monkeypatch.setattr(licensing, "required", lambda: True)  # as the installed program
    data, out, key_file = tmp_path / "data", tmp_path / "out.txt", tmp_path / "key.txt"
    assert _setup(["--setup-info", out], monkeypatch, data) == 0
    code, state, _ = out.read_text(encoding="utf-8-sig").split("\n", 2)
    assert code == licensing.machine_code() and state == "NONE"

    a, revoked = _key(keys, "A"), _key(keys, "R")
    serve(monkeypatch, signed_list(keys, datetime.now(timezone.utc), a))
    key_file.write_text(revoked, encoding="utf-8")
    assert _setup(["--setup-activate", key_file, out], monkeypatch, data) == 0
    assert out.read_text(encoding="utf-8-sig").startswith("FAIL\n")  # not in the key list: refused, nothing saved
    assert licensing.installed_key(data) == ""

    key_file.write_text("﻿" + a[:40] + "\n" + a[40:] + "\n", encoding="utf-8")  # pasted with a line break
    assert _setup(["--setup-activate", key_file, out], monkeypatch, data) == 0
    result = out.read_text(encoding="utf-8-sig")
    assert result.startswith("OK\n") and "Test Air" in result
    assert licensing.installed_key(data) == "".join(a.split())
    _setup(["--setup-info", out], monkeypatch, data)
    assert out.read_text(encoding="utf-8-sig").split("\n")[1] == "LICENSED"


def test_setup_wizard_offline_key_is_not_saved(keys, tmp_path, monkeypatch):
    monkeypatch.setattr(licensing, "required", lambda: True)
    key_file, out = tmp_path / "key.txt", tmp_path / "out.txt"
    key_file.write_text(_key(keys), encoding="utf-8")
    _setup(["--setup-activate", key_file, out], monkeypatch, tmp_path / "data")  # keys fixture: no network
    result = out.read_text(encoding="utf-8-sig")
    assert result.startswith("FAIL\n") and "internet" in result
    assert licensing.installed_key(tmp_path / "data") == ""


def test_setup_steps_leave_normal_starts_alone(tmp_path, monkeypatch):
    from cleartogo import setup_steps
    monkeypatch.delenv(setup_steps.SETUP_ENV, raising=False)
    assert setup_steps.main([]) is None
    assert setup_steps.main(["--veloapp-install", "1.0.60"]) is None  # Velopack hooks: handled by the program
    monkeypatch.setenv(setup_steps.SETUP_ENV, "1")  # started by Velopack's installer inside the wizard
    assert setup_steps.main([]) == 0
    assert setup_steps.main(["--veloapp-install", "1.0.60"]) is None  # hooks still run
    monkeypatch.setenv(setup_steps.SETUP_ENV, "")  # cleared by the wizard before 'Launch ClearToGo'
    assert setup_steps.main([]) is None
