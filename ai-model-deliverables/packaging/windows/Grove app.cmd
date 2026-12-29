@echo off
rem Starts Grove and opens the dashboard in its own app window instead of the
rem default browser: Edge or Chrome --app mode with a clean Grove-only profile
rem (no tabs, address bar, other windows, or extensions). Falls back to the
rem default browser when neither Edge nor Chrome is installed.
setlocal
set "GROVE_APP=1"
call "%~dp0Grove.cmd" %*
