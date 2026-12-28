@echo off
rem Reports why Grove feels slow: CPU, RAM, disk, local state and the settings
rem actually in effect. Reads and measures only; it changes nothing.
setlocal
set "HERE=%~dp0"
cd /d "%HERE%app"
"%HERE%python\python.exe" -X utf8 grove_doctor.py %*
echo.
pause
