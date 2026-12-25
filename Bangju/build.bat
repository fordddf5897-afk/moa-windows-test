@echo off
rem Builds a folder-type app with Nuitka: build\Bangju\Bangju.exe
rem Needs a C compiler. If Nuitka asks, allow it to download one,
rem or install "Visual Studio Build Tools" (C++ workload).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run run.bat once first.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pip install --upgrade nuitka
if errorlevel 1 goto fail

".venv\Scripts\python.exe" -m nuitka main.py ^
  --standalone ^
  --enable-plugin=pyside6 ^
  --include-package-data=bangju ^
  --windows-console-mode=disable ^
  --output-filename=Bangju.exe ^
  --output-dir=build ^
  --assume-yes-for-downloads
if errorlevel 1 goto fail

if exist "build\Bangju" rmdir /s /q "build\Bangju"
move "build\main.dist" "build\Bangju" >nul
if exist "bin" xcopy /e /i /y "bin" "build\Bangju\bin" >nul

echo.
echo Done: build\Bangju\Bangju.exe
echo Copy the whole build\Bangju folder to C:\Tools\ and add it to Bitdefender exceptions.
pause
exit /b 0

:fail
echo.
echo Build failed. Please send the messages above.
pause
exit /b 1
