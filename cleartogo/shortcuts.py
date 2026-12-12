"""Start menu folder 'ClearToGo' of the installed program (operator 2026-12-12 / 2026-12-13): it holds
'ClearToGo' and 'ClearToGo Setup Builder' (the same program started with --setup-builder, with its own icon).

Made when Velopack installs or updates ClearToGo (its hooks run the new version: existing customers get it with the
update) and, once per version, at a normal start; removed before Velopack uninstalls. Velopack still makes its own
'ClearToGo' shortcut directly in the Start menu: it is removed only once the folder's ClearToGo shortcut exists, so
ClearToGo can always be started. Nothing here ever stops the program.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

FOLDER = "ClearToGo"
NAME = "ClearToGo Setup Builder"
MAIN_NAME = "ClearToGo"
ARG = "--setup-builder"


def start_menu() -> Optional[Path]:
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" if appdata else None


def folder_path() -> Optional[Path]:
    root = start_menu()
    return root / FOLDER if root else None


def link_path() -> Optional[Path]:
    folder = folder_path()
    return folder / f"{NAME}.lnk" if folder else None


def main_link_path() -> Optional[Path]:
    folder = folder_path()
    return folder / f"{MAIN_NAME}.lnk" if folder else None


def loose_links() -> list[Path]:
    """Shortcuts directly in the Start menu: Velopack's 'ClearToGo' and 1.0.72's 'ClearToGo Setup Builder'."""
    root = start_menu()
    return [root / f"{MAIN_NAME}.lnk", root / f"{NAME}.lnk"] if root else []


def _target() -> Path:
    """Velopack keeps the program in '<install>\\current' across updates: a stable path for the shortcut."""
    from .config import program_exe
    return program_exe()


def _main_target() -> Path:
    """ClearToGo itself: Velopack's launcher next to 'current' (as Velopack's own shortcut), else the program."""
    exe = _target()
    stub = exe.parent.parent / exe.name
    return stub if stub.exists() else exe


def _icon() -> Path:
    from setupbuilder.app import ICON_FILE
    return ICON_FILE


_MAKE = ("$w = New-Object -ComObject WScript.Shell; "
         "$s = $w.CreateShortcut($env:CTG_MAIN_LNK); $s.TargetPath = $env:CTG_MAIN_TARGET; "
         "$s.IconLocation = $env:CTG_MAIN_ICON + ',0'; $s.WorkingDirectory = $env:CTG_MAIN_DIR; "
         "$s.Description = 'ClearToGo'; $s.Save(); "
         "$s = $w.CreateShortcut($env:CTG_LNK); $s.TargetPath = $env:CTG_TARGET; $s.Arguments = $env:CTG_ARGS; "
         "$s.IconLocation = $env:CTG_ICON + ',0'; $s.WorkingDirectory = $env:CTG_DIR; "
         "$s.Description = $env:CTG_DESC; $s.Save()")


def create(runner=subprocess.run) -> bool:
    """Make (or refresh) the Start menu folder with both shortcuts. Windows' own shortcut object through PowerShell;
    the paths are passed as environment values, never inside the command text. True when both exist afterwards;
    then the loose shortcuts are removed."""
    lnk, main = link_path(), main_link_path()
    if sys.platform != "win32" or lnk is None or main is None:
        return False
    exe = _target()
    env = dict(os.environ, CTG_LNK=str(lnk), CTG_TARGET=str(exe), CTG_ARGS=ARG, CTG_ICON=str(_icon()),
               CTG_DIR=str(exe.parent), CTG_DESC="Set up an airline's OM-A rules for ClearToGo",
               CTG_MAIN_LNK=str(main), CTG_MAIN_TARGET=str(_main_target()), CTG_MAIN_ICON=str(exe),
               CTG_MAIN_DIR=str(_main_target().parent))
    try:
        lnk.parent.mkdir(parents=True, exist_ok=True)
        runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _MAKE],
               env=env, timeout=30, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001 - a missing shortcut never stops ClearToGo
        return False
    if not (lnk.exists() and main.exists()):
        return False
    for old in loose_links():
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass
    return True


def remove() -> None:
    """Before uninstall: the folder's shortcuts (and the folder when empty) and a loose Setup Builder shortcut."""
    root = start_menu()
    for p in (link_path(), main_link_path(), root / f"{NAME}.lnk" if root else None):
        try:
            if p is not None:
                p.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        folder = folder_path()
        if folder is not None and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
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
