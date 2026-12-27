@echo off
REM Shared helper: locate a Python interpreter, or explain how to get one.
REM PYCMD prints to this terminal, PYWCMD opens none of its own.
REM Note: `if errorlevel N` is used rather than `if %errorlevel%==N` because
REM inside a parenthesised block the %var% form is expanded before the block
REM runs, and would test a stale value.
set "PYCMD="
set "PYWCMD="
REM Each is run, not only looked up: Windows has a "python" of its own that
REM does nothing but open the Store, and an old Python cannot run the dash.
set "PYTEST=import sys; sys.exit(sys.version_info < (3, 10))"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "%PYTEST%" >nul 2>nul
    if not errorlevel 1 set "PYCMD=py -3"
    if not errorlevel 1 set "PYWCMD=pyw -3"
)
if not defined PYCMD (
    python -c "%PYTEST%" >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
    if not errorlevel 1 set "PYWCMD=pythonw"
)
if not defined PYCMD (
    echo.
    echo   Python 3.10 or newer was not found.
    echo.
    echo   Install it from https://www.python.org/downloads/windows/
    echo   and TICK "Add python.exe to PATH" on the first screen of the installer.
    echo   Then run this again.
    echo.
)
exit /b 0
