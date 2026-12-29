@echo off
rem Starts the Grove console on this computer only (127.0.0.1:8080) and opens it in the browser.
rem With GROVE_APP set (the "Grove app" shortcut, or GROVE_APP=1 in
rem grove-local.cmd), the dashboard opens in its own Edge/Chrome app window
rem (--app mode, clean Grove-only profile) instead of the default browser.
setlocal
set "HERE=%~dp0"
set "PLAYWRIGHT_BROWSERS_PATH=%HERE%browsers"
rem Optional per-machine settings without editing this file, e.g.
rem   set GROVE_PROFILE=laptop
rem in "%HERE%grove-local.cmd". Never removed by an upgrade.
if exist "%HERE%grove-local.cmd" call "%HERE%grove-local.cmd"
cd /d "%HERE%app"
if not defined GROVE_APP goto open_default_browser
rem Dedicated app window. Edge ships with Windows 10/11; Chrome is the next
rem choice. A Grove-only --user-data-dir keeps other tabs and extensions out.
set "APP_BROWSER="
set "APP_PROFILE=%LocalAppData%\Grove\edge-app-profile"
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "APP_BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined APP_BROWSER if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "APP_BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not defined APP_BROWSER if exist "%LocalAppData%\Microsoft\Edge\Application\msedge.exe" set "APP_BROWSER=%LocalAppData%\Microsoft\Edge\Application\msedge.exe"
if not defined APP_BROWSER set "APP_PROFILE=%LocalAppData%\Grove\chrome-app-profile"
if not defined APP_BROWSER if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "APP_BROWSER=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined APP_BROWSER if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "APP_BROWSER=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not defined APP_BROWSER if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" set "APP_BROWSER=%LocalAppData%\Google\Chrome\Application\chrome.exe"
if defined APP_BROWSER goto open_app_window
echo Grove app: Edge or Chrome not found; opening the default browser instead.
:open_default_browser
start "" http://127.0.0.1:8080/
goto run_server
:open_app_window
start "" "%APP_BROWSER%" --app=http://127.0.0.1:8080/ --user-data-dir="%APP_PROFILE%" --no-first-run
:run_server
"%HERE%python\python.exe" -X utf8 dashboard.py
