"""Finds the viral / shocking moments in a long video.

Pass 1 (whole video, fast): loudness jumps, screams/laughs (bright loud audio),
sudden sound hits and visual action -> a "hype curve".
Pass 2 (only the best candidates): speech-to-text, then hype words
("no way", "clip that", "let's go", laughs, swearing...) re-rank the moments
and clip edges are snapped to sentence boundaries.
"""
from __future__ import annotations

import math
import os
import re
import threading
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import maximum_filter1d, median_filter, minimum_filter1d, uniform_filter1d
from scipy.signal import find_peaks

from . import chat as chatmod
from . import ff, style
from .model import Clip, LayoutGuess, VideoInfo, Word

HOP = 0.1          # analysis resolution (seconds)
SR = 16000
HOP_N = int(SR * HOP)

LENGTHS = {          # (min, max, target) seconds
    "short": (15.0, 30.0, 22.0),
    "medium": (25.0, 45.0, 34.0),
    "long": (40.0, 62.0, 50.0),
    "xlong": (60.0, 120.0, 85.0),     # 1-2 minutes
}


class Cancelled(Exception):
    pass


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled()


@dataclass
class Analysis:
    info: VideoInfo
    hop: float
    db: np.ndarray            # loudness per hop (dBFS)
    score: np.ndarray         # hype curve per hop, ~0..1
    clips: list = field(default_factory=list)
    layout: LayoutGuess = field(default_factory=LayoutGuess)
    notes: list = field(default_factory=list)
    speech: bool = False
    language: str | None = None
    chat_count: int = 0
    chat_curve: np.ndarray | None = None
    chat_path: str | None = None

    def curve(self, n: int = 1500, which: str = "score") -> np.ndarray:
        """Downsampled hype curve for drawing (max-pooled so peaks survive)."""
        s = self.score if which == "score" else self.chat_curve
        if s is None:
            return None
        if len(s) <= n:
            return s.copy()
        k = int(math.ceil(len(s) / n))
        pad = (-len(s)) % k
        return np.pad(s, (0, pad)).reshape(-1, k).max(1)


# ------------------------------------------------------------------ pass 1: audio
def audio_signals(path: str, duration: float, progress=None, cancel=None):
    """Loudness (dB) and 'brightness' (1-4 kHz share: screams, laughs, shouting) per hop."""
    proc = ff.popen([ff.tool("ffmpeg"), "-v", "error", "-i", path, "-vn", "-ac", "1",
                     "-ar", str(SR), "-f", "s16le", "-"],
                    stdout=ff.subprocess.PIPE, stderr=ff.subprocess.DEVNULL)
    n_fft = 2048
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    band = (freqs >= 1000) & (freqs <= 4000)
    total = (freqs >= 80) & (freqs <= 7500)
    win = np.hanning(HOP_N).astype(np.float32)
    dbs, brights = [], []
    chunk_hops = 600
    chunk_bytes = chunk_hops * HOP_N * 2
    done = 0
    leftover = b""
    try:
        while True:
            _check(cancel)
            buf = proc.stdout.read(chunk_bytes)
            if not buf:
                break
            buf = leftover + buf
            usable = len(buf) // (HOP_N * 2) * (HOP_N * 2)
            leftover = buf[usable:]
            if usable == 0:
                continue
            x = np.frombuffer(buf[:usable], np.int16).astype(np.float32) / 32768.0
            fr = x.reshape(-1, HOP_N)
            rms = np.sqrt(np.mean(fr * fr, axis=1) + 1e-12)
            dbs.append(20 * np.log10(rms + 1e-7))
            spec = np.abs(np.fft.rfft(fr * win, n=n_fft, axis=1)) ** 2
            b = spec[:, band].sum(1)
            t = spec[:, total].sum(1) + 1e-9
            brights.append(b / t)
            done += fr.shape[0]
            if progress and duration > 0:
                progress(min(1.0, done * HOP / duration))
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        if cancel is not None and cancel.is_set():
            proc.kill()
        proc.wait()
    n_expected = max(1, int(duration / HOP))
    if not dbs:
        return np.full(n_expected, -90.0, np.float32), np.zeros(n_expected, np.float32)
    db = np.concatenate(dbs).astype(np.float32)
    br = np.concatenate(brights).astype(np.float32)
    return db, br


# ------------------------------------------------------------------ pass 1: video
def motion_signal(path: str, duration: float, progress=None, cancel=None):
    """(times, change) - how much the picture changes. Keyframes only for long videos."""
    w, h = 64, 36
    fbytes = w * h
    long_video = duration > 1500
    args = [ff.tool("ffmpeg"), "-v", "info" if long_video else "error"]
    if long_video:
        args += ["-skip_frame", "nokey"]
    args += ["-i", path, "-an", "-sn"]
    if long_video:
        args += ["-vf", f"scale={w}:{h},format=gray,showinfo", "-fps_mode", "passthrough"]
    else:
        args += ["-vf", f"fps=2,scale={w}:{h},format=gray"]
    args += ["-f", "rawvideo", "-pix_fmt", "gray", "-"]
    proc = ff.popen(args, stdout=ff.subprocess.PIPE, stderr=ff.subprocess.PIPE)
    times: list[float] = []
    err_lines: list[str] = []

    def _stderr():
        pat = re.compile(r"pts_time:\s*([0-9.]+)")
        for raw in proc.stderr:
            line = raw.decode("utf-8", "replace")
            m = pat.search(line)
            if m:
                times.append(float(m.group(1)))
            elif len(err_lines) < 50:
                err_lines.append(line)

    th = threading.Thread(target=_stderr, daemon=True)
    th.start()
    frames = []
    try:
        while True:
            _check(cancel)
            buf = proc.stdout.read(fbytes * 64)
            if not buf:
                break
            n = len(buf) // fbytes
            if n:
                frames.append(np.frombuffer(buf[: n * fbytes], np.uint8).reshape(n, h, w))
            if progress and duration > 0:
                cnt = sum(len(f) for f in frames)
                est = (times[-1] if (long_video and times) else cnt / 2.0)
                progress(min(1.0, est / duration))
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        if cancel is not None and cancel.is_set():
            proc.kill()
        proc.wait()
        th.join(timeout=5)
    if not frames:
        return np.zeros(0), np.zeros(0)
    f = np.concatenate(frames).astype(np.float32)
    if long_video:
        t = np.array(times[: len(f)], dtype=np.float64)
        f = f[: len(t)]
    else:
        t = np.arange(len(f)) / 2.0
    if len(f) < 3:
        return np.zeros(0), np.zeros(0)
    diff = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    return t[1:], diff


# ------------------------------------------------------------------ scoring
def _robust_z(x: np.ndarray, base_size: int) -> np.ndarray:
    base = median_filter(x, size=max(3, base_size), mode="nearest")
    mad = median_filter(np.abs(x - base), size=max(3, base_size), mode="nearest") * 1.4826
    return (x - base) / np.maximum(mad, 1e-6), base, mad


def hype_curve(db: np.ndarray, bright: np.ndarray, m_t: np.ndarray, m_v: np.ndarray):
    """Combine signals into one 0..~1 'how exciting is this second' curve."""
    n = len(db)
    if n < 10:
        return np.zeros(n, np.float32), np.zeros(n, np.float32)
    k = int(round(1.0 / HOP))
    n1 = max(1, n // k)
    db1 = db[: n1 * k].reshape(n1, k).mean(1) if n >= k else db[:1]
    t1 = (np.arange(len(db1)) + 0.5)
    th = (np.arange(n) + 0.5) * HOP
    _, base1, mad1 = _robust_z(db1, 61)
    base = np.interp(th, t1, base1)
    spread = np.maximum(np.interp(th, t1, mad1), 3.0)

    # 1) louder than the stream's normal level around it (yelling, screaming, hype)
    loud = np.clip((db - base) / spread, 0, 6)
    loud_s = uniform_filter1d(loud, size=int(1.5 / HOP))

    # 2) sudden jumps: quiet -> very loud within a second (jump scares, explosions, "WHAT!")
    w = int(1.2 / HOP)
    prev_min = np.roll(minimum_filter1d(db, size=w, mode="nearest"), w // 2 + 1)
    prev_min[: w] = db[: w].min()
    jump = np.clip((db - prev_min - 10.0) / 10.0, 0, 2.5)
    onset = uniform_filter1d(maximum_filter1d(jump, size=int(0.8 / HOP)), size=int(0.8 / HOP))

    # 3) bright + loud = screaming / laughing / shouting rather than bass or music
    bz, _, _ = _robust_z(bright, int(40 / HOP)) if n > int(40 / HOP) else (np.zeros(n), 0, 0)
    bright_t = uniform_filter1d(np.clip(bz, 0, 4) * (loud > 0.7), size=int(1.5 / HOP))

    # 4) visual action / scene changes
    motion = np.zeros(n, np.float32)
    if len(m_t) > 5:
        mz, _, _ = _robust_z(m_v.astype(np.float64), 31)
        mz = np.clip(mz, 0, 4)
        motion = np.interp(th, m_t, mz, left=0, right=0)
        motion = uniform_filter1d(motion, size=int(2.0 / HOP))

    raw = 0.50 * loud_s + 0.25 * onset + 0.12 * bright_t + 0.13 * motion
    raw[db < -55] *= 0.2          # dead air
    score = uniform_filter1d(raw, size=int(2.0 / HOP))
    top = np.percentile(score, 99.7) if np.any(score > 0) else 1.0
    score = np.clip(score / max(top, 1e-6), 0, 1.25).astype(np.float32)
    return score, jump.astype(np.float32)


def _local_min(db: np.ndarray, t: float, radius: float, lo: float, hi: float) -> float:
    a = max(int((t - radius) / HOP), int(lo / HOP), 0)
    b = min(int((t + radius) / HOP), int(hi / HOP), len(db) - 1)
    if b <= a:
        return float(np.clip(t, lo, hi))
    i = a + int(np.argmin(db[a:b + 1]))
    return float(np.clip(i * HOP, lo, hi))


def find_hits(jump: np.ndarray, db: np.ndarray, start: float, end: float, min_gap: float = 3.0,
              limit: int = 4) -> list[float]:
    """Strong sound hits inside [start, end] (sudden AND louder than the clip's usual
    loud parts) -> zoom punches / effects."""
    a, b = max(0, int(start / HOP)), min(len(jump), len(db), int(end / HOP))
    if b - a < 5:
        return []
    seg = jump[a:b].copy()
    d = db[a:b]
    thr = float(np.percentile(d, 88)) + 2.0
    loud_enough = maximum_filter1d((d > thr).astype(np.float32), size=int(0.6 / HOP)) > 0
    seg[~loud_enough] = 0
    peaks, _ = find_peaks(seg, height=0.5, distance=int(min_gap / HOP))
    order = sorted(peaks, key=lambda i: -seg[i])[:limit]
    return sorted(round(float((a + i) * HOP), 2) for i in order)


# ------------------------------------------------------------------ boundaries
def snap_clip(peak: float, segments, db, duration, lmin, lmax, target):
    """Choose start/end so the clip builds up to the moment and ends after the payoff."""
    lmin = min(lmin, duration)
    lmax = min(lmax, duration)
    target = min(max(target, lmin), lmax)
    want_start = peak - 0.62 * target
    start = None
    if segments:
        starts = [s.start for s in segments if peak - lmax * 0.85 <= s.start <= peak - 2.0]
        if starts:
            start = min(starts, key=lambda s: abs(s - want_start))
    if start is None:
        start = _local_min(db, want_start, 1.5, 0.0, duration)
    start = max(0.0, start - 0.15)
    end = None
    if segments:
        ends = [s.end for s in segments
                if s.end >= peak + 1.5 and lmin <= s.end - start <= lmax]
        if ends:
            end = min(ends, key=lambda e: abs(e - (start + target)))
    if end is None:
        end = _local_min(db, start + target, 1.5, start + lmin, min(duration, start + lmax))
    end = min(duration, end + 0.35)
    if end - start < lmin:  # near the edges of the video
        if start + lmin <= duration:
            end = start + lmin
        else:
            start = max(0.0, duration - lmin)
            end = duration
    return round(start, 2), round(end, 2)


# ------------------------------------------------------------------ layout
_CASCADE = None


def face_detector():
    global _CASCADE
    if _CASCADE is not None:
        return _CASCADE or None
    import cv2
    paths = [ff.asset("haarcascade_frontalface_default.xml")]
    try:
        paths.insert(0, os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    except Exception:
        pass
    for p in paths:
        if os.path.isfile(p):
            c = cv2.CascadeClassifier(p)
            if not c.empty():
                _CASCADE = c
                return c
    _CASCADE = False
    return None


def detect_faces(img) -> list[tuple[float, float, float, float]]:
    """Normalised (x, y, w, h) face boxes."""
    det = face_detector()
    if det is None or img is None:
        return []
    import cv2
    h, w = img.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    faces = det.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6,
                                 minSize=(max(24, w // 40), max(24, w // 40)))
    return [(x / w, y / h, fw / w, fh / h) for (x, y, fw, fh) in faces]


def decide_layout(samples: list[list[tuple]], aspect: float) -> LayoutGuess:
    """samples = faces found in each sampled frame. aspect = width / height."""
    if aspect < 0.85:
        return LayoutGuess("fill", None, "Vertical video: full screen")
    n = max(1, len(samples))
    dets = [f for fr in samples for f in fr]
    if not dets:
        return LayoutGuess("fit", None, "No face cam found: full picture with blurred background")
    # cluster face centres
    clusters: list[list[tuple]] = []
    for f in dets:
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        for c in clusters:
            ccx = np.mean([g[0] + g[2] / 2 for g in c])
            ccy = np.mean([g[1] + g[3] / 2 for g in c])
            if abs(cx - ccx) < 0.07 and abs(cy - ccy) < 0.09:
                c.append(f)
                break
        else:
            clusters.append([f])
    best = max(clusters, key=len)
    frames_hit = len(best)
    fw = float(np.median([g[2] for g in best]))
    if frames_hit >= max(3, 0.3 * n) and fw < 0.16:
        fx = float(np.median([g[0] for g in best]))
        fy = float(np.median([g[1] for g in best]))
        fh = float(np.median([g[3] for g in best]))
        cx, cy = fx + fw / 2, fy + fh / 2
        cam_w = fw * 3.2
        cam_h = cam_w * aspect * 9 / 16 if aspect > 0 else fh * 3
        cam_h = max(cam_h, fh * 2.2)
        x = min(max(0.0, cx - cam_w / 2), 1 - min(cam_w, 1))
        y = min(max(0.0, cy - cam_h * 0.45), 1 - min(cam_h, 1))
        cam = (round(x, 4), round(y, 4), round(min(cam_w, 1), 4), round(min(cam_h, 1), 4))
        return LayoutGuess("split", cam, "Face cam found: face cam on top, gameplay below")
    if frames_hit >= max(3, 0.35 * n) and fw >= 0.16:
        return LayoutGuess("fill", None, "Big face on screen: full screen that follows the face")
    return LayoutGuess("fit", None, "No steady face cam: full picture with blurred background")


def detect_layout(info: VideoInfo, cancel=None, progress=None, samples: int = 16) -> LayoutGuess:
    aspect = info.width / max(1, info.height)
    if aspect < 0.85:
        return decide_layout([], aspect)
    if face_detector() is None:
        return LayoutGuess("fit", None, "Face detector unavailable: full picture with blurred background")
    found = []
    d = info.duration
    for i, t in enumerate(np.linspace(d * 0.05, d * 0.95, samples)):
        _check(cancel)
        img = ff.grab_frame(info.path, float(t), width=960)
        found.append(detect_faces(img))
        if progress:
            progress((i + 1) / samples)
    return decide_layout(found, aspect)


# ------------------------------------------------------------------ main
class Analyzer:
    def __init__(self, path: str, n_clips: int = 5, length: str = "medium",
                 transcriber=None, progress=None, status=None, cancel=None, log=None,
                 detect_facecam: bool = True, chat_path: str | None = None, use_chat: bool = True):
        self.path = path
        self.n = max(1, int(n_clips))
        self.length = length if length in LENGTHS else "medium"
        self.tx = transcriber
        self.progress = progress or (lambda f: None)
        self.status = status or (lambda s: None)
        self.cancel = cancel or threading.Event()
        self.log = log or (lambda s: None)
        self.detect_facecam = detect_facecam
        self.chat_path = chat_path
        self.use_chat = use_chat

    def _stage(self, a: float, b: float):
        return lambda f: self.progress(a + (b - a) * max(0.0, min(1.0, f)))

    def run(self) -> Analysis:
        self.status("Reading video…")
        info = ff.probe(self.path)
        notes: list[str] = []
        if info.has_audio:
            self.status("Listening for reactions, screams and hype…")
            db, bright = audio_signals(self.path, info.duration, self._stage(0.0, 0.40), self.cancel)
        else:
            notes.append("This video has no sound, so moments are found from the picture only.")
            n = max(1, int(info.duration / HOP))
            db, bright = np.full(n, -60.0, np.float32), np.zeros(n, np.float32)
        _check(self.cancel)
        self.status("Watching for action…")
        try:
            m_t, m_v = motion_signal(self.path, info.duration, self._stage(0.40, 0.55), self.cancel)
        except Cancelled:
            raise
        except Exception as e:  # motion is a bonus signal
            self.log(f"motion failed: {e}")
            m_t, m_v = np.zeros(0), np.zeros(0)
        n = max(len(db), int(info.duration / HOP))
        if len(db) < n:
            db = np.pad(db, (0, n - len(db)), constant_values=-90)
            bright = np.pad(bright, (0, n - len(bright)))
        score, jump = hype_curve(db, bright, m_t, m_v)
        if not info.has_audio and len(m_t) > 5:
            score = np.interp((np.arange(n) + 0.5) * HOP, m_t, m_v / (m_v.max() + 1e-6)).astype(np.float32)
        an = Analysis(info=info, hop=HOP, db=db, score=score, notes=notes)

        # ---- live chat replay (Twitch / YouTube): chat explosions = viral moments
        msgs = []
        cpath = self.chat_path or chatmod.sidecar(self.path)
        if self.use_chat and cpath:
            try:
                msgs = chatmod.load(cpath)
            except Exception as e:
                self.log(f"chat load failed: {e!r}")
                notes.append("Couldn't read the chat file.")
        self.msgs = msgs
        if len(msgs) >= 30:
            cc = chatmod.curve(msgs, info.duration, HOP)
            if len(cc) < n:
                cc = np.pad(cc, (0, n - len(cc)))
            cc = cc[:n]
            score = (0.58 * score + 0.42 * cc).astype(np.float32)
            an.score = score
            an.chat_curve = cc
            an.chat_count = len(msgs)
            an.chat_path = cpath
        elif msgs:
            notes.append("The chat file has too few messages to help.")

        layout = LayoutGuess("fit", None, "")
        if self.detect_facecam:
            self.status("Looking for a face cam…")
            try:
                layout = detect_layout(info, self.cancel, self._stage(0.55, 0.60))
            except Cancelled:
                raise
            except Exception as e:
                self.log(f"layout detect failed: {e}")
        an.layout = layout

        lmin, lmax, target = LENGTHS[self.length]
        if info.duration <= lmin + 1:
            c = Clip(0.0, round(info.duration, 2), peak=info.duration / 2, score=90)
            cands = [c]
        else:
            cands = self._candidates(score, db, info.duration, lmin, lmax, target)

        # ---- pass 2: speech
        speech_ok = False
        if self.tx is not None and info.has_audio and cands:
            ok, why = self.tx.available()
            if not ok:
                notes.append(f"Captions are off: {why}")
            else:
                try:
                    self._transcribe(cands, info, lmax)
                    speech_ok = True
                except Cancelled:
                    raise
                except Exception as e:
                    self.log(f"transcribe failed: {e!r}")
                    notes.append(f"Speech recognition failed ({e}); captions are off.")
        an.speech = speech_ok
        an.language = getattr(self.tx, "language", None) if speech_ok else None

        # ---- final ranking
        self.status("Picking the best moments…")
        final = []
        top_audio = max((float(score[min(len(score) - 1, int(c.peak / HOP))]) for c in cands),
                        default=1.0) or 1.0
        for c in cands:
            if speech_ok and info.duration > lmin + 1:
                c.start, c.end = snap_clip(c.peak, c.segments, db, info.duration, lmin, lmax, target)
            inside = [w for w in c.words if c.start <= w.start < c.end]
            a = float(score[min(len(score) - 1, int(c.peak / HOP))]) / top_audio
            if speech_ok:
                kw = min(style.hype_score(inside) / 9.0, 1.0)
                f = 0.62 * a + 0.38 * kw
            else:
                f = a
            jmax = float(jump[int(c.start / HOP):max(int(c.start / HOP) + 1, int(c.end / HOP))].max()) \
                if len(jump) else 0.0
            c.kind = style.classify(inside, jmax)
            if an.chat_curve is not None:
                a0, b0 = int(c.start / HOP), max(int(c.start / HOP) + 1, int(c.end / HOP))
                c.chat = round(float(an.chat_curve[a0:b0].max()), 2)
                kinds = chatmod.window_tokens(self.msgs, c.start, c.end)
                best_k = max(kinds, key=kinds.get)
                if c.chat >= 0.5 and kinds[best_k] >= 6 and (c.kind in ("hype", "shock") or kinds[best_k] >= 15):
                    c.kind = best_k
            c.hits = find_hits(jump, db, c.start, c.end)
            final.append((f, c))
        final.sort(key=lambda x: -x[0])
        chosen: list[Clip] = []
        for f, c in final:
            if any(min(c.end, o.end) - max(c.start, o.start) > 2.0 for o in chosen):
                continue
            chosen.append(c)
            c._f = f
            if len(chosen) >= self.n:
                break
        best = max((c._f for c in chosen), default=1.0) or 1.0
        used: set[str] = set()
        for c in chosen:
            c.score = int(round(45 + 54 * (c._f / best)))
            c.title = style.pick_hook(c.kind, c.start, used)
            used.add(c.title)
            del c._f
        an.clips = chosen
        if not chosen:
            notes.append("No moments found. Try a longer video or a shorter clip length.")
        self.progress(1.0)
        self.status("Done")
        return an

    def _candidates(self, score, db, duration, lmin, lmax, target) -> list[Clip]:
        dist = max(1, int(max(lmin * 0.9, 10.0) / HOP))
        peaks, _ = find_peaks(score, distance=dist)
        if len(peaks) == 0:
            peaks = np.array([int(np.argmax(score))])
        k = min(len(peaks), max(self.n * 2 + 3, self.n + 4))
        order = sorted(peaks, key=lambda i: -score[i])[:k]
        cands = []
        for i in order:
            p = round(float(i) * HOP, 2)
            s, e = snap_clip(p, None, db, duration, lmin, lmax, target)
            cands.append(Clip(start=s, end=e, peak=p))
        return cands

    def _transcribe(self, cands: list[Clip], info: VideoInfo, lmax: float) -> None:
        total = len(cands)
        for i, c in enumerate(cands):
            _check(self.cancel)
            self.status(f"Listening to the words… ({i + 1}/{total})")
            a = max(0.0, c.peak - lmax * 0.88)
            b = min(info.duration, c.peak + lmax * 0.62)
            words, segs = self.tx.transcribe(self.path, a, b, cancel=self.cancel,
                                             progress=self._stage(0.60 + 0.38 * i / total,
                                                                  0.60 + 0.38 * (i + 1) / total))
            c.words, c.segments, c.tx_range = words, segs, (a, b)


def ensure_words(clip: Clip, path: str, transcriber, cancel=None, progress=None) -> None:
    """Transcribe a clip whose edges were moved outside what we already transcribed."""
    if transcriber is None:
        return
    ok, _ = transcriber.available()
    if not ok:
        return
    r = clip.tx_range
    if r and r[0] <= clip.start + 0.05 and r[1] >= clip.end - 0.05:
        return
    a, b = max(0.0, clip.start - 1.0), clip.end + 1.0
    words, segs = transcriber.transcribe(path, a, b, cancel=cancel, progress=progress)
    clip.words, clip.segments, clip.tx_range = words, segs, (a, b)
