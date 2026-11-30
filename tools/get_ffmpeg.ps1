# Downloads a Windows build of FFmpeg into .\ffmpeg (ffmpeg.exe + ffprobe.exe)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "ffmpeg"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$tmp = Join-Path $env:TEMP ("viralcut_ffmpeg_" + [guid]::NewGuid().ToString())
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$zip = Join-Path $tmp "ffmpeg.zip"
$urls = @(
  "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
  "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
)
$ok = $false
foreach ($u in $urls) {
  try {
    Write-Host "Downloading $u"
    Invoke-WebRequest -Uri $u -OutFile $zip -UseBasicParsing
    $ok = $true
    break
  } catch {
    Write-Host "  failed: $($_.Exception.Message)"
  }
}
if (-not $ok) { Write-Host "Could not download FFmpeg."; exit 1 }
Expand-Archive -Path $zip -DestinationPath $tmp -Force
foreach ($exe in @("ffmpeg.exe", "ffprobe.exe")) {
  $f = Get-ChildItem -Path $tmp -Recurse -Filter $exe | Select-Object -First 1
  if (-not $f) { Write-Host "$exe not found in the download."; exit 1 }
  Copy-Item $f.FullName (Join-Path $dest $exe) -Force
}
Remove-Item -Recurse -Force $tmp
Write-Host "FFmpeg ready."
exit 0
