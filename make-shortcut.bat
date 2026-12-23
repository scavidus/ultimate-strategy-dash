@echo off
REM Put "Ultimate Strategy Dash" on the desktop and in the Start menu.
REM Run it again after moving this folder or installing a newer Python.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% tools\shortcut.py
pause
endlocal
