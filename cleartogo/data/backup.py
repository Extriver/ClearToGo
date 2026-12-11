"""Data backup: move this computer's data to another one (operator 2026-12-04, work computer).

One .zip file with the database (flights, airports, approach minima, rules and their history), the OM-A library
(registered OM-A PDF), the OM-A rules pack and the saved waypoints. The Jeppesen trip kit charts are NOT included
(about 1 GB): they are downloaded again on the other computer with the company trip kit link.

The backup holds company-confidential content (OM-A, chart minima): it is for company computers only.

Restoring: the file is checked and unpacked next to the data ('restore-pending'); the data is replaced the next
time the application starts, before the database is opened. The replaced data is kept in 'before-restore-<time>'.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Optional

FORMAT = "cleartogo/backup"
FORMATS = (FORMAT, "dispatch-assistant/backup")  # files exported before the rebrand to ClearToGo (2026-12-06) still import
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
DB_NAME = "dispatch.db"
PENDING = "restore-pending"
READY = "READY"
# what a backup may contain (anything else in the file is refused)
FILES = (DB_NAME, "oma_rules.json", "waypoints.json")
FOLDERS = ("oma_library",)
# limits (security test 2026-12-11): a real backup is well under these; a 'zip bomb' is refused before unpacking
MAX_TOTAL_BYTES = 4 * 1024 ** 3
MAX_JSON_BYTES = 50 * 1024 * 1024
_WINDOWS_DEVICES = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)


class BackupError(ValueError):
    """The file is not a usable backup (nothing was changed)."""


@dataclass
class BackupInfo:
    created: str = ""
    app_version: str = ""
    contents: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        return (f"Backup of {self.created[:16].replace('T', ' ')}Z (application {self.app_version or '?'}): "
                + ", ".join(self.contents))


def _sqlite_copy(src: Path, dst: Path) -> None:
    """Consistent copy of a database that may be open (SQLite online backup)."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        d = sqlite3.connect(dst)
        try:
            s.backup(d)
        finally:
            d.close()
    finally:
        s.close()


def export_backup(target: Path, data: Path, db_path: Path, oma_pack: Optional[dict] = None,
                  app_version: str = "") -> BackupInfo:
    """Write the backup .zip. ``oma_pack``: the OM-A rules pack to include when this computer has none installed
    (development computer: the rules are built in)."""
    data, target = Path(data), Path(target)
    contents: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / DB_NAME
        _sqlite_copy(Path(db_path), db_copy)
        part = target.with_name(target.name + ".part")
        with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.write(db_copy, DB_NAME)
            contents.append("database")
            pack = data / "oma_rules.json"
            if pack.is_file():
                z.write(pack, "oma_rules.json")
                contents.append("OM-A rules")
            elif oma_pack:
                z.writestr("oma_rules.json", json.dumps(oma_pack, indent=1, ensure_ascii=False))
                contents.append("OM-A rules")
            if (data / "waypoints.json").is_file():
                z.write(data / "waypoints.json", "waypoints.json")
                contents.append("saved waypoints")
            for folder in FOLDERS:
                files = sorted(p for p in (data / folder).rglob("*") if p.is_file()) if (data / folder).is_dir() else []
                for p in files:
                    z.write(p, f"{folder}/{p.relative_to(data / folder).as_posix()}")
                if files and folder == "oma_library":
                    contents.append(f"OM-A library ({len(files)} file{'s' if len(files) != 1 else ''})")
            info = BackupInfo(datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"),
                              app_version, contents)
            z.writestr(MANIFEST, json.dumps({"format": FORMAT, "format_version": FORMAT_VERSION,
                                             "created": info.created, "app_version": app_version,
                                             "contents": contents,
                                             "notice": "Company-confidential (OM-A, chart minima). Company "
                                                       "computers only."}, indent=1))
        part.replace(target)
    return info


def _allowed(name: str) -> bool:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
        return False
    if any(_WINDOWS_DEVICES.match(part) or part != part.rstrip(". ") for part in p.parts):
        return False  # CON, NUL, 'x.' ... are devices or other files on Windows
    return name in FILES or name == MANIFEST or (len(p.parts) >= 2 and p.parts[0] in FOLDERS)


def _plain(value, limit: int) -> str:
    """Manifest text shown in the confirmation dialog: plain, short (no markup a dialog would render)."""
    return re.sub(r"[^\w .:+()/-]", "", str(value or ""))[:limit]


def read_backup(source: Path) -> BackupInfo:
    try:
        with zipfile.ZipFile(source) as z:
            names = [i.filename for i in z.infolist() if not i.is_dir()]
            bad = [n for n in names if not _allowed(n)]
            if MANIFEST not in names or DB_NAME not in names:
                raise BackupError("This file is not a ClearToGo data backup.")
            if bad:
                raise BackupError(f"The backup contains unexpected files ({', '.join(bad[:3])}) - not restored.")
            sizes = {i.filename: i.file_size for i in z.infolist()}
            if sum(sizes.values()) > MAX_TOTAL_BYTES or any(sizes.get(n, 0) > MAX_JSON_BYTES
                                                            for n in (MANIFEST, "oma_rules.json")):
                raise BackupError("The backup is too large to be a ClearToGo data backup - not restored.")
            m = json.loads(z.read(MANIFEST).decode("utf-8"))
            if not isinstance(m, dict) or m.get("format") not in FORMATS:
                raise BackupError("This file is not a ClearToGo data backup.")
            v = m.get("format_version")  # older formats stay readable; only a newer one is refused
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= FORMAT_VERSION:
                raise BackupError("This backup was made by a newer version of the application - update the "
                                  "application and try again.")
            with z.open(DB_NAME) as db:
                head = db.read(16)
            if not head.startswith(b"SQLite format 3"):
                raise BackupError("The database in the backup is damaged - not restored.")
            if "oma_rules.json" in names:
                from ..rules.oma_pack import PackError, parse_pack
                try:
                    parse_pack(json.loads(z.read("oma_rules.json").decode("utf-8")))
                except (PackError, ValueError, RecursionError) as exc:
                    raise BackupError(f"The OM-A rules in the backup are not usable: {exc}") from None
            contents = m.get("contents") if isinstance(m.get("contents"), list) else []
            return BackupInfo(_plain(m.get("created"), 19), _plain(m.get("app_version"), 20),
                              [_plain(c, 60) for c in contents[:20]])
    except BackupError:
        raise
    except (zipfile.BadZipFile, OSError, ValueError, RecursionError) as exc:
        raise BackupError(f"The backup cannot be read: {exc}") from None


def stage_restore(source: Path, data: Path) -> BackupInfo:
    """Check the backup and unpack it to '<data>/restore-pending'; applied at the next start."""
    info = read_backup(source)
    pending = Path(data) / PENDING
    if pending.exists():
        shutil.rmtree(pending)
    pending.mkdir(parents=True)
    with zipfile.ZipFile(source) as z:
        for i in z.infolist():
            if i.is_dir() or i.filename == MANIFEST:
                continue
            out = pending / PurePosixPath(i.filename)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
    (pending / READY).write_text(info.summary, encoding="utf-8")
    return info


def restore_pending(data: Path) -> bool:
    return (Path(data) / PENDING / READY).is_file()


def apply_pending_restore(data: Path, now: Optional[datetime] = None) -> Optional[str]:
    """At start-up, before the database is opened: replace the data with a staged backup.
    Returns the text of the restored backup, or None when nothing was pending."""
    data = Path(data)
    pending = data / PENDING
    if not (pending / READY).is_file():
        return None
    text = (pending / READY).read_text(encoding="utf-8")
    keep = data / f"before-restore-{(now or datetime.now()).strftime('%Y%m%d-%H%M%S')}"
    keep.mkdir(parents=True, exist_ok=True)
    for name in FILES + FOLDERS:
        if (data / name).exists():
            shutil.move(str(data / name), str(keep / name))
    for name in FILES + FOLDERS:
        if (pending / name).exists():
            shutil.move(str(pending / name), str(data / name))
    shutil.rmtree(pending, ignore_errors=True)
    _relink_oma_library(data)
    return text


def _relink_oma_library(data: Path) -> None:
    """The OM-A library records the full path of each PDF: point them at this computer's library folder."""
    db, lib = data / DB_NAME, data / "oma_library"
    if not db.is_file():
        return
    con = sqlite3.connect(db)
    try:
        if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='oma_documents'").fetchone():
            return
        for row_id, path in con.execute("SELECT id, file_path FROM oma_documents").fetchall():
            name = Path(str(path or "").replace("\\", "/")).name
            if name and (lib / name).is_file():
                con.execute("UPDATE oma_documents SET file_path=? WHERE id=?", (str(lib / name), row_id))
        con.commit()
    finally:
        con.close()
