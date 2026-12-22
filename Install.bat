@echo off
title Orbitary: install
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python isn't installed. Get Python 3.12 or newer from https://www.python.org/downloads/
  echo then run this file again.
  pause
  exit /b 1
)
echo Installing two small Python packages: pywebview and pypdf
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo That didn't work. Check your internet and run this file again.
  pause
  exit /b 1
)
start "" pyw "Orbitary.pyw"
