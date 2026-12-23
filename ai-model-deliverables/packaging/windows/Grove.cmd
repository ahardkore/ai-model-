@echo off
rem Starts the Grove console on this computer only (127.0.0.1:8080) and opens it in the browser.
setlocal
set "HERE=%~dp0"
cd /d "%HERE%app"
start "" http://127.0.0.1:8080/
"%HERE%python\python.exe" -X utf8 dashboard.py
