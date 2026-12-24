@echo off
REM Start the dash. This terminal closes again: the dash runs without one.
REM With something after it (--console, config, selftest) it runs in here.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
if "%~1"=="" (
    start "" %PYWCMD% -m usd
    exit /b 0
)
%PYCMD% -m usd %*
if errorlevel 1 pause
endlocal
