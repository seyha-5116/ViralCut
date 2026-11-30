#!/bin/bash
# ViralCut - builds ViralCut.app and a .dmg for Mac.
# Easiest way to run: open Terminal, type  bash  and a space, drag this file into the window, press Enter.
cd "$(dirname "$0")" || exit 1

pause_exit() {
  if [ -z "$CI" ]; then echo; read -n 1 -s -r -p "Press any key to close..."; echo; fi
  exit "$1"
}
fail() {
  echo
  echo "  Build failed - scroll up to see the error, or send a screenshot."
  pause_exit 1
}

VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/core/__init__.py)
case "$(uname -m)" in
  arm64) ARCH=AppleSilicon ;;
  *)     ARCH=Intel ;;
esac
echo
echo "  ===  ViralCut $VER: building the Mac app ($ARCH)  ==="
echo

# ---- find Python (3.12 / 3.11 / 3.13 / 3.10 preferred) ----
PY="${VIRALCUT_PY:-}"
if [ -z "$PY" ]; then
  for v in 3.12 3.11 3.13 3.10; do
    for c in "/Library/Frameworks/Python.framework/Versions/$v/bin/python$v" \
             "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v" "python$v"; do
      if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1; then
        PY="$c"; break 2
      fi
    done
  done
fi
if [ -z "$PY" ] && command -v python3 >/dev/null 2>&1; then PY=python3; fi
if [ -z "$PY" ] || ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
  echo "  Python 3.9 or newer was not found."
  echo "  Install Python 3.12 from https://www.python.org/downloads/macos/"
  echo "  then run build_mac.command again."
  [ -z "$CI" ] && open "https://www.python.org/downloads/macos/"
  pause_exit 1
fi
echo "Using $("$PY" -c 'import sys; print("Python", sys.version.split()[0])')"

# ---- private environment (separate from the Windows one) ----
if [ ! -x ".venv-mac/bin/python" ]; then
  echo "Creating a private Python environment..."
  "$PY" -m venv .venv-mac || fail
fi
VPY=".venv-mac/bin/python"
echo "Installing packages - the first time takes a few minutes..."
"$VPY" -m pip install --upgrade pip --quiet
"$VPY" -m pip install --upgrade -r requirements.txt --quiet || {
  echo "  Installing packages failed. Check your internet connection."
  echo "  If you have a very new Python, install Python 3.12 from python.org,"
  echo "  delete the .venv-mac folder here, and run build_mac.command again."
  pause_exit 1
}

# ---- speech AI (captions). Optional: the app still works without it ----
SPEECH_ARGS=()
echo "Installing the speech AI for captions (about 200 MB)..."
"$VPY" -m pip install -r requirements-speech.txt --quiet
if "$VPY" -c "import faster_whisper" >/dev/null 2>&1; then
  SPEECH_ARGS=(--collect-all faster_whisper --collect-all ctranslate2 --collect-binaries onnxruntime --hidden-import av)
else
  echo
  echo "  ! The speech AI could not be installed. ViralCut will still find moments,"
  echo "  ! but without word captions. Try Python 3.12 from python.org and build again."
  echo
fi

# ---- face detector model from OpenCV ----
"$VPY" -c "import cv2,shutil,os; [shutil.copy(os.path.join(cv2.data.haarcascades,f),'assets') for f in ('haarcascade_frontalface_default.xml','haarcascade_profileface.xml')]" >/dev/null 2>&1

# ---- FFmpeg ----
FF_ARGS=()
if [ ! -x "ffmpeg-mac/ffmpeg" ] || [ ! -x "ffmpeg-mac/ffprobe" ]; then
  echo "Downloading FFmpeg for Mac, about 100 MB..."
  bash tools/get_ffmpeg_mac.sh
fi
if [ -x "ffmpeg-mac/ffmpeg" ] && [ -x "ffmpeg-mac/ffprobe" ]; then
  FF_ARGS=(--add-binary "ffmpeg-mac/ffmpeg:." --add-binary "ffmpeg-mac/ffprobe:.")
else
  echo
  echo "  ! FFmpeg could not be downloaded, so it won't be inside the app."
  echo "  ! The app will still work on Macs that have FFmpeg installed (brew install ffmpeg)."
  echo
  [ -n "$CI" ] && fail
fi

# ---- build the app ----
echo
echo "Building the app, this takes 3-8 minutes..."
if pgrep -x ViralCut >/dev/null 2>&1 && [ -z "$CI" ]; then
  echo "  ! ViralCut is still open. Quit it, then press a key to continue."
  read -n 1 -s -r
fi
rm -rf dist-mac/ViralCut.app dist-mac/ViralCut dist-mac/*.dmg
"$VPY" -m PyInstaller --noconfirm --clean --windowed --name ViralCut --paths src \
  --distpath dist-mac --workpath build-mac \
  --icon assets/icon.icns --osx-bundle-identifier com.viralcut.app \
  --add-data "assets:assets" "${FF_ARGS[@]}" \
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PyQt6 \
  --hidden-import yt_dlp --hidden-import PySide6.QtMultimedia --hidden-import PySide6.QtMultimediaWidgets \
  "${SPEECH_ARGS[@]}" src/app.py || fail
APP="dist-mac/ViralCut.app"
[ -x "$APP/Contents/MacOS/ViralCut" ] || fail

# ---- version number in Finder's Get Info (keeps the old Info.plist if re-signing fails) ----
PL="$APP/Contents/Info.plist"
cp "$PL" "$PL.bak"
plutil -replace CFBundleShortVersionString -string "$VER" "$PL" 2>/dev/null
plutil -replace CFBundleVersion -string "$VER" "$PL" 2>/dev/null
plutil -replace CFBundleDisplayName -string "ViralCut" "$PL" 2>/dev/null
if codesign --force --deep --sign - "$APP" >/dev/null 2>&1 && codesign --verify --deep "$APP" >/dev/null 2>&1; then
  rm -f "$PL.bak"
else
  mv -f "$PL.bak" "$PL"
  codesign --force --deep --sign - "$APP" >/dev/null 2>&1
fi

# ---- disk image for sharing ----
DMG="dist-mac/ViralCut-$VER-mac-$ARCH.dmg"
STAGE=$(mktemp -d)
ditto "$APP" "$STAGE/ViralCut.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "ViralCut $VER" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null || echo "  ! Could not make the .dmg (the app itself is fine)."
rm -rf "$STAGE"

echo
echo "  =================================================================="
echo "   Done!  The app:      dist-mac/ViralCut.app"
echo "          To share:     $DMG"
echo "   This build runs on $ARCH Macs."
echo "  =================================================================="
echo
[ -z "$CI" ] && open dist-mac
pause_exit 0
