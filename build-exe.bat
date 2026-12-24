@echo off
REM Optional: build a standalone UltimateStrategyDash.exe so Python is not needed to run it.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
%PYCMD% -m pip install --upgrade pyinstaller
if errorlevel 1 goto :fail
%PYCMD% -m PyInstaller --noconfirm --onefile --windowed --name UltimateStrategyDash ^
    --icon usd\dash.ico --add-data "usd\dash.ico;usd" ^
    --collect-submodules usd launcher.py
if errorlevel 1 goto :fail
echo.
echo   Built dist\UltimateStrategyDash.exe
pause
exit /b 0
:fail
echo.
echo   Build failed.
pause
exit /b 1
