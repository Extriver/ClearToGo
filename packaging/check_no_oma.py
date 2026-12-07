"""Release gate: the public installer must not carry the OM-A (operator 2026-12-04) or the operator's name /
registrations (operator 2026-12-07).

Fails (exit 1) when the built application contains the OM-A rules module or any OM-A rule text (title /
description / notes of the built-in OM-A rules), or a proprietary data file (PDF, database, trip kit, nav data).

    python packaging/check_no_oma.py "build/dist/ClearToGo"                                   (PyInstaller)
    python packaging/check_no_oma.py "build/dist/ClearToGo" "build/nuitka-report.xml"         (Nuitka)
"""

from __future__ import annotations

import marshal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FORBIDDEN_FILES = (".pdf", ".db", ".sqlite", "oma_rules.json", "minima-cache.json", "chart-index.json")


def _texts() -> list[str]:
    from cleartogo.rules.oma_rev41 import oma_rules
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


def operator_words() -> list[str]:
    """Words that identify the operator: never in the installer (operator 2026-12-07)."""
    from cleartogo.rules.oma_rev41 import oma_rules
    regs = [r.parameters.get("registrations") or [] for r in oma_rules() if r.rule_id == "OPR-EDTO180-001"]
    return ["israir"] + [str(x) for x in (regs[0] if regs else [])]


# The operator's OM-A revision or PDF name and its flight numbers (6H / ISR): never in the public installer.
OPERATOR_PATTERNS = rb"OM-A Rev(?:ision)? ?\d|(?i:OMA_REV\d+\.pdf)|(?<![A-Za-z0-9])(?:6H|ISR) ?\d{3,4}(?![0-9])"

MARKER = "cleartogo/oma-rules"  # a string the application always contains (oma_pack.FORMAT): proves the scan sees it


def check_nuitka(folder: str, report: str) -> int:
    """Nuitka build (code protection, 2026-12-06): the Python code is compiled into ClearToGo.exe, so there is no
    archive to open. Checks the compilation report for the OM-A module and scans the compiled program for OM-A text
    (string constants are stored as UTF-8)."""
    import xml.etree.ElementTree as ET
    root = Path(folder)
    problems: list[str] = []
    for p in root.rglob("*"):
        if p.is_file() and (p.suffix.lower() in FORBIDDEN_FILES or p.name.lower() in FORBIDDEN_FILES):
            problems.append(f"proprietary data file in the build: {p.relative_to(root)}")
        if "oma_rev41" in p.name.lower():
            problems.append(f"OM-A rules module in the build: {p.relative_to(root)}")
    modules = [m.get("name", "") for m in ET.parse(report).getroot().iter("module")]
    if any("oma_rev41" in m for m in modules):
        problems.append("OM-A rules module cleartogo.rules.oma_rev41 was compiled into the build")
    if "cleartogo.rules.oma_pack" not in modules:
        problems.append("cleartogo modules not found in the compilation report - check the build")
    binaries = [p for p in root.glob("*.exe")] + [p for p in root.rglob("*") if p.is_file() and "cleartogo" in p.name.lower()]
    blob = b"".join(p.read_bytes() for p in binaries)
    if MARKER.encode() not in blob:
        problems.append("application strings not found in the compiled program - cannot check the build")
    texts = _texts()
    leaks = [t for t in texts if t.encode("utf-8") in blob or t.encode("utf-16-le") in blob]
    problems += [f"OM-A rule text in the build: {t!r}" for t in leaks]
    low = blob.lower()
    for w in operator_words():  # operator name / registrations: the installer is sold to other operators (2026-12-07)
        if w.lower().encode("utf-8") in low or w.lower().encode("utf-16-le") in low:
            problems.append(f"operator information in the build: {w!r}")
    import re
    for m in re.finditer(OPERATOR_PATTERNS, blob):  # 2026-12-07 public release check: OM-A revision / file, flights
        problems.append(f"operator information in the build: {m.group(0).decode('latin-1')!r}")
    print(f"Checked {len([m for m in modules if m.startswith('cleartogo')])} application modules, {len(texts)} OM-A texts "
          f"(Nuitka build).")
    for p in problems:
        print("ERROR:", p)
    if not problems:
        print("OK - no OM-A content in the build.")
    return 1 if problems else 0


def main(folder: str, report: str = "") -> int:
    if report:
        return check_nuitka(folder, report)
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
            if not name.startswith("cleartogo"):
                continue
            modules.append(name)
            code = arc.extract(name)
            if isinstance(code, bytes):
                code = marshal.loads(code)
            if code is not None and hasattr(code, "co_consts"):
                _code_strings(code, strings)
    if any("oma_rev41" in m for m in modules):
        problems.append("OM-A rules module cleartogo.rules.oma_rev41 is in the build")
    if not any(m == "cleartogo.rules.oma_pack" for m in modules):
        problems.append("cleartogo modules not found in the archive - check the build")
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
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "build/dist/ClearToGo", sys.argv[2] if len(sys.argv) > 2 else ""))
