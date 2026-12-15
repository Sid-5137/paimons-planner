@echo off
rem Paimon's Planner: open the Admin page of a cloud server (private tunnel; see HOSTING.md).
rem   admin.cmd 1.2.3.4 C:\path\to\ssh-key.pem      (asks for both if you leave them out)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\server\admin.ps1" %*
pause
