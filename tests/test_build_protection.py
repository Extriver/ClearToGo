"""Code protection (operator 2026-12-06, the product is sold): the installed application is compiled with Nuitka.
These checks guard the build script; the compiled program itself is checked by its --self-test during the build."""

from pathlib import Path

BUILD = Path("packaging/build.ps1").read_text(encoding="utf-8")
LAUNCHER = Path("packaging/launcher.py").read_text(encoding="utf-8")


def test_nuitka_build_never_compiles_the_oma():
    assert "'-m', 'nuitka'" in BUILD and "PyInstaller --" not in BUILD
    assert "--nofollow-import-to=cleartogo.rules.oma_rev41" in BUILD
    assert "check_no_oma.py $dist $report" in BUILD  # release gate still runs, on the compiled program
    assert "--self-test" in BUILD and "NOT released" in BUILD


def test_installed_program_counts_as_installed():
    # Nuitka does not set sys.frozen: without this the license would not be required in the installed program
    assert "sys.frozen = True" in LAUNCHER
    assert LAUNCHER.index("sys.frozen = True") < LAUNCHER.index("from cleartogo.ui.app import")


def test_self_test_runs_from_source(tmp_path, monkeypatch):
    import importlib.util
    import sys
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    spec = importlib.util.spec_from_file_location("launcher_under_test", "packaging/launcher.py")
    mod = importlib.util.module_from_spec(spec)
    frozen_before = getattr(sys, "frozen", None)
    try:
        spec.loader.exec_module(mod)
        out = tmp_path / "st.txt"
        assert mod.self_test(str(out)) == 1  # from source the OM-A module IS present -> must fail that step
        text = out.read_text(encoding="utf-8")
        assert "OK   pdf" in text and "OK   license: license required" in text and "OK   database" in text
        assert "FAIL no OM-A" in text and "OK   qt" in text and "OK   setup builder" in text
    finally:
        if frozen_before is None:
            del sys.frozen
        else:
            sys.frozen = frozen_before
