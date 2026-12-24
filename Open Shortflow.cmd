@echo off
setlocal
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo Set up the local Python environment in README.md before opening Shortflow.
    pause
    exit /b 1
)
start "" /D "%~dp0." "%~dp0.venv\Scripts\pythonw.exe" -m shorts.dashboard --open
