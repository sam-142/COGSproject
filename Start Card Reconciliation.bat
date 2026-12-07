@echo off
rem Double-click to start the card reconciliation page (Windows).
rem It starts the web page in app\, which opens in your browser.
rem Everything stays on this computer.
rem To stop: close this window. Uploaded statements and results are deleted
rem when it stops, so save the downloads first.

cd /d "%~dp0"

rem A double-clicked file may not see pixi on its PATH; pixi installs itself here.
set "PATH=%USERPROFILE%\.pixi\bin;%PATH%"

where pixi >nul 2>nul
if errorlevel 1 (
    echo pixi isn't installed on this computer, so the page can't start.
    echo Ask for it to be set up ^(https://pixi.sh^), then double-click this file again.
    echo.
    pause
    exit /b 1
)

rem Use the real context files and the chase log when they're there.
set "CONTEXT="
if exist "private\context\" (
    set "CONTEXT=--context private\context"
) else (
    echo Note: no private\context folder, so there's no vendor list or card list yet.
)

echo Starting the card reconciliation page. It will open in your browser.
echo The first start can take a few minutes while it sets itself up.
echo To stop it: close this window.
echo.

pixi run --manifest-path app\pixi.toml ui %CONTEXT% --log private\chase-log.json

echo.
echo The page has stopped.
pause
