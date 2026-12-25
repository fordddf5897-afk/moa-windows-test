@echo off
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python was not found.
  echo Install Python 3.12 from https://www.python.org/downloads/
  echo and check "Add python.exe to PATH" during setup.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [Bangju] Creating virtual environment...
  %PY% -m venv .venv
  if errorlevel 1 goto fail
)

rem Install packages on first run, and again whenever requirements.txt changes.
if not exist ".venv\requirements.installed" goto install
fc /b "requirements.txt" ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 goto install
goto optional

:install
echo [Bangju] Installing packages - this takes a minute...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
copy /y "requirements.txt" ".venv\requirements.installed" >nul

:optional
rem Optional extras (HEIC photos, ffmpeg for video conversion, psutil for the task manager). If they cannot be installed, Bangju still runs without them.
rem To try again later, delete .venv\optional.installed and run this file.
if not exist "requirements-optional.txt" goto run
if not exist ".venv\optional.installed" goto optinstall
fc /b "requirements-optional.txt" ".venv\optional.installed" >nul 2>nul
if errorlevel 1 goto optinstall
goto run

:optinstall
echo [Bangju] Installing optional packages - HEIC photos, video conversion, task manager (about 40 MB)...
rem One package at a time, so one that cannot be installed does not stop the others.
for /f "usebackq eol=# tokens=*" %%L in ("requirements-optional.txt") do (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: "%%L"
  if errorlevel 1 echo [Bangju] Could not install "%%L" - Bangju will run without it.
)
copy /y "requirements-optional.txt" ".venv\optional.installed" >nul

:run
start "" ".venv\Scripts\pythonw.exe" -m bangju
exit /b 0

:fail
echo.
echo Setup failed. Please send the messages above.
pause
exit /b 1
