@echo off
title Local Secretary - deploy changes
cd /d "%~dp0"
rem Rebuilds the workflows from tools\build_workflows.py + .env, loads them into n8n and turns them on,
rem and rebuilds the helper. Run it after changing models or settings in .env, or after pulling new code.
rem It never imports credentials\credentials.json (that happens once, on a fresh install: see GUIDE.md).

docker info >nul 2>&1
if errorlevel 1 (
  echo Docker isn't running. Start the Secretary first, then run this again.
  pause
  exit /b 1
)

echo Building workflows...
py -3 tools\build_workflows.py
if errorlevel 1 (
  echo Building the workflows failed. See the message above.
  pause
  exit /b 1
)

echo Rebuilding the helper...
docker compose up -d --build helper

echo Loading workflows into n8n...
for %%f in (workflows\*.json) do (
  docker compose exec -T n8n n8n import:workflow --input=/import/workflows/%%~nxf
  docker compose exec -T n8n n8n publish:workflow --id=%%~nf
)
docker compose restart n8n

echo.
echo Done. Changes are live.
timeout /t 5 >nul
