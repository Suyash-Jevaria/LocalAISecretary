@echo off
title Local Secretary
cd /d "%~dp0"

rem One-click launcher: starts whatever isn't running yet, then opens the Secretary app.

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env settings file - fill it in using GUIDE.md.
)

rem SearXNG needs its own random secret key (stays only in .env)
findstr /b "SEARXNG_SECRET=" ".env" >nul 2>&1
if errorlevel 1 (
  for /f %%k in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')"') do echo SEARXNG_SECRET=%%k>> ".env"
)

rem --- already running? just open the app ---
curl -s -o nul -m 2 http://127.0.0.1:8090/health
if not errorlevel 1 (
  curl -s -o nul -m 2 http://127.0.0.1:11434/api/version
  if not errorlevel 1 goto openapp
)

echo Starting your secretary... (this window closes by itself)

rem --- Ollama (the AI models) ---
curl -s -o nul -m 2 http://127.0.0.1:11434/api/version
if errorlevel 1 start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"

rem --- Docker Desktop ---
docker info >nul 2>&1
if not errorlevel 1 goto dockerready
echo Starting Docker Desktop... this can take a minute.
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
  start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
) else (
  start "" "%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
)
:waitdocker
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if errorlevel 1 goto waitdocker
:dockerready

docker compose up -d
if errorlevel 1 (
  echo.
  echo Something went wrong starting the apps. See the messages above.
  pause
  exit /b 1
)

rem --- wait until the helper answers (max ~90s) ---
set /a tries=0
:waithelper
curl -s -o nul -m 2 http://127.0.0.1:8090/health
if not errorlevel 1 goto openapp
set /a tries+=1
if %tries% GEQ 45 goto openapp
timeout /t 2 /nobreak >nul
goto waithelper

:openapp
call "%~dp0Secretary.bat"
exit /b 0
