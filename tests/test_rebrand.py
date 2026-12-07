"""Rebrand 'Dispatch Assistant' -> ClearToGo (operator 2026-12-06): the old installation's data and settings are copied
once; files exported by the old application still import; data folder and program folder stay apart."""

import json
import sqlite3
import zipfile

import pytest

from cleartogo import APP_NAME
from cleartogo.data import backup, rebrand


def test_name_and_folders():
    from cleartogo.config import DATA_FOLDER
    assert APP_NAME == "ClearToGo"
    # Velopack installs the program in %LOCALAPPDATA%\<pack id> and deletes it on uninstall: never the data folder
    text = open("packaging/build.ps1", encoding="utf-8").read()
    assert "--packId ClearToGo " in text and DATA_FOLDER != "ClearToGo"


def _old_install(local):
    old = local / rebrand.OLD_DATA_FOLDER
    (old / "oma_library").mkdir(parents=True)
    (old / "oma_library" / "doc.pdf").write_bytes(b"%PDF fictional")
    con = sqlite3.connect(old / backup.DB_NAME)
    con.execute("CREATE TABLE oma_documents (id INTEGER PRIMARY KEY, file_path TEXT)")
    con.execute("INSERT INTO oma_documents (file_path) VALUES (?)", (str(old / "oma_library" / "doc.pdf"),))
    con.commit()
    con.close()
    (old / "waypoints.json").write_text("{}", encoding="utf-8")
    (old / "restore-pending").mkdir()
    return old


def test_old_data_copied_once_and_left_untouched(tmp_path):
    local = tmp_path / "Local"
    old = _old_install(local)
    new = local / "ClearToGo-data"
    assert rebrand.migrate_old_data(new, local) == str(old)
    assert (new / backup.DB_NAME).is_file() and (new / "waypoints.json").is_file()
    assert not (new / "restore-pending").exists() and (new / rebrand.MARKER).is_file()
    path = sqlite3.connect(new / backup.DB_NAME).execute("SELECT file_path FROM oma_documents").fetchone()[0]
    assert path == str(new / "oma_library" / "doc.pdf")  # OM-A library re-linked to the new folder
    assert (old / backup.DB_NAME).is_file()  # old folder not changed
    assert rebrand.migrate_old_data(new, local) == ""  # only once: ClearToGo has its own database now


def test_nothing_to_copy(tmp_path):
    assert rebrand.migrate_old_data(tmp_path / "new", tmp_path / "Local") == ""
    assert not (tmp_path / "new").exists()


def test_files_from_the_old_application_still_import(tmp_path):
    from cleartogo.rules import oma_pack
    from cleartogo.rules.oma_rev41 import SUPERSEDES, oma_rules
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    assert data["format"] == "cleartogo/oma-rules"
    data["format"] = "dispatch-assistant/oma-rules"
    assert oma_pack.parse_pack(data).rules
    data["format"] = "something-else"
    with pytest.raises(oma_pack.PackError):
        oma_pack.parse_pack(data)
    # backup zip exported by Dispatch Assistant
    z = tmp_path / "old.zip"
    src = tmp_path / "src"
    src.mkdir()
    sqlite3.connect(src / backup.DB_NAME).close()
    backup.export_backup(z, src, src / backup.DB_NAME)
    with zipfile.ZipFile(z) as zf:
        items = {n: zf.read(n) for n in zf.namelist()}
    m = json.loads(items[backup.MANIFEST])
    assert m["format"] == "cleartogo/backup"
    m["format"] = "dispatch-assistant/backup"
    items[backup.MANIFEST] = json.dumps(m).encode()
    old = tmp_path / "old2.zip"
    with zipfile.ZipFile(old, "w") as zf:
        for n, b in items.items():
            zf.writestr(n, b)
    assert backup.read_backup(old)


def test_old_user_settings_copied(tmp_path):
    from PySide6.QtCore import QSettings
    from cleartogo.ui import theme
    old = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, *theme.OLD_SETTINGS)
    old.setValue("ui/theme", "dark")
    old.sync()
    assert theme.migrate_old_settings() >= 1
    assert theme.app_settings().value("ui/theme") == "dark"
    assert theme.migrate_old_settings() == 0  # ClearToGo has settings now - never overwritten


def test_oma_document_found_after_the_folder_moved(tmp_path, monkeypatch):
    """The database keeps the full path of the OM-A copy; after the project folder was renamed (2026-12-07) or a
    backup restored elsewhere, the copy of the same name in this computer's OM-A library folder is used."""
    from cleartogo import config
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    (tmp_path / "oma_library").mkdir()
    (tmp_path / "oma_library" / "abc_TEST.pdf").write_bytes(b"%PDF-1.4 test")
    assert config.oma_document_file(r"C:\old folder\data\oma_library\abc_TEST.pdf") == tmp_path / "oma_library" / "abc_TEST.pdf"
    assert config.oma_document_file(r"C:\old folder\data\oma_library\missing.pdf") is None
    assert config.oma_document_file("") is None
