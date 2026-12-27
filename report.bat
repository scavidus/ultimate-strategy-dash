@echo off
REM How the last race went: stops, fuel left, and whether the dash was right.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% -m usd report
if errorlevel 1 (
    echo.
    pause
)
endlocal
