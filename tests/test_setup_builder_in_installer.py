"""The ClearToGo Setup Builder ships in the ClearToGo installer (operator 2026-12-12): every customer gets it, it opens
only with a valid ClearToGo license key, and it has its own Start menu shortcut and icon."""

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cleartogo import shortcuts  # noqa: E402
from cleartogo.ui import app as ctg_app  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def test_icon_file_is_in_the_package_and_in_the_build():
    from setupbuilder.app import ICON_FILE
    assert ICON_FILE.is_file() and ICON_FILE.read_bytes()[:4] == b"\x00\x00\x01\x00"  # Windows icon
    build = (ROOT / "packaging" / "build.ps1").read_text(encoding="utf-8")
    assert "--include-package=setupbuilder" in build and "setupbuilder/setup_builder.ico" in build
    assert "setup_builder" in (ROOT / "packaging" / "launcher.py").read_text(encoding="utf-8")  # self-test step


def test_icon_loads_in_qt():
    from PySide6.QtWidgets import QApplication
    from setupbuilder.app import icon
    QApplication.instance() or QApplication([])
    ic = icon()
    assert not ic.isNull() and ic.availableSizes()


def test_start_menu_shortcut_starts_clearToGo_with_the_setup_builder_argument(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    seen = {}

    def runner(cmd, env, **kw):
        seen.update(cmd=cmd, env=env)
        Path(env["CTG_LNK"]).write_bytes(b"lnk")

    assert shortcuts.create(runner) is True
    env = seen["env"]
    assert env["CTG_LNK"].endswith("ClearToGo Setup Builder.lnk")
    assert env["CTG_TARGET"] == sys.executable and env["CTG_ARGS"] == ctg_app.SETUP_BUILDER_ARG
    assert env["CTG_ICON"].endswith("setup_builder.ico")
    assert sys.executable not in " ".join(seen["cmd"])  # paths only as environment values, never in the command
    shortcuts.remove()
    assert not Path(env["CTG_LNK"]).exists()


def test_a_failing_shortcut_never_stops_the_program(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")

    def boom(*a, **k):
        raise OSError("no powershell")

    assert shortcuts.create(boom) is False
    monkeypatch.delenv("APPDATA")
    assert shortcuts.create(boom) is False
    shortcuts.remove()


def test_ensure_runs_once_per_version_and_only_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    calls = []
    monkeypatch.setattr(shortcuts, "create", lambda: calls.append(1))
    shortcuts.ensure(tmp_path, "1.0.1")  # source run: nothing
    assert calls == []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    shortcuts.ensure(tmp_path, "1.0.1")
    shortcuts.ensure(tmp_path, "1.0.1")  # a shortcut the user deleted is not forced back
    assert calls == [1]
    shortcuts.ensure(tmp_path, "1.0.2")  # once more after an update
    assert calls == [1, 1]


def test_taskbar_identity_of_the_setup_builder(monkeypatch):
    from setupbuilder.app import APP_ID
    vals = dict(ctg_app.setup_builder_relaunch())
    assert vals[5] == APP_ID and APP_ID not in (ctg_app.APP_ID, ctg_app.INSTALLED_APP_ID)
    assert 2 not in vals  # source run: no relaunch command
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    vals = dict(ctg_app.setup_builder_relaunch())
    assert vals[2] == f'"{sys.executable}" --setup-builder'


def test_setup_builder_needs_a_license_key(monkeypatch):
    """No valid key and the license window closed: the Setup Builder does not open."""
    opened = []
    monkeypatch.setattr(ctg_app, "license_gate", lambda: None)
    import setupbuilder.app as sb
    monkeypatch.setattr(sb, "MainWindow", lambda *a, **k: opened.append(1))
    assert ctg_app.run_setup_builder([]) == 0
    assert opened == []


@pytest.mark.parametrize("argv, expected", [(["--setup-builder"], "builder"), ([], "clearToGo")])
def test_the_program_routes_the_argument(monkeypatch, argv, expected):
    import runpy
    monkeypatch.setattr(sys, "argv", ["ClearToGo.exe", *argv])
    monkeypatch.setattr(ctg_app, "run", lambda: "clearToGo")
    monkeypatch.setattr(ctg_app, "run_setup_builder", lambda: "builder")
    monkeypatch.setattr(sys, "frozen", False, raising=False)  # the launcher sets it; undone after the test
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(ROOT / "packaging" / "launcher.py"), run_name="__main__")
    assert e.value.code == expected
