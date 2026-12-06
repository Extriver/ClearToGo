"""One-time move from 'Dispatch Assistant' to ClearToGo (rebrand, operator 2026-12-06).

The installed application used to keep its data in %LOCALAPPDATA%/DispatchAssistant. ClearToGo keeps it in
%LOCALAPPDATA%/ClearToGo-data. On the first start of ClearToGo, when it has no database yet and the old folder has one,
the old data (database, OM-A library and rules, waypoints, runway list, trip kit) is COPIED over - the old folder is
left untouched, so nothing is lost if anything goes wrong.
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .backup import DB_NAME, _relink_oma_library

OLD_DATA_FOLDER = "DispatchAssistant"
MARKER = "copied-from-dispatch-assistant.txt"


def old_data_dir(local: Optional[Path] = None) -> Path:
    return Path(local or os.environ.get("LOCALAPPDATA", Path.home())) / OLD_DATA_FOLDER


def migrate_old_data(new: Path, local: Optional[Path] = None, now: Optional[datetime] = None) -> str:
    """Copy the old installation's data into ``new`` once. Returns the old folder ('' = nothing copied)."""
    old = old_data_dir(local)
    if (new / DB_NAME).exists() or not (old / DB_NAME).is_file() or old.resolve() == new.resolve():
        return ""
    new.mkdir(parents=True, exist_ok=True)
    shutil.copytree(old, new, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("restore-pending", "before-restore-*", "*.log"))
    _relink_oma_library(new)  # the OM-A library records the full path of each PDF
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    (new / MARKER).write_text(f"Data copied from {old} on {stamp} (rebrand to ClearToGo). The old folder was not "
                              "changed; it can be deleted once ClearToGo works.\n", encoding="utf-8")
    return str(old)
