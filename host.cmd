@echo off
rem Paimon's Planner: put the friends' site online from this PC (see HOSTING.md).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0host.ps1"
pause
