"""Start menu shortcut of the ClearToGo Setup Builder in the installed program (operator 2026-12-12).

Velopack makes the ClearToGo shortcuts; this one starts the same program with --setup-builder and shows the Setup
Builder icon. It is made when Velopack installs or updates ClearToGo (its hooks run the new version: existing
customers get it with the update) and removed before Velopack uninstalls. Nothing here ever stops the program.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

NAME = "ClearToGo Setup Builder"
ARG = "--setup-builder"


def start_menu() -> Optional[Path]:
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" if appdata else None


def link_path() -> Optional[Path]:
    folder = start_menu()
    return folder / f"{NAME}.lnk" if folder else None


def _target() -> Path:
    """Velopack keeps the program in '<install>\\current' across updates: a stable path for the shortcut."""
    from .config import program_exe
    return program_exe()


def _icon() -> Path:
    from setupbuilder.app import ICON_FILE
    return ICON_FILE


def create(runner=subprocess.run) -> bool:
    """Make (or refresh) the Start menu shortcut. Windows' own shortcut object through PowerShell; the paths are
    passed as environment values, never inside the command text. True when the shortcut exists afterwards."""
    lnk = link_path()
    if sys.platform != "win32" or lnk is None:
        return False
    env = dict(os.environ, CTG_LNK=str(lnk), CTG_TARGET=str(_target()), CTG_ARGS=ARG, CTG_ICON=str(_icon()),
               CTG_DIR=str(_target().parent), CTG_DESC="Set up an airline's OM-A rules for ClearToGo")
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CTG_LNK); "
              "$s.TargetPath = $env:CTG_TARGET; $s.Arguments = $env:CTG_ARGS; $s.IconLocation = $env:CTG_ICON + ',0'; "
              "$s.WorkingDirectory = $env:CTG_DIR; $s.Description = $env:CTG_DESC; $s.Save()")
    try:
        lnk.parent.mkdir(parents=True, exist_ok=True)
        runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
               env=env, timeout=30, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001 - a missing shortcut never stops ClearToGo
        return False
    return lnk.exists()


def remove() -> None:
    lnk = link_path()
    try:
        if lnk is not None and lnk.exists():
            lnk.unlink()
    except OSError:
        pass


def ensure(data: Path, version: str) -> None:
    """Installed program, normal start: make the shortcut if it is missing (e.g. the install hook could not run) -
    once per version, so a shortcut the user deleted is not forced back on every start."""
    lnk = link_path()
    if not getattr(sys, "frozen", False) or lnk is None:
        return
    mark = Path(data) / "setup-builder-shortcut.txt"
    try:
        if mark.read_text(encoding="utf-8").strip() == version:
            return
    except OSError:
        pass
    create()  # new version: (re)make it - also repairs a shortcut of an older version that pointed to a wrong file
    try:
        mark.write_text(version, encoding="utf-8")
    except OSError:
        pass
