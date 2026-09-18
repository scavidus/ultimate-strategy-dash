@echo off
REM Show which settings are actually in force, and where they came from.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% -m lmufuel config
echo.
pause
endlocal
