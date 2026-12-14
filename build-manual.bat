@echo off
REM Rebuild docs\Ultimate-Strategy-Dash-Manual.pdf and docs\Ultimate-Strategy-Dash-Changelog.pdf.
REM Screenshots first - those need a display and only run on Windows - then the PDF, which needs neither.
REM No libraries are involved: see tools\minipdf.py.
setlocal
cd /d "%~dp0"
call "%~dp0_findpython.bat"
if not defined PYCMD (
    pause
    exit /b 1
)
echo == screenshots ==
%PYCMD% tools\shots.py
if errorlevel 1 (
    echo.
    echo   Screenshots failed. Building the manual from the ones already
    echo   in docs\ instead.
)
echo.
echo == manual ==
%PYCMD% tools\manual.py
if errorlevel 1 (
    echo.
    echo   Could not build the manual.
    pause
    exit /b 1
)
echo.
echo == changelog ==
%PYCMD% tools\changelog.py
if errorlevel 1 (
    echo.
    echo   Could not build the changelog.
    pause
    exit /b 1
)
echo.
pause
endlocal
