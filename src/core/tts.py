"""Offline text-to-speech for the AI voice hook.
Windows: the built-in Windows voices (System.Speech). Mac: `say`. Linux: espeak-ng / espeak."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

from . import ff

SR = 48000
_cache: dict = {}

KIND_LINES = {
    "shock": "Wait for it...", "laugh": "I can't stop laughing at this.", "fail": "This did not go as planned.",
    "win": "Watch this.", "rage": "He completely lost it.", "money": "This is crazy money.",
    "scare": "Don't watch this alone.", "hype": "Wait till the end.",
}

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$g = $args[2]
try {
  if ($g -eq 'female') { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female) }
  else { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Male) }
} catch {}
$s.Rate = 1
$t = [System.IO.File]::ReadAllText($args[0], [System.Text.Encoding]::UTF8)
$s.SetOutputToWaveFile($args[1])
$s.Speak($t)
$s.Dispose()
"""


def available() -> bool:
    if os.name == "nt":
        return True
    if sys.platform == "darwin":
        return shutil.which("say") is not None
    return bool(shutil.which("espeak-ng") or shutil.which("espeak"))


def _decode(path: str) -> np.ndarray | None:
    p = ff.run([ff.tool("ffmpeg"), "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
               timeout=60)
    if p.returncode != 0 or not p.stdout:
        return None
    return np.frombuffer(p.stdout, np.float32).copy()


def _speak_to_file(text: str, gender: str, out_path: str) -> bool:
    tmp = os.path.dirname(out_path)
    if os.name == "nt":
        ps1 = os.path.join(tmp, "speak.ps1")
        txt = os.path.join(tmp, "text.txt")
        with open(ps1, "w", encoding="utf-8") as f:
            f.write(_PS)
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1,
                            txt, out_path, gender], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=60, creationflags=ff.NO_WINDOW)
        return p.returncode == 0 and os.path.isfile(out_path)
    if sys.platform == "darwin":
        voice = []
        if gender == "female":
            voice = ["-v", "Samantha"]
        elif gender == "male":
            voice = ["-v", "Daniel"]
        aiff = out_path[:-4] + ".aiff"
        for v in (voice, []):            # fall back to the default voice if that one isn't installed
            p = subprocess.run(["say", *v, "-o", aiff, text], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=60)
            if p.returncode == 0 and os.path.isfile(aiff):
                os.replace(aiff, out_path)
                return True
        return False
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        return False
    p = subprocess.run([exe, "-v", "en+f3" if gender == "female" else "en", "-s", "165", "-w", out_path, text],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return p.returncode == 0 and os.path.isfile(out_path)


def _polish(a: np.ndarray) -> np.ndarray:
    """Narrator polish: trim silence, gentle high-pass, compression, normalise."""
    from scipy.signal import butter, sosfilt
    if a is None or len(a) < SR // 10:
        return a
    env = np.abs(a)
    thr = max(0.01, float(env.max()) * 0.02)
    idx = np.where(env > thr)[0]
    if len(idx):
        a = a[max(0, idx[0] - 480): idx[-1] + 2400]
    a = sosfilt(butter(2, 90 / (SR / 2), "high", output="sos"), a)
    m = float(np.max(np.abs(a))) or 1.0
    a = np.tanh(1.8 * a / m) / np.tanh(1.8)
    return (a * 0.92).astype(np.float32)


def synth(text: str, gender: str = "male", log=None) -> np.ndarray | None:
    """Speak text -> mono float32 at 48 kHz, or None if no voice is available here."""
    text = (text or "").strip()
    if not text:
        return None
    key = (text, gender)
    if key in _cache:
        return _cache[key]
    log = log or (lambda m: None)
    a = None
    tmp = tempfile.mkdtemp(prefix="viralcut_tts_")
    try:
        out = os.path.join(tmp, "voice.wav")
        if _speak_to_file(text, gender, out):
            a = _polish(_decode(out))
        else:
            log("voice hook: no text-to-speech voice available on this computer")
    except Exception as e:
        log(f"voice hook failed: {e!r}")
        a = None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _cache[key] = a
    return a
