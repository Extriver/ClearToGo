"""Entry point of the installed application (compiled with Nuitka). The OM-A rules are NOT part of the build.

    ClearToGo.exe --self-test <result file>   checks that the compiled program has everything it needs (PDF reading,
                                              license check, database, Qt) without opening a window; used by the
                                              release build before anything is published.
"""

import sys

# Nuitka does not set sys.frozen (PyInstaller did). The application uses it to know it is the installed program:
# license required, own data folder, updates, restart. This file is only the installed program's entry point.
sys.frozen = True


def self_test(out: str) -> int:
    lines, ok = [], True

    def step(name, fn):
        nonlocal ok
        try:
            lines.append(f"OK   {name}: {fn()}")
        except Exception as exc:  # noqa: BLE001 - report every failure
            ok = False
            lines.append(f"FAIL {name}: {type(exc).__name__}: {exc}")

    def pdf():
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "XAAA ILS 26 DA 200")
        data = doc.tobytes()
        return f"pymupdf {pymupdf.VersionBind}, text read back: {pymupdf.open(stream=data).load_page(0).get_text().strip()!r}"

    def license_check():
        from cleartogo import licensing
        if not licensing.required():
            raise AssertionError("the installed program does not require a license key")
        return f"license required; {licensing.check('CTG1.a.b').reason} / computer code {licensing.machine_code()}"

    def database():
        import tempfile
        from pathlib import Path
        from cleartogo.data.database import Database
        with tempfile.TemporaryDirectory() as d:
            Database(Path(d) / "t.db").engine.dispose()
        return "SQLAlchemy database created"

    def oma_absent():
        import cleartogo.rules  # noqa: F401 - the package itself must be there
        try:
            import cleartogo.rules.oma_rev41  # noqa: F401
        except ImportError:
            return "OM-A rules module not in the build"
        raise AssertionError("OM-A rules module is in the build")

    def qt():
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from cleartogo.ui.main_window import MainWindow  # noqa: F401 - all pages import
        QApplication.instance() or QApplication([])
        return "Qt and all windows import"

    for name, fn in (("pdf", pdf), ("license", license_check), ("database", database), ("no OM-A", oma_absent),
                     ("qt", qt)):
        step(name, fn)
    lines.append("SELF-TEST OK" if ok else "SELF-TEST FAILED")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--self-test":
        raise SystemExit(self_test(sys.argv[2]))
    from cleartogo.ui.app import run
    raise SystemExit(run())
