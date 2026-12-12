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

    def key_list():
        """The key list protection works in the compiled program (2026-12-07; throwaway signing key, no network)."""
        import json
        import os
        import tempfile
        from datetime import date, datetime, timedelta, timezone
        from pathlib import Path
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cleartogo import licensing
        from cleartogo.online import keylist
        priv = Ed25519PrivateKey.generate()
        pub = licensing._b64e(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
        key = licensing.sign(licensing.License("SELFTEST", "Self test", date(2026, 1, 1), date(2026, 6, 30)), priv)

        def lst(when, *keys):
            data = licensing._b64e(json.dumps({"v": 1, "p": "ClearToGo", "published": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                               "keys": [keylist.fingerprint(k) for k in keys]}).encode())
            return f"CTGL1.{data}.{licensing._b64e(priv.sign(f'CTGL1.{data}'.encode()))}"
        t0 = datetime(2026, 5, 1, tzinfo=timezone.utc)
        saved = keylist.download
        try:
            with tempfile.TemporaryDirectory() as d:
                keylist.download = lambda: (lst(t0, key), t0)
                assert keylist.check(key, Path(d), t0, pub).result == keylist.LISTED
                keylist.download = lambda: (lst(t0, key), datetime(2026, 8, 1, tzinfo=timezone.utc))
                assert keylist.check(key, Path(d), t0, pub).result == keylist.NOT_LISTED  # expired by server time
                keylist.download = lambda: (_ for _ in ()).throw(OSError("offline"))
                assert keylist.check(key, Path(d), t0 - timedelta(days=30), pub).result == keylist.UNAVAILABLE  # clock back
                keylist.download = lambda: (lst(t0 + timedelta(hours=1)), t0)
                assert keylist.check(key, Path(d), t0, pub).result == keylist.NOT_LISTED  # revoked
        finally:
            keylist.download = saved
        return "listed / expired by server time / clock set back / revoked all handled"

    def setup_builder():
        """The ClearToGo Setup Builder (Start menu, 2026-12-12) is in the build with its icon."""
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from setupbuilder import app as sb
        QApplication.instance() or QApplication([])
        if not sb.ICON_FILE.is_file():
            raise AssertionError(f"Setup Builder icon missing: {sb.ICON_FILE}")
        if sb.icon().isNull():
            raise AssertionError("Setup Builder icon does not load")
        import tempfile
        from openpyxl import Workbook, load_workbook
        with tempfile.TemporaryDirectory() as d:
            wb = Workbook()
            wb.active["A1"] = "XAAA"
            wb.save(os.path.join(d, "t.xlsx"))
            if load_workbook(os.path.join(d, "t.xlsx")).active["A1"].value != "XAAA":
                raise AssertionError("Excel sheet not read back")
        return "Setup Builder, its icon and Excel (openpyxl) are in the build"

    for name, fn in (("pdf", pdf), ("license", license_check), ("database", database), ("no OM-A", oma_absent),
                     ("key list", key_list), ("qt", qt), ("setup builder", setup_builder)):
        step(name, fn)
    lines.append("SELF-TEST OK" if ok else "SELF-TEST FAILED")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--self-test":
        raise SystemExit(self_test(sys.argv[2]))
    from cleartogo.setup_steps import main as setup_step
    done = setup_step(sys.argv[1:])  # steps of the setup wizard (ClearToGo-Setup.exe): no window
    if done is not None:
        raise SystemExit(done)
    from cleartogo.ui.app import SETUP_BUILDER_ARG, run, run_setup_builder
    if SETUP_BUILDER_ARG in sys.argv[1:]:  # Start menu 'ClearToGo Setup Builder' (cleartogo/shortcuts.py)
        raise SystemExit(run_setup_builder())
    raise SystemExit(run())
