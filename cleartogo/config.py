"""Application paths and configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# installed application: data folder in %LOCALAPPDATA%; the program is installed in %LOCALAPPDATA%\ClearToGo
# (Velopack pack id) - a different folder, which uninstall deletes
DATA_FOLDER = "ClearToGo-data"


def data_dir() -> Path:
    """Directory holding the SQLite database and imported documents.

    Override with the CLEARTOGO_DATA_DIR environment variable.
    Running from source -> <project>/data ; packaged exe -> %LOCALAPPDATA%/ClearToGo-data (the
    application itself is installed in %LOCALAPPDATA%/ClearToGo - kept apart so uninstall / updates never touch the data)
    """
    override = os.environ.get("CLEARTOGO_DATA_DIR")
    if override:
        path = Path(override)
    elif getattr(sys, "frozen", False):
        path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / DATA_FOLDER
    else:
        path = PROJECT_ROOT / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "dispatch.db"


def oma_library_dir() -> Path:
    path = data_dir() / "oma_library"
    path.mkdir(parents=True, exist_ok=True)
    return path


def oma_document_file(stored: str):
    """The stored copy of an OM-A document: the path recorded in the database, or - when that folder moved (project
    folder renamed, backup restored on another computer) - the file of the same name in this computer's OM-A
    library folder. None if neither exists."""
    if not stored:
        return None
    p = Path(stored)
    if p.exists():
        return p
    here = data_dir() / "oma_library" / p.name
    return here if here.exists() else None


def tripkit_dir() -> Path:
    """Jeppesen Trip Kit PDFs (licensed to the operator - local only, never committed or sent anywhere)."""
    path = data_dir() / "tripkit"
    path.mkdir(parents=True, exist_ok=True)
    return path
