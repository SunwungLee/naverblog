@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%~dp0app\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Python virtual environment was not found.
    echo Run these commands once from the app folder:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

"%PYTHON%" "%~dp0app\main.py"
if errorlevel 1 pause
