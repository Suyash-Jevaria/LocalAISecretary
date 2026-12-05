@echo off
title Local Secretary - stopping
cd /d "%~dp0"
echo Stopping your secretary...
docker compose stop

rem Unload the AI models so both GPUs are free again (Ollama itself stays in the tray, using almost nothing).
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
  pushd "%LOCALAPPDATA%\Programs\Ollama"
  for /f "skip=1 tokens=1" %%m in ('ollama.exe ps 2^>nul') do ollama.exe stop %%m >nul 2>&1
  popd
)

rem Close the Secretary app window if it's open
powershell -NoProfile -Command "Get-Process msedge,chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq 'Secretary' } | ForEach-Object { $_.CloseMainWindow() | Out-Null }"

echo.
echo Local Secretary stopped. Your notes, settings and workflows are kept.
echo The AI models were unloaded from the GPUs.
echo (Docker Desktop is still open; quit it from the system tray to free its memory too.)
timeout /t 5 >nul
