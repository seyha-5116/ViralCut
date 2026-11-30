"""FFmpeg helpers: finding the binaries, probing, piping, encoder detection."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading

from .model import VideoInfo

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
IS_MAC = sys.platform == "darwin"


def app_root() -> str:
    """Folder holding assets/ (inside the exe bundle or the source tree)."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def asset(*parts: str) -> str:
    return os.path.join(app_root(), "assets", *parts)


def _search_dirs() -> list[str]:
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(os.path.dirname(sys.executable))
        if hasattr(sys, "_MEIPASS"):
            dirs.append(sys._MEIPASS)
    dirs.append(app_root())
    if IS_MAC and getattr(sys, "frozen", False):
        # ViralCut.app/Contents/MacOS/ViralCut -> also look in Contents/Frameworks and Resources
        contents = os.path.dirname(os.path.dirname(sys.executable))
        dirs += [os.path.join(contents, "Frameworks"), os.path.join(contents, "Resources")]
    return dirs


_TOOLS: dict[str, str] = {}


def tool(name: str) -> str:
    if name in _TOOLS:
        return _TOOLS[name]
    exe = name + (".exe" if os.name == "nt" else "")
    for d in _search_dirs():
        for sub in ("", "ffmpeg", os.path.join("ffmpeg", "bin")):
            p = os.path.join(d, sub, exe)
            if os.path.isfile(p):
                _TOOLS[name] = p
                return p
    p = shutil.which(name)
    if not p and IS_MAC:  # apps opened from Finder don't get the Terminal PATH (Homebrew etc.)
        for d in ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"):
            if os.path.isfile(os.path.join(d, exe)):
                p = os.path.join(d, exe)
                break
    if p:
        _TOOLS[name] = p
        return p
    raise FileNotFoundError(f"{exe} was not found. Put it next to the app or install FFmpeg.")


def popen(args, **kw) -> subprocess.Popen:
    kw.setdefault("creationflags", NO_WINDOW)
    return subprocess.Popen(args, **kw)


def run(args, timeout=None) -> subprocess.CompletedProcess:
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, creationflags=NO_WINDOW)


class FFError(RuntimeError):
    pass


def check(proc: subprocess.CompletedProcess, what: str) -> None:
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-6:]
        raise FFError(f"{what} failed:\n" + "\n".join(err))


def probe(path: str) -> VideoInfo:
    p = run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format",
             "-show_streams", path], timeout=60)
    check(p, "Reading the video")
    data = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    if v is None:
        raise FFError("This file has no video track.")
    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    try:
        rot = int(float(v.get("tags", {}).get("rotate", 0)))
    except (TypeError, ValueError):
        pass
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            try:
                rot = int(float(sd["rotation"]))
            except (TypeError, ValueError):
                pass
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = 30.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        fr = v.get(key) or "0/0"
        try:
            a, b = fr.split("/")
            if float(b) > 0 and float(a) > 0:
                fps = float(a) / float(b)
                break
        except ValueError:
            pass
    dur = 0.0
    for src in (data.get("format", {}), v):
        try:
            dur = float(src.get("duration") or 0)
        except (TypeError, ValueError):
            dur = 0.0
        if dur > 0:
            break
    if dur <= 0:
        raise FFError("Couldn't read the video length.")
    if fps > 240 or fps < 1:
        fps = 30.0
    return VideoInfo(path=path, duration=dur, width=w, height=h, fps=fps, has_audio=has_audio)


def grab_frame(path: str, t: float, width: int | None = None):
    """One BGR frame (numpy) at time t, or None."""
    import numpy as np
    vf = []
    if width:
        vf.append(f"scale={width}:-2")
    args = [tool("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", path,
            "-frames:v", "1"]
    if vf:
        args += ["-vf", ",".join(vf)]
    args += ["-f", "image2pipe", "-c:v", "bmp", "-"]
    p = run(args, timeout=60)
    if p.returncode != 0 or not p.stdout:
        return None
    import cv2
    img = cv2.imdecode(np.frombuffer(p.stdout, np.uint8), cv2.IMREAD_COLOR)
    return img


def read_audio(path: str, start: float | None = None, dur: float | None = None,
               rate: int = 16000, channels: int = 1, fmt: str = "f32le"):
    """Decode audio to a numpy array (float32, shape (n,) or (n, ch))."""
    import numpy as np
    args = [tool("ffmpeg"), "-v", "error"]
    if start is not None:
        args += ["-ss", f"{max(0.0, start):.3f}"]
    if dur is not None:
        args += ["-t", f"{dur:.3f}"]
    args += ["-i", path, "-vn", "-ac", str(channels), "-ar", str(rate), "-f", fmt, "-"]
    p = run(args)
    if p.returncode != 0:
        return np.zeros((0,) if channels == 1 else (0, channels), np.float32)
    a = np.frombuffer(p.stdout, np.float32 if fmt == "f32le" else np.int16)
    if fmt != "f32le":
        a = a.astype(np.float32) / 32768.0
    if channels > 1:
        a = a[: len(a) // channels * channels].reshape(-1, channels)
    return a.copy()


# ------------------------------------------------------------ encoders
_ENC_LOCK = threading.Lock()
_ENC: str | None = None


def encoder_args(name: str, quality: str = "high") -> list[str]:
    hq = quality == "high"
    if name == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20" if hq else "25",
                "-b:v", "0", "-maxrate", "25M", "-bufsize", "50M"]
    if name == "h264_qsv":
        return ["-c:v", "h264_qsv", "-global_quality", "21" if hq else "26", "-look_ahead", "0"]
    if name == "h264_amf":
        q = "20" if hq else "25"
        return ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp",
                "-qp_i", q, "-qp_p", q, "-qp_b", q]
    if name == "h264_videotoolbox":  # Mac (Apple Silicon and Intel)
        return ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-allow_sw", "1",
                "-b:v", "14M" if hq else "8M", "-maxrate", "22M" if hq else "12M", "-bufsize", "40M"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20" if hq else "24"]


def best_encoder() -> str:
    """First hardware H.264 encoder that actually works here, else libx264."""
    global _ENC
    with _ENC_LOCK:
        if _ENC:
            return _ENC
        try:
            listing = run([tool("ffmpeg"), "-hide_banner", "-encoders"], timeout=30)
            names = listing.stdout.decode("utf-8", "replace")
        except Exception:
            names = ""
        order = ("h264_videotoolbox",) if IS_MAC else ("h264_nvenc", "h264_qsv", "h264_amf")
        for enc in order:
            if enc not in names:
                continue
            try:
                p = run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                         "color=c=black:s=1080x1920:r=30:d=0.4", "-pix_fmt", "yuv420p",
                         *encoder_args(enc), "-f", "null", "-"], timeout=40)
                if p.returncode == 0:
                    _ENC = enc
                    return enc
            except Exception:
                pass
        _ENC = "libx264"
        return _ENC
