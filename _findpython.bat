@echo off
REM Shared helper: locate a Python interpreter, or explain how to get one.
REM PYCMD prints to this terminal, PYWCMD opens none of its own.
REM Note: `if errorlevel N` is used rather than `if %errorlevel%==N` because
REM inside a parenthesised block the %var% form is expanded before the block
REM runs, and would test a stale value.
set "PYCMD="
set "PYWCMD="
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYCMD=py -3"
    if not errorlevel 1 set "PYWCMD=pyw -3"
)
if not defined PYCMD (
    where python >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
    if not errorlevel 1 set "PYWCMD=pythonw"
)
if not defined PYCMD (
    echo.
    echo   Python was not found.
    echo.
    echo   Install it from https://www.python.org/downloads/windows/
    echo   and TICK "Add python.exe to PATH" on the first screen of the installer.
    echo   Then run this again.
    echo.
)
exit /b 0
