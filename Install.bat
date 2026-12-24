@echo off
rem Orbitary: double-click to install. Run it again any time to repair the install or open the app.
rem It gets its own copy of Python (in the "runtime" folder here), so nothing else on this PC changes.
setlocal
title Orbitary: install
cd /d "%~dp0"
set "SYS=%SystemRoot%\System32"
set "HERE=%~dp0."
set "PY=%~dp0runtime\python\python.exe"
set "PYW=%~dp0runtime\python\pythonw.exe"
set "URL=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
set "SHA=2f672c11688b2da2978d8cdad544ae6b8260e015a913f0890b57855da0d7a69d"
set "TGZ=%~dp0runtime\python.tar.gz"

if not exist "Orbitary.pyw" goto unzip
rem Opened from inside the zip, Windows runs it in its temporary folder and deletes everything later.
powershell -NoProfile -NonInteractive -Command "$h = (Get-Item -LiteralPath $env:HERE).FullName; $t = (Get-Item -LiteralPath $env:TEMP).FullName.TrimEnd('\') + '\'; if ($h.StartsWith($t, 'OrdinalIgnoreCase')) { exit 7 }"
if %errorlevel%==7 goto unzip
if not exist "app\setup.py" goto unzip
if exist "%PY%" goto packages

echo.
echo  [1/3] Getting Python (24 MB)...
if exist "runtime\new" rmdir /s /q "runtime\new"
mkdir "runtime\new" 2>nul
if not exist "runtime\new" goto readonly
"%SYS%\curl.exe" -L --fail --retry 3 --progress-bar -o "%TGZ%" "%URL%"
if errorlevel 1 goto ownpython
set "GOT="
for /f "skip=1 delims=" %%h in ('%SYS%\certutil.exe -hashfile "%TGZ%" SHA256') do if not defined GOT set "GOT=%%h"
if defined GOT set "GOT=%GOT: =%"
if /i not "%GOT%"=="%SHA%" goto ownpython
"%SYS%\tar.exe" -xf "%TGZ%" -C "runtime\new"
if errorlevel 1 goto ownpython
move "runtime\new\python" "runtime\python" >nul
if errorlevel 1 goto ownpython
del "%TGZ%" 2>nul
rmdir "runtime\new" 2>nul
goto packages

:ownpython
rem The download didn't work. Use the Python that's already on this PC, if it's new enough.
del "%TGZ%" 2>nul
if exist "runtime\new" rmdir /s /q "runtime\new"
set "PY="
for /f "delims=" %%p in ('py -3 -c "import sys; print(sys.executable if sys.version_info[1] > 11 else '')" 2^>nul') do set "PY=%%p"
if not defined PY goto nopython
for %%q in ("%PY%") do set "PYW=%%~dpqpythonw.exe"

:packages
echo.
echo  [2/3] Adding the small parts Orbitary needs...
"%PY%" -m pip install --disable-pip-version-check --no-warn-script-location -q -r requirements.txt
if errorlevel 1 goto nopackages

echo.
echo  [3/3] Making a desktop shortcut and opening Orbitary...
set "ORB_EXE=%PYW%"
set "ORB_DIR=%~dp0."
"%SYS%\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; $d = (Get-Item -LiteralPath $env:ORB_DIR).FullName.TrimEnd('\'); $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Orbitary.lnk')); $s.TargetPath = $env:ORB_EXE; $s.Arguments = [char]34 + $d + '\Orbitary.pyw' + [char]34; $s.WorkingDirectory = $d; $s.IconLocation = $d + '\orbitary.ico'; $s.Save()"
if errorlevel 1 echo  The shortcut didn't work. Run this file again to open Orbitary.
start "" "%PYW%" "%~dp0Orbitary.pyw" %*
exit /b 0

:unzip
echo.
echo  Please unzip the whole folder first: right-click the zip, choose "Extract All" and pick your Documents folder.
echo  Then run Install.bat in the new folder. Easier: use Orbitary-Setup.exe from the same page, it does all of this.
goto end
:readonly
echo.
echo  Orbitary can't write to this folder. Move it to your Documents folder and run this file again.
goto end
:nopython
echo.
echo  Python couldn't be downloaded. Check your internet and run this file again.
echo  If it keeps failing, install Python 3.12 or newer from https://www.python.org/downloads/ and run this file again.
goto end
:nopackages
echo.
echo  That didn't work. Check your internet and run this file again.
:end
echo.
pause
exit /b 1
