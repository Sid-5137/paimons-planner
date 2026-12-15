@echo off
rem Paimon's Planner: first time on a PC. Installs what's missing (uv, Node.js, Git), then the
rem app's own packages. Safe to run again. Afterwards, start the app with start.cmd.
cd /d "%~dp0"

call :need uv astral-sh.uv "uv" || goto :failed
call :need npm OpenJS.NodeJS.LTS "Node.js" || goto :failed
call :need git Git.Git "Git" || goto :failed

echo.
echo Installing the Python packages...
uv sync --directory backend --no-dev || goto :failed

echo.
echo Installing the website's packages...
pushd frontend
call npm ci --no-audit --no-fund || (popd & goto :failed)
popd

echo.
echo All set. Double-click start.cmd to open the planner.
if not "%~1"=="--no-pause" pause
exit /b 0

:failed
echo.
echo Setup didn't finish. The message above says why; fix it and run setup.cmd again.
if not "%~1"=="--no-pause" pause
exit /b 1

:need
where %1 >nul 2>nul && exit /b 0
where winget >nul 2>nul || (echo %~3 isn't installed. See README.md. & exit /b 1)
echo Installing %~3...
winget install --exact --id %2 --source winget
rem Programs installed just now aren't on this window's PATH yet: read it again.
for /f "usebackq delims=" %%p in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%p;%PATH%"
where %1 >nul 2>nul && exit /b 0
echo %~3 still isn't found. Close this window and run setup.cmd again.
exit /b 1
