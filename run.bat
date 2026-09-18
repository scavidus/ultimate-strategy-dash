@echo off
REM Start the fuel overlay. Keep this window open while you race.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% -m lmufuel %*
if errorlevel 1 pause
endlocal
