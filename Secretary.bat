@echo off
rem Opens the Secretary chat (live progress, to-dos, memories) in its own app window.
rem The usual way to start everything is the "Secretary" desktop shortcut (tools\secretary_app.pyw).
set URL=http://localhost:8090
for %%B in ("%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe") do (
  if exist %%B (
    start "" %%B --app=%URL% --window-size=1100,800
    exit /b 0
  )
)
start "" %URL%
