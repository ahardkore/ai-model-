@echo off
rem Starts Grove with the low-power profile: one inference thread, the resident
rem model released after five idle minutes, no background autonomy jobs.
rem Use it on a laptop or other modest PC that gets hot or sluggish.
rem Every value can still be overridden by setting it before this launcher runs.
setlocal
set "GROVE_PROFILE=laptop"
call "%~dp0Grove.cmd" %*
