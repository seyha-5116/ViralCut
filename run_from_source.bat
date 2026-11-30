@echo off
rem Runs ViralCut without building the exe (run build.bat once first so the packages are installed)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run build.bat first.
  pause
  exit /b 1
)
set "PATH=%~dp0ffmpeg;%PATH%"
".venv\Scripts\python.exe" "src\app.py" %*
