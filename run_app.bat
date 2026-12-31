@echo off
rem Finds Python 3.10+ and hands over to app\launch.py (setup + start).
rem Keep this file ASCII with CRLF line endings. Korean messages live in app\.
setlocal
title Naver Blog Helper
set "CHECK=import sys; sys.exit(sys.version_info < (3, 10))"

set PY="%~dp0app\.venv\Scripts\python.exe"
call :check
if "%errorlevel%"=="0" goto run
set PY=py -3
call :check
if "%errorlevel%"=="0" goto run
set PY=python
call :check
if "%errorlevel%"=="0" goto run

chcp 65001 >nul
type "%~dp0app\python_guide.txt"
pause
exit /b 1

:run
%PY% "%~dp0app\launch.py"
if "%errorlevel%"=="0" exit /b 0
pause
exit /b 1

:check
rem Start from 1 so that a missing command never looks like success.
cmd /c exit 1
%PY% -c "%CHECK%" >nul 2>&1
exit /b %errorlevel%
