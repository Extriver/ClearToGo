@echo off
rem ClearToGo License Manager - the operator's tool for making license keys (not part of the installer).
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" tools\license_manager.py
