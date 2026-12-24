@echo off
REM Rehearse a last-stop call against a simulated race. No game needed.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
if "%~1"=="" (
    start "" %PYWCMD% -m usd --source sim
    exit /b 0
)
%PYCMD% -m usd --source sim %*
if errorlevel 1 pause
endlocal
