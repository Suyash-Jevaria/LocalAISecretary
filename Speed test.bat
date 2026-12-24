@echo off
rem Finds the fastest settings for the Full model on an NVIDIA card under 6 GB. Turn Orbitary off first.
title Orbitary: speed test
cd /d "%~dp0"
set "PY=%~dp0runtime\python\python.exe"
if not exist "%PY%" set "PY=py"
"%PY%" -X utf8 "%~dp0tools\speed_test.py"
echo.
pause
