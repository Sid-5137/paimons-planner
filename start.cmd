@echo off
rem Paimon's Planner: build the website and start it at http://localhost:8000
cd /d "%~dp0"

where uv >nul 2>nul || (echo uv isn't installed. Run setup.cmd first. & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js isn't installed. Run setup.cmd first. & pause & exit /b 1)

pushd frontend
if not exist node_modules call npm ci --no-audit --no-fund
call npm run build || (popd & pause & exit /b 1)
popd

echo.
echo Paimon's Planner is running at http://localhost:8000  (close this window to stop it)
start "" http://localhost:8000
uv run --directory backend --no-dev uvicorn app.main:app --host 127.0.0.1 --port 8000
