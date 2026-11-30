"""Compilation videos: the vertical Top 5 countdown and the 16:9 highlight reel."""
from __future__ import annotations

import copy
import math
import os
import shutil
import tempfile

import cv2
import numpy as np

from . import ff, style
from .analyze import Cancelled
from .graphics import Sprite, blend, marked_tokens, render_tokens
from .model import Clip, RenderSettings
from .render import WHITE, YELLOW, ClipRenderer, ease_out_back, safe_name

RANK_COLORS = {1: (255, 200, 30), 2: (215, 225, 235), 3: (230, 140, 70)}
LENGTHS = {"short": 8.0, "medium": 12.0, "long": 18.0}


def trim_around_peak(c: Clip, seg_len: float, duration: float) -> Clip:
    """A shorter copy of the clip focused on its big moment (for compilations)."""
    t = copy.deepcopy(c)
    if c.length <= seg_len + 1.0:
        return t
    a = max(c.start, c.peak - seg_len * 0.6)
    b = min(c.end, a + seg_len)
    a = max(c.start, b - seg_len)
    words = [w for w in c.words if c.start <= w.start < c.end]
    starts = [w.start for i, w in enumerate(words) if a - 1.5 <= w.start <= a + 0.5
              and (i == 0 or w.start - words[i - 1].end > 0.25)]
    if starts:
        a = min(starts, key=lambda s: abs(s - a)) - 0.1
    ends = [w.end for i, w in enumerate(words) if b - 0.5 <= w.end <= b + 1.5
            and (i == len(words) - 1 or words[i + 1].start - w.end > 0.25)]
    if ends:
        b = min(ends, key=lambda e: abs(e - b)) + 0.25
    t.start, t.end = round(max(0.0, a), 2), round(min(duration, b), 2)
    t.hits = [h for h in c.hits if t.start <= h <= t.end]
    if not (t.start <= t.peak <= t.end):
        t.peak = (t.start + t.end) / 2
    return t


def short_title(title: str, n: int = 24) -> str:
    parts = style.split_emojis(title)
    text = "".join(p for p, e in parts if not e).strip()
    emo = next((p for p, e in parts if e), "")
    if len(style.strip_marks(text)) > n:
        words, out = text.split(), []
        for w in words:
            if len(style.strip_marks(" ".join(out + [w]))) > n:
                break
            out.append(w)
        text = " ".join(out) + "…"
    return (text + (" " + emo if emo else "")).strip()


class RankOverlay:
    """Header + 1..N ranking list on the left, filled in as the countdown plays."""

    def __init__(self, header: str, entries: list[tuple[int, str]], current_rank: int,
                 revealed: set[int], W: int, H: int, custom: dict | None = None):
        self.header = header
        self.entries = entries               # [(rank, title)] for ranks 1..N
        self.cur = current_rank
        self.revealed = revealed             # ranks whose title is already shown (incl. current)
        self.W, self.H = W, H
        self.cache: dict = {}
        from .render import title_style
        self.ts = title_style(custom)

    def _spr(self, key, fn):
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]

    def __call__(self, out: np.ndarray, t: float, r: ClipRenderer) -> None:
        W, H = self.W, self.H
        n = len(self.entries)
        top, step = 370, 132
        # readable dark panel on the left
        y1 = min(H, top + n * step + 20)
        panel = out[top - 75:y1, :660]
        grad = np.linspace(0.62, 0.0, panel.shape[1], dtype=np.float32)[None, :, None]
        panel[:] = (panel * (1 - grad)).astype(np.uint8)
        # header
        hdr = self._spr("hdr", lambda: render_tokens(marked_tokens(self.header.upper(), self.ts["color"], self.ts["hi"]),
                                                     self.ts["font"], 82, 860, 12, shadow=True, max_lines=2))
        blend(out, hdr.transformed(1.0, -1.5), W / 2, 215)
        for i, (rank, title) in enumerate(sorted(self.entries)):
            y = top + i * step
            col = RANK_COLORS.get(rank, WHITE)
            num = self._spr(("n", rank), lambda: render_tokens([(f"{rank}.", col, False)], "montserrat-black",
                                                               78, 200, 10, shadow=True, max_lines=1))
            blend(out, num, 30 + num.w / 2, y)
            if rank not in self.revealed:
                continue
            is_cur = rank == self.cur

            def mk(cur=is_cur, title=title):
                toks = marked_tokens(title.upper(), YELLOW if cur else WHITE, YELLOW)
                return render_tokens(toks, "montserrat-black", 52, 500, 8, shadow=True, max_lines=2,
                                     one_line_min=0.82, line_gap=0.0)
            spr = self._spr(("t", rank, is_cur), mk)
            sc = 1.0
            if is_cur and t < 0.45:
                sc = 0.3 + 0.7 * ease_out_back(t / 0.45, 2.2)
            blend(out, spr.transformed(sc, 0.0), 30 + 128 + spr.w / 2 * sc, y)
        # big "#3" in the middle when a new rank starts
        if t < 0.9:
            big = self._spr("big", lambda: render_tokens([(f"#{self.cur}", RANK_COLORS.get(self.cur, YELLOW), False)],
                                                          "montserrat-black", 300, 900, 22, shadow=True, max_lines=1))
            if t < 0.25:
                sc, a = 0.4 + 0.7 * ease_out_back(t / 0.25, 2.0), 1.0
            else:
                sc, a = 1.1, max(0.0, 1 - (t - 0.55) / 0.35) if t > 0.55 else 1.0
            blend(out, big.transformed(sc, -6.0), W / 2, H * 0.47, a)


def _concat(parts: list[str], out_path: str, log=None) -> str:
    tmpdir = tempfile.mkdtemp(prefix="viralcut_cat_")
    lst = os.path.join(tmpdir, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\n")
    tmp_out = out_path + ".part.mp4"
    p = ff.run([ff.tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                "-c", "copy", "-movflags", "+faststart", tmp_out])
    if p.returncode != 0:
        (log or (lambda m: None))("concat copy failed, re-encoding: " + p.stderr.decode("utf-8", "replace")[-300:])
        p = ff.run([ff.tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    *ff.encoder_args("libx264"), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", tmp_out])
        ff.check(p, "Joining the clips")
    if os.path.exists(out_path):
        os.remove(out_path)
    os.replace(tmp_out, out_path)
    shutil.rmtree(tmpdir, ignore_errors=True)
    return out_path


def _render_parts(renderers, out_path, progress, cancel, log):
    tmpdir = tempfile.mkdtemp(prefix="viralcut_parts_")
    parts = []
    total_frames = sum(r.n_frames for r in renderers) or 1
    done = 0
    try:
        for i, r in enumerate(renderers):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            p = os.path.join(tmpdir, f"part{i:02d}.mp4")
            r.render(p, progress=lambda f, d=done, n=r.n_frames: progress((d + f * n) / total_frames),
                     cancel=cancel)
            parts.append(p)
            done += r.n_frames
        _concat(parts, out_path, log)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return out_path


def countdown(an, clips: list[Clip], settings: RenderSettings, out_path: str, header: str = "",
              n: int = 5, seg_length: str = "medium", progress=None, cancel=None, log=None,
              cover_path: str | None = None) -> str:
    """Vertical Top-N video: plays #N ... #1 with the ranking list on the left."""
    progress = progress or (lambda f: None)
    ranked = sorted(clips, key=lambda c: -c.score)[:n]
    if not ranked:
        raise ValueError("No clips to rank.")
    n = len(ranked)
    header = header.strip() or f"TOP {n} CRAZIEST MOMENTS 😱"
    seg_len = LENGTHS.get(seg_length, 12.0)
    entries = [(i + 1, short_title(style.strip_marks(c.title) if c.title else f"Moment {i + 1}"))
               for i, c in enumerate(ranked)]
    order = list(reversed(list(enumerate(ranked, 1))))     # (rank, clip) from #N to #1
    st = copy.deepcopy(settings)
    st.encoder = settings.encoder or ff.best_encoder()
    if st.music == "auto":
        st.music = "phonk"            # one track for the whole countdown
    renderers = []
    for idx, (rank, c) in enumerate(order):
        seg_clip = trim_around_peak(c, seg_len, an.info.duration)
        revealed = {rk for rk, _ in order[: idx + 1]}
        ov = RankOverlay(header, entries, rank, revealed, 1080, 1920, settings.custom)
        sfx_in = [(0.0, "whoosh", 0.5), (0.1, "cling" if rank > 1 else "boom", 0.35 if rank > 1 else 0.6)]
        seg = {"hook": False, "flash_in": True, "sfx_in": sfx_in, "overlay": ov,
               "music_fade": (idx == 0, idx == len(order) - 1), "ending": idx == len(order) - 1,
               "bg": False, "follow": idx == len(order) - 1, "voice": False}
        r = ClipRenderer(an.info, seg_clip, st, an.layout, an.db, log=log, segment=seg)
        r.prepare(cancel=cancel)
        renderers.append(r)
    total = sum(r.duration for r in renderers)
    off = 0.0
    for r in renderers:
        r.seg["bar"] = (off, total)
        r.seg["music_offset"] = off
        off += r.duration
    _render_parts(renderers, out_path, progress, cancel, log)
    if cover_path:
        try:
            r1 = renderers[-1]
            r1.cover(cover_path, title=header)
        except Exception as e:
            (log or (lambda m: None))(f"countdown cover failed: {e!r}")
    return out_path


def highlight_reel(an, clips: list[Clip], settings: RenderSettings, out_path: str,
                   max_each: float = 40.0, progress=None, cancel=None, log=None,
                   cover_path: str | None = None) -> str:
    """16:9 landscape video of the chosen moments in story order, with flash transitions."""
    progress = progress or (lambda f: None)
    chosen = sorted(clips, key=lambda c: c.start)
    if not chosen:
        raise ValueError("No clips for the highlight reel.")
    st = copy.deepcopy(settings)
    st.encoder = settings.encoder or ff.best_encoder()
    st.hook_full = False
    if st.music == "auto":
        st.music = "epic"
    renderers = []
    for idx, c in enumerate(chosen):
        seg_clip = trim_around_peak(c, max_each, an.info.duration)
        seg = {"hook": True, "flash_in": idx > 0, "sfx_in": [(0.0, "whoosh", 0.45)] if idx > 0 else [],
               "music_fade": (idx == 0, idx == len(chosen) - 1), "ending": idx == len(chosen) - 1,
               "follow": idx == len(chosen) - 1, "voice": False}
        r = ClipRenderer(an.info, seg_clip, st, an.layout, an.db, log=log, size=(1920, 1080), segment=seg)
        r.prepare(cancel=cancel)
        renderers.append(r)
    total = sum(r.duration for r in renderers)
    off = 0.0
    for r in renderers:
        r.seg["bar"] = (off, total)
        r.seg["music_offset"] = off
        off += r.duration
    _render_parts(renderers, out_path, progress, cancel, log)
    if cover_path:
        try:
            best = max(range(len(chosen)), key=lambda i: chosen[i].score)
            tmp = cover_path + ".tmp.jpg"
            if renderers[best].cover(tmp):
                img = cv2.imread(tmp)
                cv2.imwrite(cover_path, cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA),
                            [cv2.IMWRITE_JPEG_QUALITY, 92])
                os.remove(tmp)
        except Exception as e:
            (log or (lambda m: None))(f"reel cover failed: {e!r}")
    return out_path
