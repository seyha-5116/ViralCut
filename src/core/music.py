"""Background music: built-in loops or the user's own file, ducked under speech."""
from __future__ import annotations

import os

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from . import ff

SR = 48000
BUILTIN = {"phonk": "Phonk (aura edits)", "hype": "Hype beat", "funny": "Funny / meme", "epic": "Epic",
           "suspense": "Suspense", "sad": "Sad piano", "chill": "Chill lo-fi"}
# "auto": music that fits the moment
AUTO = {"laugh": "funny", "fail": "sad", "win": "epic", "hype": "phonk", "rage": "phonk",
        "shock": "suspense", "scare": "suspense", "money": "hype"}


def pick(kind_setting: str, clip_kind: str) -> str:
    """Resolve the music setting ('auto' -> a track that fits the moment)."""
    if kind_setting == "auto":
        return AUTO.get(clip_kind, "phonk")
    return kind_setting
_cache: dict = {}


def track_path(kind: str, custom: str | None = None) -> str | None:
    if kind == "custom":
        return custom if custom and os.path.isfile(custom) else None
    p = ff.asset("music", f"{kind}.m4a")
    return p if os.path.isfile(p) else None


def load(path: str) -> np.ndarray:
    if path not in _cache:
        a = ff.read_audio(path, rate=SR, channels=2)
        if len(_cache) > 4:
            _cache.clear()
        _cache[path] = a
    return _cache[path]


def bed(path: str, duration: float, offset: float = 0.0, fade_in: bool = True,
        fade_out: bool = True) -> np.ndarray:
    """Music for `duration` seconds starting `offset` seconds in, looped as needed."""
    src = load(path)
    n = int(round(duration * SR))
    if len(src) < SR // 2 or n <= 0:
        return np.zeros((max(n, 0), 2), np.float32)
    start = int(offset * SR) % len(src)
    reps = (start + n) // len(src) + 1
    out = np.tile(src, (reps, 1))[start:start + n].copy()
    fi, fo = int(0.35 * SR), int(1.2 * SR)
    if fade_in and n > fi:
        out[:fi] *= np.linspace(0, 1, fi)[:, None]
    if fade_out and n > fo:
        out[-fo:] *= np.linspace(1, 0, fo)[:, None]
    return out


def mix(voice: np.ndarray, music: np.ndarray, volume: float = 0.35, duck: bool = True) -> np.ndarray:
    """voice, music: (n, 2) float32 at 48 kHz."""
    n = len(voice)
    if len(music) < n:
        music = np.vstack([music, np.zeros((n - len(music), 2), np.float32)])
    music = music[:n]
    gain = 0.75 * max(0.0, min(1.0, volume)) ** 1.6
    if duck and n > 0:
        win = int(0.05 * SR)
        mono = np.abs(voice).mean(axis=1)
        k = max(1, n // win)
        env = np.sqrt(np.mean(mono[: k * win].reshape(k, win) ** 2, axis=1) + 1e-9)
        db = 20 * np.log10(env + 1e-9)
        ref = np.percentile(db, 90) if len(db) else -20
        amt = np.clip((db - (ref - 18)) / 12, 0, 1)            # 1 = someone is talking/loud
        amt = maximum_filter1d(amt, size=6)                     # fast attack, hold
        amt = uniform_filter1d(amt, size=8)                     # smooth release
        g = gain * (1 - 0.6 * amt)
        g = np.repeat(g, win)
        if len(g) < n:
            g = np.pad(g, (0, n - len(g)), mode="edge")
        music = music * g[:n, None]
    else:
        music = music * gain
    out = voice + music
    peak = float(np.max(np.abs(out))) if n else 0.0
    if peak > 0.99:
        out *= 0.99 / peak
    return out.astype(np.float32)
