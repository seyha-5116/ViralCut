#!/bin/bash
# Downloads static Mac builds of ffmpeg + ffprobe into ./ffmpeg-mac (used by build_mac.command)
cd "$(dirname "$0")/.." || exit 1
dest="ffmpeg-mac"
mkdir -p "$dest"
case "$(uname -m)" in
  arm64) a=arm64 ;;
  *)     a=amd64 ;;
esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for t in ffmpeg ffprobe; do
  if [ "$t" = ffprobe ]; then ev="https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip"; else ev="https://evermeet.cx/ffmpeg/getrelease/zip"; fi
  got=0
  for u in "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$a/release/$t.zip" "$ev"; do
    echo "Downloading $t from $u"
    rm -rf "$tmp/$t" && mkdir -p "$tmp/$t"
    if curl -fL --retry 3 --connect-timeout 20 -o "$tmp/$t/$t.zip" "$u" && unzip -o -q "$tmp/$t/$t.zip" -d "$tmp/$t"; then
      f=$(find "$tmp/$t" -type f -name "$t" | head -n 1)
      if [ -n "$f" ]; then
        mv -f "$f" "$dest/$t"
        chmod +x "$dest/$t"
        xattr -c "$dest/$t" 2>/dev/null
        if "$dest/$t" -version >/dev/null 2>&1; then got=1; break; fi
        echo "  $t downloaded but does not run on this Mac, trying the next source..."
      fi
    fi
    echo "  failed"
  done
  if [ $got -ne 1 ]; then
    echo "Could not download $t."
    rm -f "$dest/$t"
    exit 1
  fi
done
echo "FFmpeg is ready:"
"$dest/ffmpeg" -version | head -n 1
