@echo off
REM Launch the Flight Dispatch Operations & Compliance Assistant
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv || python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" -m dispatch_assistant
