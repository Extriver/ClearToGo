"""Flight packages folder (automatic import) and the archive 1 h after STD (operator 2026-12-24).
FICTIONAL packages (see test_flight_package)."""

import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from PySide6 import QtWidgets

from cleartogo.data import package_inbox as pi
from test_flight_package import AFP, MET, NOTAM, OFP, STAMP

UTC = timezone.utc


def _write_package(folder, flight="XY123", dof=None, age_s=120):
    """A fictional package; the ATC plan's date of flight is ``dof`` (default tomorrow), files ``age_s`` old."""
    folder.mkdir(parents=True, exist_ok=True)
    dof = dof or (datetime.now(UTC) + timedelta(days=1))
    afp = AFP.replace("DOF/261223", f"DOF/{dof:%y%m%d}").replace("XY123", flight)
    for kind, text in (("OFP", OFP.replace("XY123", flight)), ("AFP12", afp), ("MET", MET), ("NOTAM", NOTAM)):
        f = folder / f"{kind}_{STAMP.format(t='1850').replace('XY123', flight)}.txt"
        f.write_text(text, encoding="utf-8")
        os.utime(f, (time.time() - age_s,) * 2)
    return folder


class FakeRepo:
    def __init__(self):
        self.rows, self.next = {}, 1

    def save_flow(self, fid, state, result):
        fid = fid or self.next
        self.next = max(self.next, fid + 1)
        self.rows[fid] = (dict(state), dict(result))
        return fid

    def flow_packages(self):
        return {st["package_key"]: {"id": i, "mtime": st.get("package_mtime"), "pending": bool(st.get("package_pending")),
                                    "state": st, "result": r} for i, (st, r) in self.rows.items() if st.get("package_key")}


def test_archive_once_the_sta_has_passed():
    sta = datetime(2026, 12, 24, 10, 31, tzinfo=UTC)
    assert not pi.is_archived(sta, sta - timedelta(minutes=1))
    assert pi.is_archived(sta, sta + timedelta(minutes=1))
    assert not pi.is_archived(None)
    # by hand: never a future flight; 'back to active' always wins
    assert not pi.is_archived(sta, sta - timedelta(hours=2), manual=True)
    assert pi.is_archived(None, manual=True)
    assert not pi.is_archived(sta, sta + timedelta(hours=2), manual=False)


def test_package_sta_is_the_scheduled_one(tmp_path):
    from cleartogo.parsers.flight_package import read_package
    pkg = read_package([str(_write_package(tmp_path / "XY123", dof=datetime(2026, 12, 23, tzinfo=UTC)))])
    assert pi.package_sta(pkg) == datetime(2026, 12, 24, 11, 0, tzinfo=UTC)   # OFP STA 1100, the next day


def test_packages_are_found_per_subfolder_and_loose_files(tmp_path):
    _write_package(tmp_path / "XY123")
    _write_package(tmp_path, flight="XY456")                     # loose files in the folder itself
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "notes.txt").write_text("x", encoding="utf-8")
    refs = pi.find_packages(tmp_path)
    assert [r.key for r in refs] == [str((tmp_path / "XY123").resolve()), f"{tmp_path.resolve()}|XY456_23DEC2026"]
    assert pi.package_identity([str(tmp_path / "XY123")])[0] == refs[0].key
    loose = [str(p) for p in tmp_path.glob("*_XY456_*.txt")]
    assert pi.package_identity(loose, tmp_path)[0] == refs[1].key
    inner = [str(p) for p in (tmp_path / "XY123").iterdir()]
    assert pi.package_identity(inner, tmp_path)[0] == refs[0].key   # files picked inside the sub-folder


def test_scan_adds_refreshes_and_flags_updates(tmp_path):
    repo = FakeRepo()
    _write_package(tmp_path / "XY123")
    res = pi.scan(repo, tmp_path)
    assert res.added == ["XY123 XAAA-XBBB"] and len(repo.rows) == 1
    st, result = repo.rows[1]
    assert result == {"package": "new"} and st["package_pending"] and st["flight_no"] == "XY123"
    assert pi.scan(repo, tmp_path).changed is False                  # nothing new: not read again
    # newer files while not opened yet: refreshed, still 'New package'
    for f in (tmp_path / "XY123").iterdir():
        os.utime(f, (time.time() - 60,) * 2)
    assert pi.scan(repo, tmp_path).updated == ["XY123 XAAA-XBBB"] and repo.rows[1][1] == {"package": "new"}
    # opened and calculated (no longer pending), then newer files: flagged, everything kept
    repo.rows[1] = ({**repo.rows[1][0], "package_pending": False, "captain": "EXPERIENCED"}, {"edto": "GO"})
    for f in (tmp_path / "XY123").iterdir():
        os.utime(f, (time.time() - 30,) * 2)
    pi.scan(repo, tmp_path)
    st, result = repo.rows[1]
    assert result == {"edto": "GO", "package_updated": True} and st["captain"] == "EXPERIENCED"
    assert len(repo.rows) == 1


def test_scan_waits_for_copying_and_skips_flown_flights(tmp_path):
    repo = FakeRepo()
    _write_package(tmp_path / "NEW", age_s=2)                        # still being copied
    _write_package(tmp_path / "OLD", flight="XY456", dof=datetime.now(UTC) - timedelta(days=3))
    cache = {}
    res = pi.scan(repo, tmp_path, skip_cache=cache)
    assert res.waiting == 1 and res.added == []
    assert len(res.skipped) == 1 and "already landed" in res.skipped[0]
    assert pi.scan(repo, tmp_path, skip_cache=cache).skipped == []   # remembered: not read again


# ------------------------------------------------------------------------------------------------ UI
@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_folder_flight_opens_imports_and_archive_lists(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    repo = p.services.repo
    inbox = _write_package(tmp_path / "inbox" / "XY123")
    res = p.scan_packages(tmp_path / "inbox")
    assert res.added == ["XY123 XAAA-XBBB"]
    p.refresh_flights()
    fid = next(f["id"] for f in repo.list_flows() if f["flight_number"] == "XY123")
    assert p.active_btn.text().startswith("Active (") and p.flight_list.count() >= 1
    # opening it fills the flight from the package into the SAME saved flight (captain asked: not in tests)
    monkeypatch.setattr(type(p), "_ask_captain", lambda self, flight: False)
    assert p.load_flow(fid)
    assert p.flow_id == fid and p.flight_no.text() == "XY123" and "XDDD" in [r[0] for r in p._edto_rows(raw=True)]
    st = p.flow_state()
    assert st["package_key"] == str(inbox.resolve()) and st["package"] == [str(inbox)]
    p.captain.setCurrentIndex(p.captain.findData("EXPERIENCED"))
    p.dispatcher.setText("Test")
    p._save_flow()
    saved = repo.get_flow(fid)
    assert not saved.get("package_pending") and saved["package_key"] == str(inbox.resolve())
    assert p.scan_packages(tmp_path / "inbox").changed is False      # not imported twice
    # archive: a flight whose STD was more than 1 h ago
    old = (datetime.now(UTC) - timedelta(hours=2)).replace(microsecond=0)
    repo.save_flow(None, {"flight_no": "XY999", "dep": "XAAA", "dest": "XBBB", "std": old.isoformat(),
                          "sta": (old + timedelta(hours=1)).isoformat()}, {})
    p.refresh_flights()
    names = lambda: [p.flight_list.item(i).data(0x0101) for i in range(p.flight_list.count())]  # noqa: E731
    assert not any("XY999" in (n or "") for n in names())
    p.archive_btn.click()
    assert any("XY999" in (n or "") for n in names()) and p.archive_btn.text() == "Archive (1)"
    home = win.page("Dashboard")
    home.refresh()
    assert home.seg_btns["archive"].text() == "Archive (1)"
    home.set_segment("archive")
    assert home.flows.rowCount() == 1 and home.flows.item(0, 1).text() == "XY999"
    assert home.t_import.objectName() == "Import"


def test_automatic_look_reads_in_the_background(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.pages import dispatch_flow as df
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    _write_package(tmp_path / "inbox" / "XY777", flight="XY777")
    monkeypatch.setattr(df, "packages_folder", lambda auto_only=True: tmp_path / "inbox")
    p._scan_in_background()
    assert p._inbox_job is not None
    for _ in range(200):                     # wait for the reading thread
        if all(f.done() for _r, f in p._inbox_job[0]):
            break
        time.sleep(0.05)
    p._poll_background_scan()
    assert p._inbox_job is None
    assert [f["flight_number"] for f in p.services.repo.list_flows()].count("XY777") == 1
    p._scan_in_background()
    assert p._inbox_job is None              # nothing new: nothing read


def test_refresh_button_looks_now(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.pages import dispatch_flow as df
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    _write_package(tmp_path / "inbox" / "XY888", flight="XY888", age_s=5)      # copied 5 s ago
    monkeypatch.setattr(df, "packages_folder", lambda auto_only=True: tmp_path / "inbox")
    p._scan_in_background()
    assert p._inbox_job is None                  # automatic look: waits 20 s after the last change
    p.refresh_list_btn.click()                   # Refresh: 3 s is enough
    assert p._inbox_job is not None
    for _ in range(200):
        if all(f.done() for _r, f in p._inbox_job[0]):
            break
        time.sleep(0.05)
    p._poll_background_scan()
    assert "XY888" in [f["flight_number"] for f in p.services.repo.list_flows()]
    home = win.page("Dashboard")
    home.refresh()
    assert any(home.flows.item(r, 1).text() == "XY888" for r in range(home.flows.rowCount()))


def test_home_import_tile_stays_on_home_when_cancelled(qapp, tmp_path, monkeypatch):
    from cleartogo.ui.pages import dashboard as dash
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    win.navigate("Dashboard")
    home = win.page("Dashboard")
    monkeypatch.setattr(dash.QFileDialog, "getExistingDirectory", lambda *a, **k: "")
    home.t_import.click()
    assert win.current_page_name() == "Dashboard"                     # cancelled: still on the board
    pkg = _write_package(tmp_path / "XY321", flight="XY321")
    monkeypatch.setattr(dash.QFileDialog, "getExistingDirectory", lambda *a, **k: str(pkg))
    monkeypatch.setattr(type(p), "_ask_captain", lambda self, flight: False)
    home.t_import.click()
    assert win.current_page_name() == "Dispatch Flow" and p.flight_no.text() == "XY321"


def test_flight_archived_and_restored_by_hand(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    win, p = _flow(tmp_path, monkeypatch)
    repo = p.services.repo
    from cleartogo.ui.pages import dispatch_flow as df
    told = []
    monkeypatch.setattr(df.QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    soon = (datetime.now(UTC) + timedelta(hours=5)).replace(microsecond=0)
    old = (datetime.now(UTC) - timedelta(hours=5)).replace(microsecond=0)
    landed = (datetime.now(UTC) - timedelta(minutes=10)).replace(microsecond=0)
    future = repo.save_flow(None, {"flight_no": "XY500", "dep": "XAAA", "dest": "XBBB", "std": soon.isoformat(),
                                   "sta": (soon + timedelta(hours=3)).isoformat()}, {})
    fid = repo.save_flow(None, {"flight_no": "XY501", "dep": "XAAA", "dest": "XBBB", "std": old.isoformat(),
                                "sta": (old + timedelta(hours=9)).isoformat()}, {})     # airborne: STA ahead
    repo.set_flow_archived(fid, None)
    oid = repo.save_flow(None, {"flight_no": "XY502", "dep": "XAAA", "dest": "XBBB", "std": old.isoformat(),
                                "sta": landed.isoformat()}, {})
    p.active_btn.click()
    p.refresh_flights()
    item = lambda fno: next(p.flight_list.item(i) for i in range(p.flight_list.count())  # noqa: E731
                            if fno in p.flight_list.item(i).data(0x0101))
    assert "XY502" not in [p.flight_list.item(i).data(0x0101).split()[0] for i in range(p.flight_list.count())]
    p.archive_listed(item("XY501"), True)                       # still airborne: refused
    assert "archived" not in repo.get_flow(fid) and "has not landed yet" in told[-1]
    p.archive_listed(item("XY500"), True)                       # future flight: refused
    assert "archived" not in repo.get_flow(future)
    p.archive_btn.click()                                        # XY502 landed: archived by itself
    p.archive_listed(item("XY502"), False)                       # brought back by hand
    p.active_btn.click()
    assert "XY502" in item("XY502").data(0x0101)
    repo.save_flow(oid, {"flight_no": "XY502", "dep": "XAAA", "dest": "XBBB", "sta": landed.isoformat()}, {})
    assert repo.get_flow(oid)["archived"] is False               # recalculating keeps the choice
    p.archive_listed(item("XY502"), True)                        # landed: may be archived by hand
    assert repo.get_flow(oid)["archived"] is True
    home = win.page("Dashboard")
    home.refresh()
    count = lambda k: int(home.seg_btns[k].text().split("(")[1].rstrip(")"))  # noqa: E731
    assert count("upcoming") + count("airborne") == 3 and count("archive") == 1  # + helper's XY123
    assert count("airborne") >= 1                                # XY501: departed, STA ahead
    home.set_segment("archive")
    home.flows.selectRow(0)
    home._archive_flow(False)                                    # board: 'Move back to active'
    assert count("upcoming") + count("airborne") == 4 and repo.get_flow(oid)["archived"] is False


def test_refresh_adds_flown_flights_to_the_archive(tmp_path):
    repo = FakeRepo()
    # two days back: the overnight flight (STD 19xxZ, STA 07xxZ next day) has surely landed whatever the hour
    _write_package(tmp_path / "OLD", flight="XY456", dof=datetime.now(UTC) - timedelta(days=2))
    assert pi.scan(repo, tmp_path).skipped and not repo.rows            # automatic look: not added
    res = pi.scan(repo, tmp_path, flown_too=True)                         # Refresh: added, to the archive
    assert res.added == [] and res.to_archive[0].startswith("XY456 XAAA-XBBB (STA ") and len(repo.rows) == 1


def test_archive_package_moves_folders_and_loose_files(tmp_path):
    root, arch = tmp_path / "packages", tmp_path / "archive"
    sub = _write_package(root / "XY123")
    new = pi.archive_package({"package": [str(sub)]}, root, arch)              # a package sub-folder: moved whole
    assert new == [str(arch / "XY123")] and not sub.exists() and (arch / "XY123").is_dir()
    sub2 = _write_package(root / "XY123")                                        # same name again: nothing overwritten
    assert pi.archive_package({"package": [str(sub2)]}, root, arch) == [str(arch / "XY123 (2)")]
    _write_package(root, flight="XY124")                                         # loose files in the folder itself
    files = sorted(str(f) for f in root.iterdir() if f.is_file())
    new = pi.archive_package({"package": files, "package_key": f"{root}|XY124_23DEC2026"}, root, arch)
    assert len(new) == 4 and all(p.startswith(str(arch / "XY124_23DEC2026")) for p in new)
    assert not any(f.is_file() for f in root.iterdir())
    outside = _write_package(tmp_path / "Downloads" / "XY125")                   # imported from elsewhere: stays
    assert pi.archive_package({"package": [str(outside)]}, root, arch) is None and outside.exists()
    assert pi.archive_package({"package": [str(_write_package(root / "XY126"))]}, root, root / "arch") is None


def test_archived_flight_package_moves_to_the_archive_folder(qapp, tmp_path, monkeypatch):
    from test_dispatch_aids import _flow
    from cleartogo.ui.pages import dispatch_flow as df
    from cleartogo.ui.theme import app_settings
    win, p = _flow(tmp_path, monkeypatch)
    root, arch = tmp_path / "packages", tmp_path / "archive"
    sub = _write_package(root / "XY777")
    monkeypatch.setattr(df, "packages_folder", lambda auto_only=True: root)
    landed = (datetime.now(UTC) - timedelta(minutes=10)).replace(microsecond=0)
    repo = p.services.repo
    fid = repo.save_flow(None, {"flight_no": "XY777", "dep": "XAAA", "dest": "XBBB", "sta": landed.isoformat(),
                                "package": [str(sub)], "package_key": str(sub.resolve())}, {})
    p.refresh_flights()                                         # no archive folder set: nothing moves
    assert sub.exists()
    app_settings().setValue(df.ARCHIVE_FOLDER_KEY, str(arch))
    p.refresh_flights()                                         # the minute look: archived -> moved
    st = repo.get_flow(fid)
    assert not sub.exists() and st["package"] == [str(arch / "XY777")] and st["package_archived"] == str(arch)
    assert st["package_key"] == str(sub.resolve())               # newer files for it still update this flight
    p.refresh_flights()                                         # moved once only
    assert (arch / "XY777").is_dir() and not (arch / "XY777 (2)").exists()
    settings = win.page("Settings")
    monkeypatch.setattr(df.QMessageBox, "warning", lambda *a, **k: None)
    settings.choose_archive_folder(str(root / "inside"))         # inside the packages folder: refused
    assert app_settings().value(df.ARCHIVE_FOLDER_KEY) == str(arch)
    settings.choose_archive_folder(clear=True)
    assert df.archive_folder() is None and "not set" in settings.arch_folder_lbl.text()
