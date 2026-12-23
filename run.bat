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
    start "" %PYWCMD% -m lmufuel
    exit /b 0
)
%PYCMD% -m lmufuel %*
if errorlevel 1 pause
endlocal
