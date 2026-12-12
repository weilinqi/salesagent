@echo off
setlocal

REM Double-click launcher for SalesAgent. The browser will open after both services are ready.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-SalesAgent.ps1"

if errorlevel 1 (
  echo.
  echo SalesAgent failed to start. Please keep this window open and take a screenshot of the error.
  pause
)

endlocal
