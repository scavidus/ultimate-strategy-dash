@echo off
REM Rehearse a last-stop call against a simulated race. No game needed.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% -m lmufuel --source sim %*
if errorlevel 1 pause
endlocal
