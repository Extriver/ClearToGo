"""Support diagnostics (operator 2026-12-10): Settings > 'Save diagnostics...' writes a plain text file the customer can
read before emailing it to their supplier. Nothing is sent by the program (no network).

The report holds facts that help support: versions, Windows, license status (license number, customer, expiry,
computer code - never the license key), key list state, counts of rules by verification status and of records, disk
space and the last errors. It never holds OM-A text, flight / weather / NOTAM data, airport or rule contents, the trip
kit link or any key. Folders under the Windows profile are written as %LOCALAPPDATA% / %APPDATA% / %USERPROFILE%.

The error log (``logs/errors.log`` in the data folder, at most LOG_MAX bytes) is written by the error handler.
No Qt here.
"""

from __future__ import annotations

import os
import platform
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ERROR_LOG = Path("logs") / "errors.log"
LOG_MAX = 256 * 1024
TAIL = 12_000  # characters of the error log in the report


def _private_folders() -> list[tuple[str, str]]:
    pairs = []
    for name in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        value = os.environ.get(name)
        if value:
            pairs.append((value, f"%{name}%"))
    home = str(Path.home())
    if not any(v.lower() == home.lower() for v, _ in pairs):
        pairs.append((home, "%USERPROFILE%"))
    return sorted(pairs, key=lambda p: -len(p[0]))  # the longest first (LOCALAPPDATA is inside USERPROFILE)


def scrub(text: str) -> str:
    """Folders under the Windows profile (they carry the user name) as %LOCALAPPDATA% / %APPDATA% / %USERPROFILE%."""
    for value, name in _private_folders():
        for variant in {value, value.replace("\\", "/")}:
            i = text.lower().find(variant.lower())
            while i >= 0:
                text = text[:i] + name + text[i + len(variant):]
                i = text.lower().find(variant.lower(), i + len(name))
    return text


def log_error(text: str, data: Optional[Path] = None) -> None:
    """Append an error to the error log; the oldest half is dropped past LOG_MAX. Never raises."""
    try:
        if data is None:
            from .config import data_dir
            data = data_dir()
        f = Path(data) / ERROR_LOG
        f.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with f.open("a", encoding="utf-8") as out:
            out.write(f"--- {stamp}\n{text.rstrip()}\n")
        if f.stat().st_size > LOG_MAX:
            keep = f.read_bytes()[-LOG_MAX // 2:]
            f.write_bytes(keep[keep.find(b"\n--- ") + 1:] if b"\n--- " in keep else keep)
    except Exception:  # noqa: BLE001 - logging must never stop the program
        pass


def _counts(db: Path) -> list[str]:
    if not db.is_file():
        return ["Database: not found"]
    out = [f"Database: {db.stat().st_size / 1e6:.1f} MB"]
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "rules" in tables:
                by = dict(con.execute("SELECT verification_status, COUNT(*) FROM rules GROUP BY 1").fetchall())
                oma = con.execute("SELECT COUNT(*) FROM rules WHERE rule_id LIKE 'OMA-%'").fetchone()[0]
                out.append("Rules: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())) + f" (OM-A rules: {oma})")
            for table, label in (("airports", "Airports"), ("runways", "Runways"), ("approach_charts", "Approach charts"),
                                 ("aircraft_types", "Aircraft types"), ("flights", "Flights"),
                                 ("flow_flights", "Dispatch flow flights"), ("oma_documents", "OM-A documents")):
                if table in tables:
                    out.append(f"{label}: {con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
        finally:
            con.close()
    except sqlite3.Error as exc:
        out.append(f"Database could not be read: {exc}")
    return out


def _license(data: Path) -> list[str]:
    from . import licensing
    out = [f"Computer code: {licensing.machine_code()}", f"License required: {'yes' if licensing.required() else 'no (source)'}"]
    try:
        st = licensing.installed_status(data)
        if st.valid and st.license:
            lic = st.license
            out.append(f"License: valid - license {lic.license_id}, {lic.customer}, "
                       f"{'valid until ' + lic.expires.isoformat() if lic.expires else 'no expiry'}, "
                       f"{len(lic.machines) or 'any'} computer(s)")
        else:
            out.append(f"License: not valid - {st.reason}")
    except Exception as exc:  # noqa: BLE001
        out.append(f"License: could not be read ({type(exc).__name__})")
    try:
        from .online import keylist
        cached = keylist.parse_list(keylist._read(data / keylist.LIST_FILE))
        state = keylist._read_state(data)
        out.append("Key list: " + (f"list of {cached[0]:%Y-%m-%d %H:%M} UTC kept" if cached else "no list kept")
                   + (f", last downloaded {state[0]:%Y-%m-%d %H:%M} UTC" if state else ", never downloaded"))
    except Exception as exc:  # noqa: BLE001
        out.append(f"Key list: could not be read ({type(exc).__name__})")
    return out


def report(data: Optional[Path] = None, db: Optional[Path] = None, now: Optional[datetime] = None) -> str:
    """The diagnostics text. Never raises."""
    from . import APP_NAME, __version__
    from .config import data_dir, database_path, program_exe
    data = Path(data) if data else data_dir()
    db = Path(db) if db else database_path()
    lines = [f"{APP_NAME} diagnostics - {(now or datetime.now(timezone.utc)):%Y-%m-%d %H:%M} UTC",
             "Contains no license key, OM-A text, flight, weather or NOTAM data. Read it before sending.", "",
             "== Program",
             f"Version: {__version__}",
             f"Installed: {'yes' if getattr(sys, 'frozen', False) else 'no (run from the source)'}",
             f"Program: {program_exe().parent if getattr(sys, 'frozen', False) else Path(__file__).parent}",
             f"Data folder: {data}",
             f"Windows: {platform.platform()} ({platform.machine()})",
             f"Python: {platform.python_version()}"]
    try:
        import PySide6
        lines.append(f"Qt (PySide6): {PySide6.__version__}")
    except ImportError:
        pass
    try:
        free = shutil.disk_usage(data).free / 1e9
        lines.append(f"Free disk space: {free:.1f} GB")
    except OSError:
        pass
    lines += ["", "== License"]
    try:
        lines += _license(data)
    except Exception as exc:  # noqa: BLE001
        lines.append(f"Could not be read ({type(exc).__name__})")
    lines += ["", "== Data"] + _counts(db)
    lines += ["", "== Recent errors"]
    log = data / ERROR_LOG
    try:
        text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    except OSError:
        text = ""
    lines.append(text[-TAIL:].rstrip() if text.strip() else "None recorded.")
    return scrub("\n".join(lines) + "\n")
