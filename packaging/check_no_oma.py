"""Release gate: the public installer must not carry the OM-A (operator 2026-12-04).

Fails (exit 1) when the built application contains the OM-A rules module or any OM-A rule text (title /
description / notes of the built-in OM-A rules), or a proprietary data file (PDF, database, trip kit, nav data).

    python packaging/check_no_oma.py "build/dist/Dispatch Assistant"
"""

from __future__ import annotations

import marshal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FORBIDDEN_FILES = (".pdf", ".db", ".sqlite", "oma_rules.json", "minima-cache.json", "chart-index.json")


def _texts() -> list[str]:
    from dispatch_assistant.rules.oma_rev41 import oma_rules
    out = set()
    for r in oma_rules():
        for t in (r.description, r.notes, r.conditions, r.required_information):
            t = (t or "").strip()
            if len(t) >= 40:
                out.add(t[:60])
    return sorted(out)


def _code_strings(code, acc: list[str]) -> None:
    for c in code.co_consts:
        if isinstance(c, str):
            acc.append(c)
        elif hasattr(c, "co_consts"):
            _code_strings(c, acc)


def main(folder: str) -> int:
    from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader

    root = Path(folder)
    problems: list[str] = []
    for p in root.rglob("*"):
        if p.is_file() and (p.suffix.lower() in FORBIDDEN_FILES or p.name.lower() in FORBIDDEN_FILES):
            problems.append(f"proprietary data file in the build: {p.relative_to(root)}")
        if "oma_rev41" in p.name.lower():
            problems.append(f"OM-A rules module in the build: {p.relative_to(root)}")
    pyz = [p for p in root.rglob("*.pyz")]
    exe = next((p for p in root.glob("*.exe")), None)
    strings: list[str] = []
    modules: list[str] = []
    archives = []
    for p in pyz:
        archives.append(ZlibArchiveReader(str(p)))
    if not archives and exe is not None:  # PYZ embedded in the exe
        ca = CArchiveReader(str(exe))
        for name in ca.toc:
            if name.endswith(".pyz") or ca.toc[name][-1] == "z":
                archives.append(ca.open_embedded_archive(name))
    if not archives:
        problems.append("no Python archive found - cannot check the build")
    for arc in archives:
        for name in arc.toc:
            if not name.startswith("dispatch_assistant"):
                continue
            modules.append(name)
            code = arc.extract(name)
            if isinstance(code, bytes):
                code = marshal.loads(code)
            if code is not None and hasattr(code, "co_consts"):
                _code_strings(code, strings)
    if any("oma_rev41" in m for m in modules):
        problems.append("OM-A rules module dispatch_assistant.rules.oma_rev41 is in the build")
    if not any(m == "dispatch_assistant.rules.oma_pack" for m in modules):
        problems.append("dispatch_assistant modules not found in the archive - check the build")
    blob = "\n".join(strings)
    leaks = [t for t in _texts() if t in blob]
    problems += [f"OM-A rule text in the build: {t!r}" for t in leaks]
    print(f"Checked {len(modules)} application modules, {len(_texts())} OM-A texts.")
    for p in problems:
        print("ERROR:", p)
    if not problems:
        print("OK - no OM-A content in the build.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "build/dist/Dispatch Assistant"))
