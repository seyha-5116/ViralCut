@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title ViralCut - build
echo.
echo  ===  ViralCut: building ViralCut.exe  ===
echo.

rem ---- find Python (3.12 / 3.11 / 3.13 / 3.10 preferred) ----
set "PY="
for %%V in (3.12 3.11 3.13 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul || goto :nopython
for /f "delims=" %%v in ('%PY% -c "import sys; print(sys.version.split()[0])"') do echo Using Python %%v

rem ---- private environment ----
if exist ".venv\Scripts\python.exe" goto :haveenv
echo Creating a private Python environment...
%PY% -m venv .venv || goto :fail
:haveenv
set "VPY=.venv\Scripts\python.exe"
echo Installing packages - the first time takes a few minutes...
"%VPY%" -m pip install --upgrade pip --quiet
"%VPY%" -m pip install --upgrade -r requirements.txt --quiet || goto :pipfail

rem ---- speech AI (captions). Optional: the app still works without it ----
set "SPEECH_ARGS="
echo Installing the speech AI for captions (about 200 MB)...
"%VPY%" -m pip install -r requirements-speech.txt --quiet
"%VPY%" -c "import faster_whisper" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  ! The speech AI could not be installed. ViralCut will still find moments,
  echo  ! but without word captions. Try Python 3.12 from python.org and build again.
  echo.
) else (
  set "SPEECH_ARGS=--collect-all faster_whisper --collect-all ctranslate2 --collect-binaries onnxruntime --hidden-import av"
)

rem ---- face detector model from OpenCV ----
"%VPY%" -c "import cv2,shutil,os; [shutil.copy(os.path.join(cv2.data.haarcascades,f),'assets') for f in ('haarcascade_frontalface_default.xml','haarcascade_profileface.xml')]" >nul 2>nul

rem ---- FFmpeg ----
if exist "ffmpeg\ffmpeg.exe" if exist "ffmpeg\ffprobe.exe" goto :haveffmpeg
echo Downloading FFmpeg, about 100 MB...
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\get_ffmpeg.ps1" || goto :fail
:haveffmpeg

rem ---- build the app ----
echo.
echo Building the app, this takes 2-5 minutes...
tasklist /fi "imagename eq ViralCut.exe" 2>nul | find /i "ViralCut.exe" >nul && (
  echo.
  echo  ! ViralCut is still open. Close it, then press a key to continue.
  pause >nul
)
if exist "dist\ViralCut" rmdir /s /q "dist\ViralCut"
"%VPY%" -m PyInstaller --noconfirm --clean --windowed --name ViralCut --paths src ^
  --icon "assets\icon.ico" --version-file "tools\version_info.txt" --add-data "assets;assets" ^
  --add-binary "ffmpeg\ffmpeg.exe;." --add-binary "ffmpeg\ffprobe.exe;." ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PyQt6 ^
  --hidden-import yt_dlp --hidden-import PySide6.QtMultimedia --hidden-import PySide6.QtMultimediaWidgets ^
  %SPEECH_ARGS% "src\app.py" || goto :fail

if not exist "dist\ViralCut\ViralCut.exe" goto :fail

rem ---- desktop shortcut ----
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\ViralCut.lnk'); $s.TargetPath='%CD%\dist\ViralCut\ViralCut.exe'; $s.WorkingDirectory='%CD%\dist\ViralCut'; $s.IconLocation='%CD%\dist\ViralCut\ViralCut.exe'; $s.Save()" >nul 2>nul

echo.
echo  ==================================================================
echo   Done!  The app is in:  dist\ViralCut\ViralCut.exe
echo   A "ViralCut" shortcut was added to your Desktop.
echo   Keep the whole dist\ViralCut folder together (the exe needs it).
echo  ==================================================================
echo.
start "" "dist\ViralCut"
pause
exit /b 0

:nopython
echo.
echo  Python 3.9 or newer was not found.
echo  Install Python 3.12 from https://www.python.org/downloads/
echo  and tick "Add python.exe to PATH" during setup. Then run build.bat again.
echo.
pause
exit /b 1

:pipfail
echo.
echo  Installing packages failed. Check your internet connection.
echo  If you have a very new Python, install Python 3.12 from python.org,
echo  delete the .venv folder here, and run build.bat again.
echo.
pause
exit /b 1

:fail
echo.
echo  Build failed - scroll up to see the error, or send me a screenshot.
echo.
pause
exit /b 1
