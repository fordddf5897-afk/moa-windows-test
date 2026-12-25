@echo off
rem Runs with a console window so error messages are visible.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run run.bat once first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m bangju
pause
