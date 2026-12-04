"""Entry point of the installed application (PyInstaller). The OM-A rules are NOT part of the build."""

from dispatch_assistant.ui.app import run

if __name__ == "__main__":
    raise SystemExit(run())
