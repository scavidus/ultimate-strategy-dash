@echo off
REM Check that your game can be read. Run this ONCE, with the game sitting
REM in a race session, before you rely on the app in anger.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
echo Looking for Le Mans Ultimate and RaceRoom...
%PYCMD% -m usd discover --dump dump > discover.txt 2>&1
echo.
if exist discover.txt (
    echo   Wrote discover.txt  -  open it, or send it on if something looks wrong.
) else (
    echo   Something went wrong and discover.txt was not written.
)
echo.
pause
endlocal
