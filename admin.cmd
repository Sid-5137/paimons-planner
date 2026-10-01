@echo off
rem Paimon's Planner: open the Admin page of the cloud server (private tunnel; see HOSTING.md).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\server\admin.ps1"
pause
