@echo off
rem Builds the wallpaper changer from the source code in the src folder,
rem using the C# compiler that comes with Windows (.NET Framework 4).
rem 1) closes the running copy  2) builds  3) starts the new one
setlocal
cd /d "%~dp0"
rem the output name (WallpaperChanger.exe can stay locked after an antivirus restore, so a new name is used)
set "EXE=WallpaperChanger2.exe"
set "FW=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319"
if not exist "%FW%\csc.exe" set "FW=%WINDIR%\Microsoft.NET\Framework\v4.0.30319"
if not exist "%FW%\csc.exe" (
  echo C# compiler not found. .NET Framework 4 is required.
  pause
  exit /b 1
)
set "RUNNING="
if exist "%EXE%" set "RUNNING=%EXE%"
if not defined RUNNING if exist "WallpaperChanger.exe" set "RUNNING=WallpaperChanger.exe"
if defined RUNNING (
  echo Closing the running copy...
  "%RUNNING%" /exit
  timeout /t 3 /nobreak >nul
)
if exist "%EXE%" (
  attrib -r -s -h "%EXE%" >nul 2>&1
  del /f /q "%EXE%" >nul 2>&1
)
if exist "%EXE%" (
  echo.
  echo The old %EXE% could not be replaced.
  echo It may still be running, or antivirus may be protecting it.
  pause
  exit /b 1
)
echo Building...
"%FW%\csc.exe" /nologo /target:winexe /optimize+ /codepage:65001 /win32icon:"src\app.ico" /win32manifest:"src\app.manifest" /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:"%FW%\WPF\PresentationCore.dll" /r:"%FW%\WPF\PresentationFramework.dll" /r:"%FW%\WPF\WindowsBase.dll" /r:"%FW%\System.Xaml.dll" /out:"%EXE%" "src\Native.cs" "src\Ui.cs" "src\PickRows.cs" "src\MakerForms.cs" "src\OverlayForm.cs" "src\OverlayQuoteTab.cs" "src\OverlayDecoTab.cs" "src\OverlayFontPackTab.cs" "src\OverlayMakers.cs" "src\OverlayLookUi.cs" "src\OverlayPreview.cs" "src\SpecForm.cs" "src\VideoEditorForm.cs" "src\VideoEditorList.cs" "src\VideoBatchForm.cs" "src\TrayApp.cs" "src\QuoteEditorForm.cs" "src\SettingsForm.cs" "src\SettingsPhotoTab.cs" "src\SettingsFxTab.cs" "src\SettingsMotionTab.cs" "src\SettingsDecoTab.cs" "src\SettingsAppTab.cs" "src\SettingsProfileTab.cs" "src\SettingsPreview.cs" "src\Core.cs" "src\AppController.cs" "src\Log.cs" "src\Config.cs" "src\Contracts.cs" "src\Engine.cs" "src\EnginePick.cs" "src\EngineState.cs" "src\Photos.cs" "src\VideoClips.cs" "src\WebSource.cs" "src\Autostart.cs" "src\SafeFile.cs" "src\Transition.cs" "src\Cover.cs" "src\FileFacts.cs" "src\History.cs" "src\ProfileSchedule.cs" "src\ChangeClock.cs" "src\Player.cs" "src\TrayAppPlayer.cs" "src\TrayAppOrders.cs" "src\TrayAppSettings.cs" "src\SettingsJson.cs" "src\SettingsShot.cs" "src\TrayAppDisplay.cs" "src\LayerEffect.cs" "src\Effects.cs" "src\Effects2.cs" "src\AnimFrames.cs" "src\GifPlayer.cs" "src\GifPlayerWindow.cs" "src\GifPlayerSleep.cs" "src\GifPlayerCopy.cs" "src\Animation.cs" "src\Video.cs" "src\GpuVideo.cs" "src\GifGpu.cs" "src\Overlay.cs" "src\OverlaySpec.cs" "src\OverlayFonts.cs" "src\QuoteText.cs" "src\OverlayDrawQuote.cs" "src\OverlayDrawFx.cs" "src\OverlayDrawText.cs" "src\OverlayDrawGlyph.cs" "src\OverlayDrawDeco.cs" "src\Packs.cs" "src\Control.cs" "src\OrderDesk.cs" "src\EmojiData.cs" "src\ColorEmoji.cs" "src\Theme.cs" "src\Gpu.cs" "src\GpuFx.cs" "src\GpuFxView.cs" "src\GpuFxSetup.cs" "src\FxShaders.cs" > "build.log" 2>&1
set "ERR=%errorlevel%"
type "build.log"
if not "%ERR%"=="0" (
  echo.
  echo Build failed. The details are in build.log
  pause
  exit /b 1
)
echo Done: %~dp0%EXE%
start "" "%EXE%" /background
timeout /t 3 >nul
