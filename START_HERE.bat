@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title ViralCut - update
set "HERE=%~dp0"
if "%HERE:~-1%"=="\" set "HERE=%HERE:~0,-1%"

rem ---- find the ViralCut project folder (this folder, or a ViralCut folder inside it) ----
set "TARGET="
if exist "%HERE%\build.bat" set "TARGET=%HERE%"
if not defined TARGET if exist "%HERE%\ViralCut\build.bat" set "TARGET=%HERE%\ViralCut"
if not defined TARGET set "TARGET=%HERE%\ViralCut"

rem ---- find the newest ViralCut_src*.zip next to this file ----
set "ZIP="
for /f "delims=" %%f in ('dir /b /o:d "%HERE%\ViralCut_src*.zip" 2^>nul') do set "ZIP=%HERE%\%%f"
if not defined ZIP if exist "%TARGET%\ViralCut_src.zip" set "ZIP=%TARGET%\ViralCut_src.zip"
if not defined ZIP goto :nozip

rem ---- unpack to a temp folder, then copy over the project (works with any zip layout) ----
set "TMPD=%TEMP%\viralcut_update"
if exist "%TMPD%" rmdir /s /q "%TMPD%"
echo Unpacking %ZIP% ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%ZIP%' -DestinationPath '%TMPD%' -Force -ErrorAction Stop"
set "SRC=%TMPD%"
if exist "%TMPD%\ViralCut\build.bat" set "SRC=%TMPD%\ViralCut"
if not exist "%SRC%\build.bat" goto :badzip
echo Copying the new files into %TARGET% ...
robocopy "%SRC%" "%TARGET%" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :copyfail
rmdir /s /q "%TMPD%" 2>nul
goto :build

:nozip
if not exist "%TARGET%\build.bat" goto :badzip
echo  ! No ViralCut_src.zip found next to START_HERE.bat - building what is already there.

:build
set "VER=?"
for /f "tokens=3" %%v in ('findstr /b "__version__" "%TARGET%\src\core\__init__.py"') do set "VER=%%~v"
title ViralCut %VER% - build
echo.
echo  ===  Building ViralCut %VER%  in  %TARGET%  ===
echo.
cd /d "%TARGET%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "cmd /c build.bat 2>&1 | Tee-Object -FilePath build_log.txt"
exit /b 0

:badzip
echo.
echo  Could not find the ViralCut files.
echo  Put START_HERE.bat and ViralCut_src.zip in the same folder and run it again.
echo.
pause
exit /b 1

:copyfail
echo.
echo  Copying the new files failed. Close ViralCut and any open files from its folder,
echo  then run START_HERE.bat again.
echo.
pause
exit /b 1
