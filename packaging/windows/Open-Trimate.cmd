@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Windows.ps1" -Web
if errorlevel 1 (
  echo Trimate could not start. Check the message above.
  pause
  exit /b 1
)
