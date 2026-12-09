"""Steps the setup wizard (packaging/setup.iss, ClearToGo-Setup.exe; operator 2026-12-09) runs through the installed
program, so the license key is entered during installation and checked exactly as the license window checks it:

    ClearToGo.exe --setup-info <out>                 computer code and whether a valid key is already saved
    ClearToGo.exe --setup-activate <key file> <out>  check the key (incl. the key list) and save it when valid
    CLEARTOGO_FROM_SETUP=1                           set by the wizard only while Velopack's installer runs, which
                                                     starts the program after installing: it closes at once (the
                                                     wizard opens it on its Finish page, after the license key step).
                                                     Not an argument: Velopack 1.2.161's Setup.exe crashes when given
                                                     arguments for the program ('-- ...', tested 2026-12-09).

The key is passed in a file, never on the command line (other programs can read command lines). Results are written
to <out> as UTF-8 lines (with BOM): the first line is the answer, the following lines the text to show. No Qt here.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import licensing

SETUP_ENV = "CLEARTOGO_FROM_SETUP"


def info(data: Path) -> str:
    st = licensing.installed_status(data)
    return "\n".join([licensing.machine_code(), "LICENSED" if st.valid else "NONE",
                      st.text if st.valid else ""]) + "\n"


def activate(key_file: Path, data: Path) -> str:
    from .online import keylist
    try:
        text = Path(key_file).read_text(encoding="utf-8-sig")
    except OSError as exc:
        return f"FAIL\nThe license key could not be read: {exc}\n"
    if not text.strip():
        return "FAIL\nPaste the license key you received.\n"
    st, _ = keylist.activate(text, data)
    return ("OK\n" if st.valid else "FAIL\n") + " ".join(st.text.split()) + "\n"


def main(argv: list[str]) -> int | None:
    """Handles the setup arguments; None = not a setup call (start the program normally)."""
    if any(a.startswith("--veloapp") for a in argv):  # Velopack's install / update hooks: the program handles them
        return None
    if os.environ.get(SETUP_ENV) == "1" and (not argv or argv[0] not in ("--setup-info", "--setup-activate")):
        return 0  # started by Velopack's installer inside the wizard
    if not argv or argv[0] not in ("--setup-info", "--setup-activate") or len(argv) < 2:
        return None
    from .config import data_dir
    if getattr(sys, "frozen", False):  # installed: key also kept per computer, as the program does (ui/app.py)
        licensing.BACKUP_DIRS = licensing.default_backup_dirs()
    try:
        if argv[0] == "--setup-info":
            out, text = argv[1], info(data_dir())
        else:
            if len(argv) < 3:
                return None
            out, text = argv[2], activate(Path(argv[1]), data_dir())
    except Exception as exc:  # noqa: BLE001 - the wizard shows the reason
        out, text = argv[-1], f"FAIL\n{type(exc).__name__}: {exc}\n"
    Path(out).write_text(text, encoding="utf-8-sig")  # BOM: the wizard reads it as UTF-8 (names in any script)
    return 0
