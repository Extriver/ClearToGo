"""Installed application on a work computer (operator 2026-12-04): public installer WITHOUT the OM-A, OM-A rules pack
imported by the dispatcher, data backup, update check (OPR-UPD-001)."""

import json
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone

import pytest

from dispatch_assistant.core.enums import CheckCategory, Status, VerificationStatus
from dispatch_assistant.data import backup
from dispatch_assistant.rules import RuleSet, default_rules
from dispatch_assistant.rules import oma_pack
from dispatch_assistant.rules.oma_rev41 import SUPERSEDES, oma_rules

NOW = datetime(2026, 11, 16, 10, 7, tzinfo=timezone.utc)


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """The installed application: no built-in OM-A rules module, its own data folder."""
    monkeypatch.setitem(sys.modules, "dispatch_assistant.rules.oma_rev41", None)  # import -> ImportError
    monkeypatch.setenv("DISPATCH_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    oma_pack._cache.clear()
    yield tmp_path / "data"
    oma_pack._cache.clear()


def _pack_file(tmp_path, **change):
    p = tmp_path / "oma_rules.json"
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data.update(change)
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_pack_round_trip_keeps_every_rule():
    pack = oma_pack.parse_pack(json.loads(json.dumps(oma_pack.make_pack(oma_rules(), SUPERSEDES))))
    assert [oma_pack.rule_as_dict(r) for r in pack.rules] == [oma_pack.rule_as_dict(r) for r in oma_rules()]
    assert pack.supersedes == SUPERSEDES
    assert "OM-A rules" in pack.summary


@pytest.mark.parametrize("bad, why", [
    ({"format": "x"}, "not an OM-A rules pack"),
    ({"rules": []}, "no rules"),
    ({"format_version": 99}, "not supported"),
])
def test_pack_refuses_other_files(bad, why):
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data.update(bad)
    with pytest.raises(oma_pack.PackError, match=why):
        oma_pack.parse_pack(data)


def test_pack_refuses_foreign_or_verified_rules():
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data["rules"][0]["rule_id"] = "SYS-001"  # system / demo rules never come from a file
    with pytest.raises(oma_pack.PackError, match="only OM-A"):
        oma_pack.parse_pack(data)
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data["rules"][0]["verification_status"] = VerificationStatus.VERIFIED.value
    with pytest.raises(oma_pack.PackError, match="VERIFIED"):
        oma_pack.parse_pack(data)
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data["rules"][0]["parameters"] = {"x": float("nan")}
    with pytest.raises(oma_pack.PackError, match="not a number"):
        oma_pack.parse_pack(data)


def test_installed_app_without_oma_rules_is_unknown(installed):
    """No OM-A rules imported: no OM-A rule exists and every airport / flight is UNKNOWN (SYS-001)."""
    from dispatch_assistant.data.demo import demo_aircraft, demo_airports, demo_scenario
    from dispatch_assistant.engine import assess_flight
    from dispatch_assistant.rules.library import oma_source

    assert oma_source()[2] == "missing"
    rules = RuleSet(default_rules())
    assert not rules.has_oma_rules()
    assert not any(r.rule_id.startswith("OMA-") for r in default_rules())
    f, d = demo_scenario(NOW)
    airports = {a.icao: a for a in demo_airports()}
    ac = {a.code: a for a in demo_aircraft()}
    fa = assess_flight(f, airports.get, ac.get(f.aircraft_type), d, rules, now=NOW)
    assert fa.status == Status.UNKNOWN and fa.implemented_checks_status == Status.UNKNOWN
    assert fa.flight_checks[0].title == "OM-A rules not imported"
    for a in fa.airports:
        assert a.status in (Status.UNKNOWN, Status.INVALID)
        assert a.implemented_checks_status in (Status.UNKNOWN, Status.INVALID)
        miss = a.checks[0]
        assert miss.title == "OM-A rules not imported" and miss.status == Status.UNKNOWN
        assert miss.category == CheckCategory.OMA


def test_imported_pack_gives_the_same_rules(installed, tmp_path):
    builtin = [oma_pack.rule_as_dict(r) for r in oma_rules()]
    pack = oma_pack.install_pack(_pack_file(tmp_path))
    from dispatch_assistant.rules.library import oma_source
    rules, sup, where = oma_source()
    assert where == "imported" and sup == SUPERSEDES and len(pack.rules) == len(builtin)
    assert [oma_pack.rule_as_dict(r) for r in rules] == builtin
    assert RuleSet(default_rules()).has_oma_rules()
    superseded = {r.rule_id for r in default_rules() if r.verification_status == VerificationStatus.SUPERSEDED}
    assert set(SUPERSEDES) <= superseded


def test_bad_pack_changes_nothing(installed, tmp_path):
    good = oma_pack.install_pack(_pack_file(tmp_path))
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(oma_pack.PackError):
        oma_pack.install_pack(bad)
    assert len(oma_pack.installed_pack().rules) == len(good.rules)


# ------------------------------------------------------------------ data backup

def _data_folder(root):
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / "dispatch.db")
    con.execute("CREATE TABLE oma_documents (id INTEGER PRIMARY KEY, file_path TEXT)")
    con.execute("INSERT INTO oma_documents VALUES (1, ?)", (r"C:\old pc\data\oma_library\abc_OMA_TEST.pdf",))
    con.execute("CREATE TABLE flights (id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("INSERT INTO flights VALUES (1, 'DMO101')")
    con.commit()
    con.close()
    (root / "oma_library").mkdir()
    (root / "oma_library" / "abc_OMA_TEST.pdf").write_bytes(b"%PDF-1.4 fictional")
    (root / "waypoints.json").write_text("{}", encoding="utf-8")
    (root / "tripkit").mkdir()
    (root / "tripkit" / "kit.pdf").write_bytes(b"%PDF licensed")  # never in a backup
    return root


def test_backup_round_trip(tmp_path):
    src = _data_folder(tmp_path / "old")
    zpath = tmp_path / "backup.zip"
    info = backup.export_backup(zpath, src, src / "dispatch.db",
                                oma_pack=oma_pack.make_pack(oma_rules(), SUPERSEDES), app_version="1.0.5")
    assert info.contents[:2] == ["database", "OM-A rules"]
    with zipfile.ZipFile(zpath) as z:
        names = set(z.namelist())
    assert {"dispatch.db", "oma_rules.json", "waypoints.json", "oma_library/abc_OMA_TEST.pdf"} <= names
    assert not any(n.startswith("tripkit") for n in names)  # trip kit charts are downloaded again

    dst = tmp_path / "new"
    dst.mkdir()
    (dst / "dispatch.db").write_bytes(b"SQLite format 3\x00 old work-pc database")
    assert backup.read_backup(zpath).app_version == "1.0.5"
    backup.stage_restore(zpath, dst)
    assert backup.restore_pending(dst)
    assert (dst / "dispatch.db").read_bytes().endswith(b"old work-pc database")  # replaced only at the next start
    text = backup.apply_pending_restore(dst, now=datetime(2026, 12, 4, 12, 0))
    assert text and "1.0.5" in text and not backup.restore_pending(dst)
    con = sqlite3.connect(dst / "dispatch.db")
    assert con.execute("SELECT name FROM flights").fetchone() == ("DMO101",)
    path = con.execute("SELECT file_path FROM oma_documents").fetchone()[0]
    con.close()
    assert path == str(dst / "oma_library" / "abc_OMA_TEST.pdf")  # re-linked to this computer
    kept = dst / "before-restore-20261204-120000" / "dispatch.db"
    assert kept.read_bytes().endswith(b"old work-pc database")
    assert backup.apply_pending_restore(dst) is None


def test_backup_refuses_foreign_or_unsafe_zip(tmp_path):
    z1 = tmp_path / "other.zip"
    with zipfile.ZipFile(z1, "w") as z:
        z.writestr("readme.txt", "x")
    with pytest.raises(backup.BackupError, match="not a Dispatch Assistant data backup"):
        backup.read_backup(z1)
    src = _data_folder(tmp_path / "old")
    z2 = tmp_path / "b.zip"
    backup.export_backup(z2, src, src / "dispatch.db")
    z3 = tmp_path / "evil.zip"
    with zipfile.ZipFile(z2) as a, zipfile.ZipFile(z3, "w") as b:
        for i in a.infolist():
            b.writestr(i, a.read(i))
        b.writestr("../outside.txt", "x")
    with pytest.raises(backup.BackupError, match="unexpected files"):
        backup.stage_restore(z3, tmp_path / "new")
    assert not (tmp_path / "outside.txt").exists()
    nf = tmp_path / "notzip.zip"
    nf.write_bytes(b"nope")
    with pytest.raises(backup.BackupError):
        backup.read_backup(nf)


# ------------------------------------------------------------------ updates

def test_update_check_from_source_does_nothing():
    from dispatch_assistant.online import app_update
    res = app_update.check()
    assert not res.installed and not res.available and "source code" in res.text


class _Asset:
    Version = "1.0.9"


class _Info:
    TargetFullRelease = _Asset()


class _FakeManager:
    def __init__(self, info=None, fail=None):
        self.info, self.fail, self.applied = info, fail, False

    def get_current_version(self):
        return "1.0.5"

    def check_for_updates(self):
        if self.fail:
            raise RuntimeError(self.fail)
        return self.info

    def download_updates(self, info, progress=None):
        pass

    def apply_updates_and_restart(self, info):
        self.applied = True


def test_update_check_results():
    from dispatch_assistant.online import app_update
    res = app_update.check(lambda: _FakeManager(_Info()))
    assert res.installed and res.current == "1.0.5" and res.available == "1.0.9"
    assert "1.0.9 is available" in res.text
    assert app_update.check(lambda: _FakeManager(None)).text == "Up to date (version 1.0.5)."
    bad = app_update.check(lambda: _FakeManager(fail="no internet"))
    assert bad.error == "no internet" and not bad.available
    m = _FakeManager(_Info())
    assert app_update.download_and_restart(res, factory=lambda: m) == "" and m.applied


def _wait(qapp, cond, n=200):
    import time
    for _ in range(n):
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def _controller(win, info, applied, fail_download=""):
    from dispatch_assistant.online import app_update
    from dispatch_assistant.ui.updates import UpdateController
    m = _FakeManager(info)

    def downloader(r, progress):
        progress(50)
        return (None, fail_download) if fail_download else (m, "")
    return UpdateController(win, checker=lambda: app_update.check(lambda: _FakeManager(info)),
                            downloader=downloader, applier=lambda mgr, r: applied.append(r.available) or "")


def test_update_button_in_status_bar(qapp, monkeypatch):
    from PySide6.QtWidgets import QMainWindow
    from dispatch_assistant.ui import updates
    monkeypatch.setattr(updates, "AUTO_INSTALL_SECONDS", 0)
    win = QMainWindow()
    applied = []
    ctl = _controller(win, _Info(), applied)
    ctl.check(manual=False, wait=True)  # automatic check: only the status bar button, nothing installed
    qapp.processEvents()
    assert not ctl.button.isHidden() and ctl.button.text() == "Update to 1.0.9" and applied == []
    ctl.button.click()  # no question: the pop-up opens and installs
    assert _wait(qapp, lambda: applied == ["1.0.9"])
    ctl2 = _controller(win, None, [])
    ctl2.check(manual=False, wait=True)
    qapp.processEvents()
    assert ctl2.button.isHidden()


def test_check_for_updates_installs_at_once_without_question(qapp, monkeypatch):
    """Operator 2026-12-05 (as in the SMS application): Settings > 'Check for updates' with a newer version -> an
    'Updating' pop-up downloads, counts down and restarts; no question is asked."""
    from PySide6.QtWidgets import QMainWindow, QMessageBox
    from dispatch_assistant.ui import updates
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("must not ask"))
    infos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: infos.append(a[2]))
    win = QMainWindow()
    applied = []
    ctl = _controller(win, _Info(), applied)
    ctl.check(manual=True, wait=True)
    assert _wait(qapp, lambda: ctl.dialog is not None)
    dlg = ctl.dialog
    assert dlg.isVisible() and dlg.windowTitle() == "Updating Dispatch Assistant"
    assert _wait(qapp, lambda: "restarting in" in dlg.msg.text())  # countdown after the download
    assert dlg.bar.value() == 100 and applied == [] and dlg.close_btn.isHidden()
    assert _wait(qapp, lambda: applied == ["1.0.9"], n=600)
    assert infos == []
    # up to date: a message, no pop-up
    ctl2 = _controller(win, None, [])
    ctl2.check(manual=True, wait=True)
    qapp.processEvents()
    assert ctl2.dialog is None and infos and "Up to date" in infos[-1]
    # failed download: the pop-up says so and can be closed; nothing installed
    monkeypatch.setattr(updates, "AUTO_INSTALL_SECONDS", 0)
    bad = []
    ctl3 = _controller(win, _Info(), bad, fail_download="The update could not be downloaded: no internet")
    ctl3.check(manual=True, wait=True)
    assert _wait(qapp, lambda: ctl3.dialog is not None and not ctl3.dialog.close_btn.isHidden())
    assert "no internet" in ctl3.dialog.msg.text() and bad == []
    ctl3.dialog.close_btn.click()


def test_settings_check_for_updates_button(qapp, tmp_path):
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    win = MainWindow(Services(tmp_path / "u.db"))
    page = next(p for p in win.pages if type(p).__name__ == "SettingsPage")
    assert page.update_btn.text() == "Check for updates"
    win.close()


@pytest.fixture
def qapp():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_settings_import_oma_rules_and_backup(qapp, installed, tmp_path):
    """Work computer: starts without OM-A rules (UNKNOWN), imports the pack in Settings -> OM-A rules in the DB."""
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    services = Services(installed / "dispatch.db")
    win = MainWindow(services)
    page = next(p for p in win.pages if type(p).__name__ == "SettingsPage")
    page.refresh()
    assert "NOT imported" in page.oma_lbl.text() and not page.oma_export_btn.isEnabled()
    assert not services.repo.load_ruleset().has_oma_rules()
    assert page.import_oma_rules(str(_pack_file(tmp_path)))
    assert services.repo.load_ruleset().has_oma_rules()
    assert "imported pack" in page.oma_lbl.text() and page.oma_export_btn.isEnabled()
    assert not services.repo.rule_integrity_issues()
    out = tmp_path / "again.json"
    assert page.export_oma_rules(str(out))
    assert len(oma_pack.read_pack(out).rules) == len(oma_rules())
    zpath = tmp_path / "b.zip"
    assert page.export_backup(str(zpath))
    assert "OM-A rules" in backup.read_backup(zpath).contents
    assert page.import_backup(str(zpath), ask=False) and backup.restore_pending(installed)
    win.close()
