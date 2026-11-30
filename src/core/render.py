"""Turns one Clip into a finished MrBeast-style video (1080x1920 short or 1920x1080 reel part).

Video frames are decoded by FFmpeg, composed in Python/OpenCV (layout, zoom
punches, shake, flash, captions, emojis, hook title, logo, progress bar) and piped
straight back into FFmpeg for encoding, with music + sound effects mixed in.
"""
from __future__ import annotations

import math
import os
import queue
import tempfile
import threading

import cv2
import numpy as np
from PIL import Image

from . import extras, ff, music, sfx, style, tts
from .analyze import Cancelled, HOP, detect_faces, face_detector
from .graphics import Sprite, blend, emoji_image, font, marked_tokens, render_tokens
from .model import Clip, LayoutGuess, RenderSettings, VideoInfo, Word

OUT_W, OUT_H = 1080, 1920
SPLIT_TOP = 760
STACK_TOP = 960          # clip on top, satisfying video below

YELLOW = (255, 230, 0)
GREEN = (60, 255, 90)
WHITE = (255, 255, 255)

# "Auto" big-moment sound: matches the kind of moment
AUTO_BIG_SFX = {"laugh": "vineboom", "fail": "bruh", "win": "rizz", "hype": "boom", "rage": "core",
                "shock": "shock", "scare": "shock", "money": "cash", "wtf": "huh", "confused": "huh"}
MONEY_EMOJI = {"💰", "🤑", "💵", "💸", "💲", "🏦", "💎"}

CAPTION_STYLES = {
    "beast": dict(font="montserrat-black", size=114, stroke=12, color=WHITE, active=YELLOW, box=None,
                  max_words=3, max_chars=14, upper=True, pop=1.0, active_scale=1.08),
    "hype": dict(font="anton", size=128, stroke=10, color=WHITE, active=GREEN, box=None,
                 max_words=2, max_chars=14, upper=True, pop=1.0, active_scale=1.1),
    "boxed": dict(font="montserrat-xb", size=86, stroke=7, color=WHITE, active=WHITE, box=(230, 30, 60),
                  max_words=3, max_chars=20, upper=True, pop=0.6, active_scale=1.0),
    "clean": dict(font="montserrat-bold", size=72, stroke=7, color=WHITE, active=WHITE, box=None,
                  max_words=5, max_chars=30, upper=False, pop=0.0, active_scale=1.0),
}
CAPTION_STYLES["glow"] = dict(font="montserrat-xb", size=84, stroke=4, color=WHITE, active=WHITE, box=None,
                              max_words=4, max_chars=22, upper=True, pop=0.5, active_scale=1.0,
                              reveal=True, glow=1.0, emph=True)
STYLE_NAMES = {"beast": "Beast (yellow word)", "glow": "Neon glow (Speed edit)", "hype": "Hype (big green)",
               "boxed": "Boxed (red box)", "clean": "Clean (simple)"}
FLASH_COLORS = [(40, 40, 255), (60, 230, 40), (0, 140, 255), (0, 220, 255), (200, 60, 255)]   # BGR
FX_CYCLE = ["glitch", "streak", "leak", "zoomblur"]


def glow_title_tokens(title: str):
    """'*SPEED* LEARNING HOW TO *BACKFLIP*' -> white words, *marked* words in neon colours, wrapped in *...*."""
    toks = []
    k = 0
    for piece, is_emo in style.split_emojis(title.upper()):
        if is_emo:
            toks.append((piece, None, True))
            continue
        for w in piece.split():
            if "*" in w:
                w = w.replace("*", "")
                col = style.NEON[style.NEON_CYCLE[k % len(style.NEON_CYCLE)]]
                k += 1
            else:
                col = WHITE
            if w:
                toks.append((w, col, False))
    words = [i for i, t in enumerate(toks) if not t[2]]
    if words:
        i0, i1 = words[0], words[-1]
        toks[i0] = ("*" + toks[i0][0], toks[i0][1], False)
        toks[i1] = (toks[i1][0] + "*", toks[i1][1], False)
    return toks
FONT_CHOICES = {"montserrat-black": "Montserrat Black", "anton": "Anton",
                "archivo": "Archivo Black", "montserrat-xb": "Montserrat ExtraBold",
                "montserrat-bold": "Montserrat Bold"}


def hex2rgb(h, default=WHITE):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def apply_custom(base: dict, custom: dict | None) -> dict:
    """Caption style with the user's font / colour overrides."""
    st = dict(base)
    c = custom or {}
    if c.get("font"):
        st["font"] = c["font"]
    st["size"] = int(base["size"] * float(c.get("size_scale", 1.0)))
    st["stroke"] = max(0, int(round(base["stroke"] * float(c.get("stroke_scale", 1.0)))))
    if c.get("text_color"):
        st["color"] = hex2rgb(c["text_color"])
    if c.get("active_color"):
        st["active"] = hex2rgb(c["active_color"])
    if c.get("box_color") and base["box"] is not None:
        st["box"] = hex2rgb(c["box_color"])
    if "upper" in c and c["upper"] is not None:
        st["upper"] = bool(c["upper"])
    return st


def title_style(custom: dict | None) -> dict:
    c = custom or {}
    return dict(font=c.get("title_font") or "montserrat-black",
                color=hex2rgb(c["title_color"]) if c.get("title_color") else WHITE,
                hi=hex2rgb(c["title_hi"]) if c.get("title_hi") else YELLOW)


# ------------------------------------------------------------------ easing
def ease_out_back(x: float, k: float = 1.9) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 + (k + 1) * (x - 1) ** 3 + k * (x - 1) ** 2


def ease_in_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * x)


def pop_scale(dt: float, dur: float = 0.18, start: float = 0.75) -> float:
    if dt >= dur:
        return 1.0
    return start + (1 - start) * ease_out_back(dt / dur, 2.4)


# ------------------------------------------------------------------ time mapping
def keep_segments(db: np.ndarray | None, start: float, end: float, words, enabled: bool,
                  min_gap: float = 0.8, pad: float = 0.18) -> list[tuple[float, float]]:
    """Source ranges to keep: drops dead-air pauses (jump cuts) between start and end."""
    if not enabled or db is None or len(db) == 0 or end - start < 6:
        return [(start, end)]
    a, b = max(0, int(start / HOP)), min(len(db), int(end / HOP))
    seg = db[a:b]
    if len(seg) < 20:
        return [(start, end)]
    thr = max(float(np.median(seg)) - 18.0, -52.0)
    thr = min(thr, float(np.percentile(seg, 35)))
    quiet = seg < thr
    cuts = []
    i = 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            s, e = start + i * HOP, start + j * HOP
            if e - s >= min_gap and s > start + 0.3 and e < end - 0.3:
                cs, ce = s + pad, e - pad
                if not any(w.start < ce and w.end > cs for w in words):
                    cuts.append((cs, ce))
            i = j
        else:
            i += 1
    if not cuts:
        return [(start, end)]
    keep, cur = [], start
    for cs, ce in cuts:
        if cs - cur > 0.05:
            keep.append((cur, cs))
        cur = ce
    if end - cur > 0.05:
        keep.append((cur, end))
    return keep


class TimeMap:
    def __init__(self, keep):
        self.keep = keep
        self.offsets = []
        acc = 0.0
        for s, e in keep:
            self.offsets.append(acc)
            acc += e - s
        self.duration = acc

    def to_out(self, t: float) -> float | None:
        for (s, e), off in zip(self.keep, self.offsets):
            if s - 1e-6 <= t <= e + 1e-6:
                return off + (t - s)
        return None

    def to_out_clamped(self, t: float) -> float:
        best = 0.0
        for (s, e), off in zip(self.keep, self.offsets):
            if t < s:
                return off
            if t <= e:
                return off + (t - s)
            best = off + (e - s)
        return best

    def to_src(self, t: float) -> float:
        for (s, e), off in zip(self.keep, self.offsets):
            if t <= off + (e - s) + 1e-6:
                return s + max(0.0, t - off)
        s, e = self.keep[-1]
        return e


def chunks_from_lines(lines, clip: Clip, tm: TimeMap, duration: float):
    """Edited caption lines (source time) -> caption chunks (output time)."""
    out = []
    for ln in sorted(lines, key=lambda d: d["start"]):
        if ln["end"] <= clip.start or ln["start"] >= clip.end:
            continue
        toks = str(ln.get("text", "")).split()
        if not toks:
            continue
        a = tm.to_out_clamped(max(ln["start"], clip.start))
        b = tm.to_out_clamped(min(ln["end"], clip.end))
        if b - a < 0.15:
            b = min(duration, a + 0.15 * len(toks))
        weights = np.array([len(t) + 1.0 for t in toks])
        edges = a + (b - a) * np.concatenate([[0], np.cumsum(weights) / weights.sum()])
        words = [Word(float(edges[i]), float(edges[i + 1]), t) for i, t in enumerate(toks)]
        out.append(style.Chunk(a, b, words, ln.get("emoji") or None))
    for x, y in zip(out, out[1:]):
        if y.start - x.end < 0.7:
            x.end = y.start
    return out


def caption_lines(clip: Clip, caption_style: str = "beast", emojis: bool = True) -> list[dict]:
    """Automatic caption lines for the editor (source time)."""
    st = CAPTION_STYLES.get(caption_style, CAPTION_STYLES["beast"])
    words = [w for w in clip.words if clip.start - 0.05 <= w.start < clip.end]
    lines = []
    for ch in style.make_chunks(words, st["max_words"], st["max_chars"], emojis=emojis):
        lines.append(dict(start=round(ch.words[0].start, 2), end=round(ch.words[-1].end, 2),
                          text=" ".join(w.text.strip() for w in ch.words), emoji=ch.emoji or ""))
    return lines


# ------------------------------------------------------------------ renderer
class ClipRenderer:
    """segment (for compilations): dict with any of
        hook: bool, flash_in: bool, sfx_in: [(t, name, gain)], bar: (offset, total),
        overlay: callable(out, t, renderer), music_offset: float, music_fade: (in, out)
    """

    def __init__(self, info: VideoInfo, clip: Clip, settings: RenderSettings,
                 layout: LayoutGuess | None = None, db: np.ndarray | None = None,
                 log=None, size: tuple[int, int] = (OUT_W, OUT_H), segment: dict | None = None):
        self.info = info
        self.clip = clip
        self.s = settings
        self.layout_guess = layout or LayoutGuess()
        self.db = db
        self.log = log or (lambda m: None)
        self.fps = int(settings.fps or 30)
        self.W, self.H = size
        self.landscape = self.W > self.H
        self.k = 0.72 if self.landscape else 1.0     # text scale
        self.seg = segment or {}
        self._prepared = False
        self._spr_cache: dict = {}

    # ---------------------------------------------------------- planning
    def prepare(self, reframe: bool = True, cancel=None) -> None:
        c, s, info = self.clip, self.s, self.info
        W, H, k = self.W, self.H, self.k
        words_src = [w for w in c.words if w.start >= c.start - 0.05 and w.end <= c.end + 0.3]
        self.keep = keep_segments(self.db, c.start, c.end, words_src, s.cut_silence)
        self.fillers_cut = 0
        if s.remove_fillers and words_src:
            spans = extras.filler_spans(words_src, c.start, c.end)
            if spans:
                self.keep = extras.subtract_spans(self.keep, spans)
                self.fillers_cut = len(spans)
        self.tm = TimeMap(self.keep)
        self.duration = self.tm.duration
        self.n_frames = max(1, int(round(self.duration * self.fps)))

        self.words: list[Word] = []
        for w in words_src:
            if extras.is_filler(w.text):        # never show "um" / "uh" in captions
                continue
            a = self.tm.to_out(w.start)
            if a is None:
                a = self.tm.to_out_clamped(w.start)
            b = self.tm.to_out_clamped(w.end)
            if b <= a:
                b = a + 0.12
            self.words.append(Word(a, min(b, self.duration), w.text, w.prob))

        # layout
        aspect = info.width / max(1, info.height)
        if self.landscape:
            mode = "landscape"
            facecam = None
        else:
            mode = s.layout
            if mode == "auto":
                mode = self.layout_guess.mode or "fit"
            facecam = s.facecam or self.layout_guess.facecam
            if mode == "split" and not facecam:
                mode = "fit"
            if aspect < 0.85 and mode in ("fit", "split"):
                mode = "fill"
            if s.bg_video and s.bg_video != "off" and self.seg.get("bg", True):
                mode = "stack"
        self.mode = mode
        self.facecam = facecam
        if self.landscape or aspect >= 0.85:
            self.work_h = min(info.height, 1080)
        else:
            self.work_h = min(info.height, 1920)
        self.work_w = int(round(info.width * self.work_h / max(1, info.height) / 2)) * 2

        self.cs = apply_custom(CAPTION_STYLES.get(s.caption_style, CAPTION_STYLES["beast"]), s.custom)
        self.ts = title_style(s.custom)
        self.text_w = int(1500 if self.landscape else 940)

        # positions
        glow_caps = bool(self.cs.get("reveal"))
        if mode == "landscape":
            cap_y, hook_y = int(H * 0.80), 120
        elif mode == "fit":
            fh = int(round(W * self.work_h / max(1, self.work_w) / 2)) * 2
            fh = min(fh, H)
            self.fit_h = fh
            self.fit_y = max(0, (H - fh) // 2 - 110)
            cap_y = min(self.fit_y + fh + 190, 1500)
            hook_y = max(250, self.fit_y // 2 + 20)
        elif mode == "split":
            cap_y, hook_y = SPLIT_TOP, 170
        elif mode == "stack":
            cap_y, hook_y = STACK_TOP, 190
        else:
            cap_y, hook_y = int(H * (0.55 if glow_caps else 0.67)), 330
        if not self.landscape:
            if s.caption_pos == "center":
                cap_y = H // 2
            elif s.caption_pos == "lower":
                cap_y = 1420
        self.cap_y, self.hook_y = cap_y, hook_y

        # captions
        self.chunks = []
        if s.captions:
            if c.captions is not None:
                self.chunks = chunks_from_lines(c.captions, c, self.tm, self.duration)
                if not s.emojis:
                    for ch in self.chunks:
                        ch.emoji = None
            elif self.words:
                self.chunks = style.make_chunks(self.words, self.cs["max_words"], self.cs["max_chars"],
                                                emojis=s.emojis)
        for ch in self.chunks:  # lines typed as *LIKE THIS* are action tags
            txt = " ".join(w.text for w in ch.words).strip()
            if len(txt) > 2 and txt.startswith("*") and txt.endswith("*"):
                ch.action = True
        self.chunk_colors = [style.emphasis(ch.words, i) if self.cs.get("emph") else {}
                             for i, ch in enumerate(self.chunks)]

        # meme ending (last ~1.8 s)
        self.end_t0 = None
        if s.meme_ending and self.duration > 5 and self.seg.get("ending", True):
            self.end_t0 = self.duration - min(1.9, self.duration * 0.25)

        # the "big moment" = the sound hit right at/just before the loudest point
        main = c.peak
        near = [h for h in c.hits if c.peak - 2.5 <= h <= c.peak + 0.5]
        if near:
            main = min(near, key=lambda h: abs(h - c.peak))
        peak_out = self.tm.to_out_clamped(main)
        if self.end_t0 is not None and peak_out > self.end_t0 - 0.6:
            peak_out = max(0.5, self.end_t0 - 1.5)
        self.peak = peak_out
        hits = sorted({round(self.tm.to_out_clamped(h), 2) for h in c.hits if abs(h - main) > 0.3})
        punches = []
        if s.zoom:
            amp_k = 0.6 if self.landscape else 1.0
            cand = [(peak_out, 0.16 * amp_k)] + [(h, 0.09 * amp_k) for h in hits]
            for ch in self.chunks:
                if ch.emoji:
                    cand.append((ch.start, 0.06 * amp_k))
            cand.sort(key=lambda x: -x[1])
            limit = self.end_t0 if self.end_t0 is not None else self.duration - 0.6
            for t, amp in cand:
                if t < 0.4 or t > limit:
                    continue
                if all(abs(t - p) >= 2.2 for p, _ in punches):
                    punches.append((t, amp))
            punches.sort()
        self.punches = punches
        self.big = [p for p, a in punches if abs(p - peak_out) < 0.05]

        # colour flashes + transition effects on hits
        self.flash_events = []   # (t, strength, bgr)
        self.fx_events = []      # (t, kind, strength)
        moments = [(t, t in self.big) for t, _ in punches] if punches else \
            ([(peak_out, True)] if 0.4 < peak_out < self.duration - 0.6 else [])
        for i, (t, big) in enumerate(moments):
            if s.flash_style == "color":
                col = FLASH_COLORS[i % len(FLASH_COLORS)]
                self.flash_events.append((t, 0.62 if big else 0.45, col))
            elif s.flash_style == "white" and big:
                self.flash_events.append((t, 0.45, (255, 255, 255)))
            if s.fx_transitions:
                kind = "zoomblur" if big else FX_CYCLE[i % len(FX_CYCLE)]
                self.fx_events.append((t, kind, 1.0 if big else 0.8))
        if self.seg.get("flash_in"):
            col = FLASH_COLORS[0] if s.flash_style == "color" else (255, 255, 255)
            self.flash_events.append((0.0, 0.7, col))

        # action tag (*LAUGHS*) on the big moment
        self.tags = []           # [t0, t1, text, positive]
        if s.action_tags and 0.3 < peak_out < self.duration - 0.8:
            txt, pos = style.ACTION_TAGS.get(c.kind, ("*SHOCKED*", False))
            if not any(ch.action and abs(ch.start - peak_out) < 2 for ch in self.chunks):
                self.tags.append([peak_out, min(self.duration, peak_out + 1.4), txt, pos])

        # emoji events: [t0, t1, emoji, x, y, size]
        self.emoji_events = []
        if s.emojis:
            side = 1
            esz = int(165 * k)
            for ch in self.chunks:
                if ch.emoji and not ch.action:
                    t1 = max(ch.end, ch.start + 1.1) + 0.15
                    self.emoji_events.append([ch.start, min(t1, self.duration), ch.emoji,
                                              W / 2 + side * 250 * k, None, esz])
                    side = -side
            peak_emo = style.PEAK_EMOJIS.get(c.kind, "😱")
            if not any(abs(e[0] - peak_out) < 1.2 for e in self.emoji_events) and \
                    0.3 < peak_out < self.duration - 0.5 and s.memes in ("off", None, ""):
                self.emoji_events.append([peak_out, min(self.duration, peak_out + 1.5), peak_emo,
                                          W * 0.76, None, int(230 * k)])
            self.emoji_events.sort(key=lambda e: e[0])
            for a_, b_ in zip(self.emoji_events, self.emoji_events[1:]):
                if a_[1] > b_[0]:
                    a_[1] = b_[0]
            if self.end_t0 is not None:
                self.emoji_events = [e for e in self.emoji_events if e[0] < self.end_t0]
                for e in self.emoji_events:
                    e[1] = min(e[1], self.end_t0)

        # hook title
        self.hook_spr = None
        self.hook_end = 0.0
        self.hook_type = False
        self.type_events: list[tuple[float, int]] = []   # (time, tokens visible)
        if s.hook and c.title.strip() and self.seg.get("hook", True):
            glow_hook = s.hook_style == "glow"
            if glow_hook:
                toks = glow_title_tokens(c.title)
                size = int((80 if mode not in ("split", "stack") else 68) * k)
                self.hook_args = ("montserrat-xb", size, self.text_w, 4)
                self.hook_kw = {"glow": 1.0}
                if mode == "fill":
                    self.hook_y = int(H * 0.33)
            else:
                toks = marked_tokens(c.title.upper(), self.ts["color"], self.ts["hi"])
                size = int((112 if mode not in ("split", "stack") else 86) * k)
                self.hook_args = (self.ts["font"], size, self.text_w, 14 if size > 100 else max(8, int(12 * k)))
                self.hook_kw = {}
            self.hook_toks = toks
            self.hook_spr = render_tokens(toks, *self.hook_args, shadow=True, max_lines=3, **self.hook_kw)
            full = s.hook_full if s.hook_full is not None else (mode == "fit")
            self.hook_end = self.duration if full else min(self.duration, 4.0)
            if self.end_t0 is not None:
                self.hook_end = min(self.hook_end, self.end_t0)
            if s.hook_anim == "type" and len(toks) > 1:
                self.hook_type = True
                nchars = sum(1 if e else len(t) for t, _, e in toks)
                total = min(1.5, max(0.5, nchars / 20.0))
                acc = 0
                t0 = 0.12
                for i, (t, _, e) in enumerate(toks):
                    self.type_events.append((t0 + total * acc / nchars, i + 1))
                    acc += 1 if e else len(t)
                self.hook_end = max(self.hook_end, min(self.duration, t0 + total + 2.0))

        # logo / channel name
        self.brand = self._brand_sprite()

        # meme ending pieces
        self.end_text = ""
        self.end_emoji = None
        if self.end_t0 is not None:
            raw = s.ending_text.strip() or style.ending_for(c.kind, c.start)
            parts = style.split_emojis(raw)
            self.end_text = " ".join(p.strip() for p, e in parts if not e).strip()
            emos = [p for p, e in parts if e]
            self.end_emoji = emos[0] if emos else style.PEAK_EMOJIS.get(c.kind, "😂")
            self.end_positive = c.kind in style.POSITIVE_KINDS
            if raw.startswith("-") or "💀" in raw:
                self.end_positive = False
            elif raw.startswith("+"):
                self.end_positive = True
            r = np.random.default_rng(int(c.start * 10) + 7)
            self.snow = np.column_stack([r.uniform(0, W, 110), r.uniform(0, H, 110),
                                         r.uniform(60, 220, 110), r.uniform(1.5, 5.5, 110),
                                         r.uniform(0, 6.28, 110)])

        # sound effects
        self.sfx_events = list(self.seg.get("sfx_in", []))
        self.meme_sounds = []
        if self.hook_type:  # keyboard clicks while the title types itself
            n_ev = len(self.type_events)
            for i, (t, _) in enumerate(self.type_events):
                nxt = self.type_events[i + 1][0] if i + 1 < n_ev else t + 0.18
                tok = self.hook_toks[i]
                presses = 1 if tok[2] else max(1, min(len(tok[0]), int((nxt - t) / 0.055)))
                for j in range(presses):
                    self.sfx_events.append((t + j * (nxt - t) / presses, f"key{(i * 3 + j) % 5}", 0.32))
        cs_snd = s.caption_sound
        if cs_snd and cs_snd != "off" and self.chunks:
            last = -1.0
            gain = {"key": 0.34, "click": 0.26, "cling": 0.14}.get(cs_snd, 0.25)
            for ch in self.chunks:
                for wi, w in enumerate(ch.words):
                    t = ch.start if wi == 0 else w.start
                    if t - last < 0.09 or t >= self.duration:
                        continue
                    name = f"key{int(t * 7) % 5}" if cs_snd == "key" else cs_snd
                    self.sfx_events.append((t, name, gain))
                    last = t
        if s.sfx:
            if self.hook_spr is not None and not self.hook_type:
                self.sfx_events.append((0.0, "whoosh", 0.45))
            big_gain = {"boom": 0.55, "explosion": 0.5, "vineboom": 0.6, "fahh": 0.6, "punch": 0.55,
                        "shock": 0.5, "rizz": 0.6, "core": 0.42, "bruh": 0.7, "huh": 0.7, "cash": 0.5}
            tr_gain = {"whoosh": 0.4, "camera": 0.5, "magic": 0.35, "punch": 0.35}
            big_snd = s.sfx_big
            if big_snd == "auto":
                big_snd = AUTO_BIG_SFX.get(c.kind, "vineboom")
            fx_times = {round(t, 2) for t, _, _ in self.fx_events} | {round(t, 2) for t, _, _ in self.flash_events}
            for t, amp in self.punches:
                if t in self.big:
                    if big_snd and big_snd != "off":
                        self.sfx_events.append((t, big_snd, big_gain.get(big_snd, 0.55)))
                elif round(t, 2) in fx_times and s.sfx_transition != "off" and \
                        (s.fx_transitions or s.flash_style == "color"):
                    self.sfx_events.append((t - 0.05, s.sfx_transition, tr_gain.get(s.sfx_transition, 0.4)))
                else:
                    self.sfx_events.append((t, "pop", 0.28))
            if not self.punches and self.big == [] and big_snd and big_snd != "off" and self.flash_events:
                self.sfx_events.append((peak_out, big_snd, big_gain.get(big_snd, 0.55)))
            if s.sfx_riser and peak_out >= 1.8:
                self.sfx_events.append((peak_out - 1.6, "riser", 0.32))
            last = -9.0
            if s.sfx_emoji and s.sfx_emoji != "off":
                eg = {"pop": 0.3, "click": 0.3, "cling": 0.16, "magic": 0.25, "ding_hi": 0.22}.get(s.sfx_emoji, 0.3)
                for e in self.emoji_events:
                    if e[0] - last >= 1.4 and all(abs(e[0] - t) > 0.25 for t, _ in self.punches):
                        money = len(e) > 2 and isinstance(e[2], str) and e[2] in MONEY_EMOJI
                        self.sfx_events.append((e[0], "cash" if money else s.sfx_emoji, 0.32 if money else eg))
                        last = e[0]
            if c.kind == "win":
                self.sfx_events.append((peak_out + 0.15, "ding", 0.35))
            if self.end_t0 is not None and s.sfx_ending and s.sfx_ending != "off":
                self.sfx_events.append((self.end_t0, s.sfx_ending,
                                        0.6 if s.sfx_ending in ("fahh", "bruh", "huh") else 0.45))

        self._plan_memes()
        self._plan_follow()
        self.sfx_events.extend(self.meme_sounds)

        self.track = None
        if mode in ("fill", "stack") and reframe and aspect > 0.85 and s.crop_focus == "face":
            try:
                self.track = self._face_track(cancel)
            except Cancelled:
                raise
            except Exception as e:
                self.log(f"face track failed: {e}")
        self.bg_src = None
        self._look_cache = {}
        self._prepared = True

    # ---------------------------------------------------------- 1.4: memes / follow pop-up
    def _plan_memes(self) -> None:
        """Reaction stickers + meme sounds on the big moment (and one more on long clips)."""
        s, c, W, H, k = self.s, self.clip, self.W, self.H, self.k
        self.meme_events = []      # [t0, t1, frames, frame_dur, x, y]
        if not s.memes or s.memes == "off" or not self.seg.get("memes", True):
            return
        limit = self.end_t0 if self.end_t0 is not None else self.duration - 0.4
        times = []
        if 0.3 < self.peak < limit - 0.6:
            times.append(self.peak)
        extra_n = 0 if self.duration <= 26 else max(1, int(self.duration // 35))
        for t, _ in self.punches:          # more stickers on longer clips, nicely spaced out
            if len(times) >= 1 + extra_n:
                break
            if 1.0 < t < limit - 1.5 and all(abs(t - u) > 8 for u in times + [self.peak]):
                times.append(t)
        times.sort()
        px = int(430 * k)
        for i, t0 in enumerate(times):
            seed = int(c.start * 100) + i * 7
            img_path, snd_path = extras.pick_meme(s.memes, s.meme_folder, c.kind, seed)
            frames, fdur = ([], 0.1)
            if img_path:
                frames, fdur = extras.load_sticker(img_path, px)
            if not frames:
                frames, fdur = [extras.builtin_sticker(c.kind, px)], 0.1
            x = W * (0.70 if i % 2 == 0 else 0.30)
            if self.landscape:
                y = H * 0.40
            elif self.mode == "stack":
                y = STACK_TOP * 0.45
            elif self.mode == "split":
                y = SPLIT_TOP + 330
            else:
                y = H * 0.36
            t1 = min(limit, t0 + 1.8)
            self.meme_events.append([t0, t1, frames, fdur, x, y])
            snd = extras.load_sound(snd_path) if snd_path else None
            if s.sfx or snd is not None:
                if snd is not None:
                    self.meme_sounds.append((t0, snd, 0.6))
                else:
                    name = extras.MEME_BUILTIN.get(c.kind, extras.MEME_BUILTIN["shock"])[2]
                    big = s.sfx_big if s.sfx_big != "auto" else AUTO_BIG_SFX.get(c.kind, "vineboom")
                    if not (abs(t0 - self.peak) < 0.05 and big == name):
                        self.meme_sounds.append((t0 + 0.05, name, 0.5))

    def _plan_follow(self) -> None:
        """Animated FOLLOW button that gets tapped mid-clip."""
        s, W, H, k = self.s, self.W, self.H, self.k
        self.follow = None
        if not s.follow_popup or self.duration < 8 or not self.seg.get("follow", True):
            return
        limit = (self.end_t0 if self.end_t0 is not None else self.duration) - 2.8
        t0 = None
        for cand in np.arange(max(2.5, self.duration * 0.38), max(2.6, limit), 0.25):
            if abs(cand - self.peak) > 2.2 and abs(cand + 1.3 - self.peak) > 2.2:
                t0 = float(cand)
                break
        if t0 is None:
            return
        brand = s.brand_text.strip()
        text = s.follow_text.strip() or (f"FOLLOW {brand}" if brand else "FOLLOW FOR MORE")
        a, b, hand = extras.follow_sprites(text, k)
        hook_on = self.hook_spr is not None and self.hook_end > t0
        if self.landscape:
            y = H * 0.80
        elif hook_on:
            y = H * 0.80
        else:
            y = self.hook_y if self.mode not in ("split", "stack") else 170 + a.h / 2
        self.follow = dict(t0=t0, y=y, a=a, b=b, hand=hand)
        if s.sfx:
            self.meme_sounds += [(t0, "whoosh", 0.22), (t0 + 1.0, "click", 0.35), (t0 + 1.02, "subscribe", 0.32)]

    def _draw_follow(self, out, t) -> None:
        f = self.follow
        dt = t - f["t0"]
        if dt < 0 or dt > 2.7:
            return
        W, k = self.W, self.k
        spr = f["b"] if dt >= 1.05 else f["a"]
        y = f["y"]
        alpha = 1.0
        sc = 1.0
        if dt < 0.35:
            e = ease_out_back(dt / 0.35, 1.8)
            y += (1 - e) * 140 * k
            alpha = min(1.0, dt / 0.15)
        elif 0.98 <= dt < 1.16:
            sc = 0.9 + 0.1 * abs(dt - 1.07) / 0.09
        if dt > 2.3:
            alpha = max(0.0, (2.7 - dt) / 0.4)
            sc *= 0.9 + 0.1 * alpha
        blend(out, spr.transformed(sc, 0.0), W / 2, y, alpha)
        hand = f["hand"]
        if hand is not None and 0.45 <= dt < 1.6:
            h = min(1.0, (dt - 0.45) / 0.45)
            e = ease_in_out(h)
            hx = W / 2 + spr.w * 0.28 + (1 - e) * 160 * k
            hy = y + spr.h * 0.55 + (1 - e) * 220 * k
            if 0.98 <= dt < 1.16:
                hy -= 12 * k
            ha = min(1.0, (dt - 0.45) / 0.15) * (1.0 if dt < 1.45 else max(0.0, (1.6 - dt) / 0.15))
            blend(out, hand, hx, hy, ha * alpha)

    def _brand_sprite(self) -> Sprite | None:
        s = self.s
        parts = []
        k = self.k
        if s.logo_path and os.path.isfile(s.logo_path):
            try:
                im = Image.open(s.logo_path).convert("RGBA")
                hh = int(96 * k)
                ww = max(1, int(im.width * hh / max(1, im.height)))
                parts.append(im.resize((min(ww, int(360 * k)), hh), Image.LANCZOS))
            except Exception as e:
                self.log(f"logo failed: {e}")
        if s.brand_text.strip():
            tok = [(s.brand_text.strip(), WHITE, False)]
            spr = render_tokens(tok, "montserrat-bold", int(44 * k), 700, 5, shadow=True, max_lines=1)
            rgba = np.dstack([np.clip(spr.bgr[..., ::-1] / np.maximum(spr.a, 1e-4), 0, 255),
                              spr.a * 255]).astype(np.uint8)
            parts.append(Image.fromarray(rgba, "RGBA"))
        if not parts:
            return None
        gap = 10
        w = sum(p.width for p in parts) + gap * (len(parts) - 1)
        h = max(p.height for p in parts)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        x = 0
        for p in parts:
            canvas.alpha_composite(p, (x, (h - p.height) // 2))
            x += p.width + gap
        return Sprite.from_pil(canvas)

    def _face_track(self, cancel=None):
        """Follow the person: frontal + side-on faces, sticks with the same face, smooth camera moves."""
        if face_detector() is None:
            return None
        samples_fps = 4
        args = self._decode_args(samples_fps, 480)
        p = ff.popen(args, stdout=ff.subprocess.PIPE, stderr=ff.subprocess.DEVNULL)
        w = 480
        h = int(round(self.info.height * w / max(1, self.info.width) / 2)) * 2
        fb = w * h * 3
        xs, ts = [], []
        prev = None
        i = 0
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                buf = p.stdout.read(fb)
                if len(buf) < fb:
                    break
                img = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
                faces = detect_faces(img)
                if not faces:
                    faces = extras.profile_faces(img)
                f = extras.pick_face(faces, prev)
                if f is not None:
                    prev = f[0] + f[2] / 2
                    xs.append(prev)
                    ts.append(i / samples_fps)
                i += 1
        finally:
            try:
                p.stdout.close()
            except Exception:
                pass
            p.kill()
            p.wait()
        if len(xs) < max(3, 0.2 * i):
            return None
        return extras.follow_camera(ts, xs, self.duration, samples_fps)

    # ---------------------------------------------------------- animation values
    def zoom_at(self, t: float) -> float:
        z = 1.0 + (0.05 * t / max(1.0, self.duration) if self.s.zoom and t > 0 else 0.0)
        for tp, amp in self.punches:
            dt = t - tp
            if dt < 0 or dt > 1.65:
                continue
            if dt < 0.13:
                e = ease_out_back(dt / 0.13, 1.6)
            elif dt < 1.15:
                e = 1.0
            else:
                e = 1.0 - ease_in_out((dt - 1.15) / 0.5)
            z += amp * e
        if self.end_t0 is not None and t >= self.end_t0:
            z += 0.08 * min(1.0, (t - self.end_t0) / 1.5)
        return z

    def shake_at(self, t: float) -> tuple[float, float]:
        if not self.s.shake or not self.big:
            return 0.0, 0.0
        dt = t - self.peak
        if 0 <= dt < 0.42:
            a = 22 * self.k * (1 - dt / 0.42)
            return a * math.sin(dt * 95), a * math.cos(dt * 71)
        return 0.0, 0.0

    def flash_at(self, t: float):
        """(strength, bgr) of the colour flash at time t (strength 0 = none)."""
        best = (0.0, (255, 255, 255))
        for t0, strength, col in self.flash_events:
            dt = t - t0
            if dt < 0 or dt > 0.42:
                continue
            if col == (255, 255, 255):
                a = strength * max(0.0, 1 - dt / 0.15) if dt < 0.15 else 0.0
            else:  # colour tint holds a moment, then fades (like Speed edits)
                a = strength if dt < 0.12 else strength * max(0.0, 1 - (dt - 0.12) / 0.3)
            if a > best[0]:
                best = (a, col)
        return best

    # ---------------------------------------------------------- frame building
    @staticmethod
    def _warp_into(dst, src, box, cx, cy, cw, ch):
        """Map src rect centred (cx, cy) of size (cw, ch) onto dst box (x, y, w, h)."""
        bx, by, bw, bh = box
        H, W = src.shape[:2]
        cw, ch = min(cw, W), min(ch, H)
        x0 = min(max(cx - cw / 2, 0.0), W - cw)
        y0 = min(max(cy - ch / 2, 0.0), H - ch)
        sx, sy = bw / cw, bh / ch
        M = np.array([[sx, 0, -x0 * sx], [0, sy, -y0 * sy]], np.float32)
        region = dst[by:by + bh, bx:bx + bw]
        cv2.warpAffine(src, M, (bw, bh), dst=region, flags=cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_REPLICATE)

    def _blur_bg(self, frame, out):
        H, W = frame.shape[:2]
        aspect = self.W / self.H
        bw = max(16, self.W // 10)
        bh = max(16, int(bw / aspect))
        ch_ = min(H, W / aspect)
        cw_ = ch_ * aspect
        x0, y0 = int((W - cw_) / 2), int((H - ch_) / 2)
        small = cv2.resize(frame[y0:y0 + int(ch_), x0:x0 + int(cw_)], (bw, bh), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), 2.2)
        cv2.resize(small, (self.W, self.H), dst=out, interpolation=cv2.INTER_LINEAR)
        cv2.convertScaleAbs(out, dst=out, alpha=0.55, beta=0)

    def _crop_cx(self, t: float, W: float, cw: float) -> float:
        """Horizontal centre of the vertical crop: follows the face, or a fixed side."""
        focus = self.s.crop_focus
        if self.track is not None:
            cx = float(np.interp(max(0.0, t), self.track[0], self.track[1])) * W
        elif focus == "left":
            cx = cw / 2
        elif focus == "right":
            cx = W - cw / 2
        else:
            cx = W / 2
        return min(max(cx, cw / 2), W - cw / 2) if cw < W else W / 2

    def base_frame(self, frame: np.ndarray, t: float) -> np.ndarray:
        H, W = frame.shape[:2]
        OW, OH = self.W, self.H
        z = self.zoom_at(t)
        dx, dy = self.shake_at(t)
        out = np.empty((OH, OW, 3), np.uint8)
        if self.mode == "landscape":
            src_aspect = W / H
            if src_aspect >= 1.55:
                ch = H / z
                cw = min(W, ch * OW / OH)
                ch = cw * OH / OW
                kk = ch / OH
                self._warp_into(out, frame, (0, 0, OW, OH), W / 2 + dx * kk, H / 2 + dy * kk, cw, ch)
            else:  # vertical / square source inside a 16:9 frame
                self._blur_bg(frame, out)
                fw = int(round(OH * src_aspect / 2)) * 2
                x0 = (OW - fw) // 2
                region = np.empty((OH, fw, 3), np.uint8)
                self._warp_into(region, frame, (0, 0, fw, OH), W / 2, H / 2 + dy, W / z, H / z)
                out[:, x0:x0 + fw] = region
        elif self.mode == "fill":
            if W / H > OW / OH:
                ch = H / z
                cw = ch * OW / OH
            else:
                cw = W / z
                ch = cw * OH / OW
            cx = self._crop_cx(t, W, cw)
            kk = ch / OH
            self._warp_into(out, frame, (0, 0, OW, OH), cx + dx * kk, H / 2 + dy * kk, cw, ch)
        elif self.mode == "stack":
            top = STACK_TOP
            if W / H > OW / top:
                ch = H / z
                cw = ch * OW / top
            else:
                cw = W / z
                ch = cw * top / OW
            cx = self._crop_cx(t, W, cw)
            kk = ch / top
            self._warp_into(out, frame, (0, 0, OW, top), cx + dx * kk, H / 2 + dy * kk, cw, ch)
            if self.bg_src is None:
                self.bg_src = extras.BgSource(self.s.bg_video, self.s.bg_folder, OW, OH - top, self.fps,
                                              self.duration, int(self.clip.start * 10), self.log)
                self.log(f"background video: {self.bg_src.name}")
            out[top:] = self.bg_src.frame(t)
            out[top - 3:top + 3] = 0
        elif self.mode == "split":
            fx, fy, fw, fh = self.facecam
            fx, fy, fw, fh = fx * W, fy * H, fw * W, fh * H
            top_aspect = OW / SPLIT_TOP
            if fw / max(fh, 1) > top_aspect:
                ch, cw = fh, fh * top_aspect
            else:
                cw, ch = fw, fw / top_aspect
            kk = ch / SPLIT_TOP
            self._warp_into(out, frame, (0, 0, OW, SPLIT_TOP), fx + fw / 2 + dx * kk * 0.5,
                            fy + fh / 2 + dy * kk * 0.5, cw, ch)
            bot_h = OH - SPLIT_TOP
            ch = H / z
            cw = ch * OW / bot_h
            if cw > W:
                cw = W / z
                ch = cw * bot_h / OW
            kk = ch / bot_h
            self._warp_into(out, frame, (0, SPLIT_TOP, OW, bot_h), W / 2 + dx * kk, H / 2 + dy * kk, cw, ch)
            out[SPLIT_TOP - 4:SPLIT_TOP + 4] = 0
        else:  # fit + blurred background
            self._blur_bg(frame, out)
            fh = self.fit_h
            fy = int(self.fit_y + dy)
            fy = min(max(fy, 0), OH - fh)
            region = np.empty((fh, OW, 3), np.uint8)
            self._warp_into(region, frame, (0, 0, OW, fh), W / 2 + dx * (W / OW), H / 2, W / z, H / z)
            out[fy:fy + fh] = region
        if self.s.look and self.s.look != "normal":
            self._apply_look(out)
        for t0, kind, strength in self.fx_events:
            dt = t - t0
            if 0 <= dt < 0.36:
                self._apply_fx(out, kind, strength * (1 - dt / 0.36), dt)
        if self.end_t0 is not None and t >= self.end_t0:
            g = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
            g = cv2.convertScaleAbs(g, alpha=1.15, beta=-10)
            cv2.cvtColor(g, cv2.COLOR_GRAY2BGR, dst=out)
        fl, col = self.flash_at(t)
        if fl > 0:
            cv2.addWeighted(out, 1 - fl, self._solid(col), fl, 0, dst=out)
        return out

    # ---------------------------------------------------------- looks & effects
    def _solid(self, col):
        key = ("solid", col)
        img = self._look_cache.get(key) if hasattr(self, "_look_cache") else None
        if img is None:
            img = np.empty((self.H, self.W, 3), np.uint8)
            img[:] = col
            self._look_cache = getattr(self, "_look_cache", {})
            self._look_cache[key] = img
        return img

    def _apply_look(self, out):
        cache = self._look_cache
        if self.s.look == "vibrant":
            g = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            cv2.addWeighted(out, 1.35, g, -0.35, -6, dst=out)
            return
        # film: warm grade + vignette + grain
        if "lut" not in cache:
            x = np.arange(256, dtype=np.float32)
            b = np.clip(x * 0.92 + 6, 0, 255)
            gch = np.clip(x * 0.98 + 8, 0, 255)
            r = np.clip(x * 1.04 + 10, 0, 255)
            cache["lut"] = np.dstack([b, gch, r]).astype(np.uint8).reshape(256, 1, 3)
            yy, xx = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
            d = np.sqrt(((xx - self.W / 2) / (self.W * 0.62)) ** 2 + ((yy - self.H / 2) / (self.H * 0.62)) ** 2)
            v = np.clip(1.08 - 0.55 * d ** 2, 0.45, 1.0)
            cache["vig"] = cv2.merge([(v * 255).astype(np.uint8)] * 3)
            rng = np.random.default_rng(3)
            cache["grain"] = [cv2.merge([rng.integers(0, 14, (self.H, self.W), dtype=np.uint8)] * 3)
                              for _ in range(3)]
            cache["gi"] = 0
        cv2.LUT(out, cache["lut"], dst=out)
        cv2.multiply(out, cache["vig"], dst=out, scale=1 / 255)
        cache["gi"] = (cache["gi"] + 1) % 3
        cv2.add(out, cache["grain"][cache["gi"]], dst=out)
        cv2.subtract(out, cache["grain"][(cache["gi"] + 1) % 3], dst=out)

    def _apply_fx(self, out, kind, e, dt):
        H, W = out.shape[:2]
        if e <= 0.01:
            return
        if kind == "zoomblur":
            acc = out.astype(np.float32) * 0.45
            for i, sc in enumerate((1.03, 1.06, 1.1)):
                s2 = 1 + (sc - 1) * e
                M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, s2)
                acc += cv2.warpAffine(out, M, (W, H), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REFLECT).astype(np.float32) * (0.55 / 3)
            out[:] = np.clip(acc, 0, 255).astype(np.uint8)
        elif kind == "glitch":
            sh = int(26 * e) + 2
            b = np.roll(out[..., 0], sh, axis=1)
            r = np.roll(out[..., 2], -sh, axis=1)
            out[..., 0] = b
            out[..., 2] = r
            rng = np.random.default_rng(int(dt * 1000) + 11)
            for _ in range(7):
                y = int(rng.integers(0, H - 40))
                hh = int(rng.integers(8, 60))
                out[y:y + hh] = np.roll(out[y:y + hh], int(rng.integers(-90, 90) * e), axis=1)
            out[::4] = (out[::4] * (1 - 0.35 * e)).astype(np.uint8)
        elif kind == "streak":
            y = int(H * (0.3 + 0.35 * ((self.clip.start * 7) % 1)))
            band = np.zeros((90, W, 3), np.uint8)
            band[40:50] = 255
            band = cv2.GaussianBlur(band, (0, 0), 14)
            band[42:48] = 255
            y0 = max(0, y - 45)
            roi = out[y0:y0 + 90]
            cv2.add(roi, (band[: roi.shape[0]] * e).astype(np.uint8), dst=roi)
            if dt < 0.1:
                cv2.addWeighted(out, 1 - 0.35 * e, self._solid((255, 255, 255)), 0.35 * e, 0, dst=out)
        elif kind == "leak":
            key = "leak"
            if key not in self._look_cache:
                small = np.zeros((96, 54, 3), np.float32)
                yy, xx = np.mgrid[0:96, 0:54].astype(np.float32)
                d = np.sqrt(((xx - 50) / 40) ** 2 + ((yy - 18) / 55) ** 2)
                m = np.clip(1.2 - d, 0, 1) ** 1.5
                small[..., 0] = m * 60
                small[..., 1] = m * 150
                small[..., 2] = m * 255
                self._look_cache[key] = cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC)
            leak = self._look_cache[key]
            cv2.add(out, (leak * e).astype(np.uint8), dst=out)

    def _chunk_sprite(self, ci: int, active: int | None) -> Sprite:
        st = self.cs
        reveal = bool(st.get("reveal"))
        key = ("c", ci, active if (reveal or st["box"] is not None or st["active"] != st["color"]
                                   or st["active_scale"] != 1.0) else None)
        spr = self._spr_cache.get(key)
        if spr is None:
            ch = self.chunks[ci]
            toks = []
            if ch.action:
                pos = any(w in " ".join(x.text for x in ch.words).lower()
                          for w in ("laugh", "celebrat", "hype", "happy", "win"))
                col = style.NEON["green"] if pos else style.NEON["red"]
                for w in ch.words:
                    toks.append((w.text.strip().upper(), col, False))
                spr = render_tokens(toks, "montserrat-xb", int(st["size"] * 0.95 * self.k), self.text_w,
                                    4, shadow=True, max_lines=2, glow=1.0, one_line_min=0.7)
                from .graphics import skewed
                spr = skewed(spr, -0.18)
            else:
                colors = self.chunk_colors[ci] if ci < len(self.chunk_colors) else {}
                for wi, w in enumerate(ch.words):
                    txt = w.text.strip()
                    if st["upper"]:
                        txt = txt.upper()
                    if st["upper"] and st["font"] != "montserrat-bold":
                        txt = txt.strip(",.")
                    if reveal:
                        col = colors.get(wi, st["color"])
                        if active is None or wi > active:
                            col = None            # not said yet: keep its space, don't draw
                    elif wi in colors and st.get("emph"):
                        col = colors[wi]
                    else:
                        col = st["active"] if (active == wi and st["box"] is None) else st["color"]
                    toks.append((txt, col, False))
                spr = render_tokens(toks, st["font"], int(st["size"] * self.k), self.text_w,
                                    max(0, int(st["stroke"] * self.k)), shadow=True,
                                    box_index=active if st["box"] is not None else None,
                                    box_color=st["box"], max_lines=2,
                                    scale_index=None if reveal else active, scale_amt=st["active_scale"],
                                    one_line_min=0.72, glow=float(st.get("glow", 0.0)))
            if len(self._spr_cache) > 400:
                self._spr_cache.clear()
            self._spr_cache[key] = spr
        return spr

    def _tag_sprite(self, text: str, positive: bool) -> Sprite:
        key = ("tag", text, positive)
        if key not in self._spr_cache:
            col = style.NEON["green"] if positive else style.NEON["red"]
            spr = render_tokens([(text, col, False)], "montserrat-xb", int(82 * self.k), self.text_w, 4,
                                shadow=True, max_lines=1, glow=1.0)
            from .graphics import skewed
            self._spr_cache[key] = skewed(spr, -0.18)
        return self._spr_cache[key]

    def _ending_sprite(self) -> Sprite | None:
        key = ("ending",)
        if key not in self._spr_cache:
            spr = None
            if self.end_text:
                col = style.NEON["green"] if self.end_positive else style.NEON["red"]
                spr = render_tokens([(w, col, False) for w in self.end_text.upper().split()],
                                    "montserrat-black", int(118 * self.k), self.text_w, 5, shadow=True,
                                    max_lines=2, glow=1.2, one_line_min=0.75)
            self._spr_cache[key] = spr
        return self._spr_cache[key]

    def _type_sprite(self, n: int) -> Sprite:
        key = ("type", n)
        spr = self._spr_cache.get(key)
        if spr is None:
            if n >= len(self.hook_toks):
                spr = self.hook_spr
            else:
                toks = [tok if i < n else (tok[0], "hidden" if tok[2] else None, tok[2])
                        for i, tok in enumerate(self.hook_toks)]
                spr = render_tokens(toks, *self.hook_args, shadow=True, max_lines=3)
            self._spr_cache[key] = spr
        return spr

    def _emoji_sprite(self, e: str, px: int) -> Sprite | None:
        key = ("e", e, px)
        if key not in self._spr_cache:
            im = emoji_image(e, px)
            self._spr_cache[key] = Sprite.from_pil(im) if im is not None else None
        return self._spr_cache[key]

    def overlays(self, out: np.ndarray, t: float) -> None:
        W, H, k = self.W, self.H, self.k
        cap_top = self.cap_y
        ending = self.end_t0 is not None and t >= self.end_t0
        cap_on = False
        for ci, ch in enumerate(self.chunks):
            if ending:
                break
            if ch.start <= t < ch.end:
                cap_on = True
                active = None
                for wi, w in enumerate(ch.words):
                    if w.start <= t + 0.02:
                        active = wi
                spr = self._chunk_sprite(ci, active)
                pop = self.cs["pop"]
                sc = pop_scale(t - ch.start, 0.17, 1.0 - 0.3 * pop) if pop > 0 else 1.0
                blend(out, spr.transformed(sc, 0.0), W / 2, self.cap_y)
                cap_top = self.cap_y - spr.h / 2
                break
        for t0, t1, txt, pos in self.tags:
            if t0 <= t < t1 and not ending:
                spr = self._tag_sprite(txt, pos)
                dt = t - t0
                sc = pop_scale(dt, 0.2, 0.5)
                ty = self.cap_y if not cap_on else cap_top - spr.h / 2 - 20 * k
                blend(out, spr.transformed(sc, 0.0), W / 2, ty)
                cap_top = min(cap_top, ty - spr.h / 2)
        if ending:
            self._draw_ending(out, t)
        for t0, t1, e, x, y, px in self.emoji_events:
            if t0 <= t < t1:
                spr = self._emoji_sprite(e, px)
                if spr is None:
                    continue
                dt = t - t0
                sc = ease_out_back(dt / 0.24, 2.6) if dt < 0.24 else 1.0
                if t1 - t < 0.14:
                    sc *= max(0.0, (t1 - t) / 0.14)
                ang = 9 * math.sin(2 * math.pi * 1.3 * dt) * (1 if x > W / 2 else -1)
                yy = y if y is not None else min(cap_top, self.cap_y - 60 * k) - px * 0.62
                if px > 200 * k:
                    if self.landscape:
                        yy = H * 0.42
                    else:
                        yy = min(self.cap_y - 330, cap_top - px * 0.62) if self.mode != "split" else SPLIT_TOP + 300
                blend(out, spr.transformed(max(sc, 0.01), ang), x, yy)
        for t0, t1, frames, fdur, x, y in getattr(self, "meme_events", []):
            if t0 <= t < t1:
                dt = t - t0
                spr = frames[int(dt / fdur) % len(frames)] if len(frames) > 1 else frames[0]
                sc = ease_out_back(dt / 0.28, 2.2) if dt < 0.28 else 1.0 + 0.025 * math.sin(dt * 9)
                if t1 - t < 0.18:
                    sc *= max(0.0, (t1 - t) / 0.18)
                ang = (7 if x > W / 2 else -7) + 3 * math.sin(dt * 6)
                blend(out, spr.transformed(max(sc, 0.01), ang), x, y)
        if self.hook_spr is not None and t < self.hook_end and self.hook_type:
            n = 0
            last_t = 0.0
            for tt, cnt in self.type_events:
                if tt <= t:
                    n, last_t = cnt, tt
            if n > 0:
                spr = self._type_sprite(n)
                sc = 1.0 + 0.05 * max(0.0, 1 - (t - last_t) / 0.1)
                alpha = 1.0
                left = self.hook_end - t
                if self.hook_end < self.duration and left < 0.25:
                    alpha = left / 0.25
                blend(out, spr.transformed(sc, -2.5), W / 2, self.hook_y, alpha)
        elif self.hook_spr is not None and t < self.hook_end:
            dt = t
            sc = 0.35 + 0.65 * ease_out_back(dt / 0.32, 2.0) if dt < 0.32 else 1.0
            alpha = 1.0
            left = self.hook_end - t
            if self.hook_end < self.duration and left < 0.25:
                sc *= 0.85 + 0.15 * left / 0.25
                alpha = left / 0.25
            ang = -2.5 + (1.5 * math.sin(t * 2.2) if dt > 0.32 else 0.0) * 0.4
            blend(out, self.hook_spr.transformed(sc, ang), W / 2, self.hook_y, alpha)
        if getattr(self, "follow", None) is not None and not ending:
            self._draw_follow(out, t)
        ov = self.seg.get("overlay")
        if ov is not None:
            ov(out, t, self)
        if self.brand is not None:
            m = int(34 * k)
            pos = self.s.brand_pos
            bx = m + self.brand.w / 2 if "left" in pos else W - m - self.brand.w / 2
            if "top" in pos:
                by = int(40 * k) + 12 + self.brand.h / 2
            else:
                by = H - int(70 * k) - self.brand.h / 2
            blend(out, self.brand, bx, by, max(0.05, min(1.0, self.s.brand_opacity)))
        if self.s.progress_bar:
            off, total = self.seg.get("bar", (0.0, self.duration))
            frac = min(1.0, (off + t) / max(0.01, total))
            bh = 12 if not self.landscape else 8
            out[0:bh, :] = (out[0:bh, :] * 0.4).astype(np.uint8)
            out[0:bh, : int(W * frac)] = (0, 215, 255)

    def _draw_ending(self, out, t):
        W, H, k = self.W, self.H, self.k
        dt = t - self.end_t0
        # falling snow / sparkles
        for x0, y0, sp, r, ph in self.snow:
            x = int((x0 + 18 * math.sin(ph + dt * 1.7)) % W)
            y = int((y0 + sp * (dt + 2)) % H)
            cv2.circle(out, (x, y), int(r * k), (255, 255, 255), -1, lineType=cv2.LINE_AA)
        cy = H * (0.44 if not self.landscape else 0.42)
        if self.end_emoji:
            spr = self._emoji_sprite(self.end_emoji, int(250 * k))
            if spr is not None:
                sc = ease_out_back(dt / 0.3, 2.4) if dt < 0.3 else 1.0 + 0.03 * math.sin(dt * 7)
                blend(out, spr.transformed(max(sc, 0.01), 6 * math.sin(dt * 5)), W / 2, cy - 40 * k)
        txt = self._ending_sprite()
        if txt is not None:
            sc = pop_scale(dt - 0.08, 0.25, 0.4) if dt > 0.08 else 0.01
            blend(out, txt.transformed(max(sc, 0.01), 0.0), W / 2, cy + 150 * k)

    def compose(self, frame: np.ndarray, t: float) -> np.ndarray:
        out = self.base_frame(frame, t)
        self.overlays(out, t)
        return out

    # ---------------------------------------------------------- ffmpeg plumbing
    def _select_expr(self, start: float) -> str | None:
        if len(self.keep) <= 1:
            return None
        parts = [f"between(t,{s - start:.3f},{e - start:.3f})" for s, e in self.keep]
        return "+".join(parts)

    def _decode_args(self, fps: int, width: int | None = None) -> list[str]:
        start = self.keep[0][0]
        dur = self.keep[-1][1] - start
        vf = [f"fps={fps}"]
        sel = self._select_expr(start)
        if sel:
            vf.append(f"select='{sel}'")
            vf.append(f"setpts=N/{fps}/TB")
        if width:
            vf.append(f"scale={width}:-2")
        else:
            vf.append(f"scale={self.work_w}:{self.work_h}:flags=bicubic")
        return [ff.tool("ffmpeg"), "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur + 0.05:.3f}",
                "-i", self.info.path, "-an", "-sn", "-dn", "-vf", ",".join(vf),
                "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]

    def _audio(self) -> np.ndarray:
        n = int(round(self.duration * sfx.SR))
        if not self.info.has_audio:
            return np.zeros((n, 2), np.float32)
        start = self.keep[0][0]
        dur = self.keep[-1][1] - start
        args = [ff.tool("ffmpeg"), "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur + 0.05:.3f}",
                "-i", self.info.path, "-vn", "-sn"]
        sel = self._select_expr(start)
        if sel:
            args += ["-af", f"aselect='{sel}',asetpts=N/SR/TB"]
        args += ["-ac", "2", "-ar", str(sfx.SR), "-f", "f32le", "-"]
        p = ff.run(args)
        a = np.frombuffer(p.stdout, np.float32)
        a = a[: len(a) // 2 * 2].reshape(-1, 2).copy()
        if len(a) < n:
            a = np.vstack([a, np.zeros((n - len(a), 2), np.float32)])
        return a[:n]

    def mixed_audio(self) -> np.ndarray:
        audio = self._audio()
        s = self.s
        if s.music and s.music != "off":
            path = music.track_path(music.pick(s.music, self.clip.kind), s.music_file)
            if path:
                try:
                    fi, fo = self.seg.get("music_fade", (True, True))
                    bed = music.bed(path, self.duration, self.seg.get("music_offset", 0.0), fi, fo)
                    audio = music.mix(audio, bed, s.music_volume, s.music_duck)
                except Exception as e:
                    self.log(f"music failed: {e!r}")
        audio = self._voice_hook(audio)
        if self.sfx_events:
            audio = sfx.mix(audio, self.sfx_events)
        return audio

    def voice_line(self) -> str:
        s, c = self.s, self.clip
        if s.voice_text.strip():
            return s.voice_text.strip()
        if c.title.strip():
            return extras.spoken_text(c.title)
        return tts.KIND_LINES.get(c.kind, "Wait for it...")

    def _voice_hook(self, audio: np.ndarray) -> np.ndarray:
        """AI narrator reads the hook at the start; everything else dips under it."""
        if not self.s.voice_hook or not self.seg.get("voice", True):
            return audio
        v = tts.synth(self.voice_line(), self.s.voice_gender, self.log)
        if v is None or not len(v):
            return audio
        sr = sfx.SR
        i0 = int(0.12 * sr)
        n = len(audio)
        if i0 >= n:
            return audio
        v = v[: n - i0]
        env = np.zeros(n, np.float32)
        a, b = i0, i0 + len(v)
        r = int(0.08 * sr)
        env[a:b] = 1.0
        env[max(0, a - r):a] = np.linspace(0, 1, a - max(0, a - r), dtype=np.float32)
        env[b:min(n, b + r)] = np.linspace(1, 0, min(n, b + r) - b, dtype=np.float32)
        out = audio * (1 - 0.7 * env)[:, None]
        out[a:b] += (v * 0.95)[:, None]
        peak = float(np.max(np.abs(out))) if n else 0.0
        if peak > 0.99:
            out *= 0.99 / peak
        return out.astype(np.float32)

    def render(self, out_path: str, progress=None, cancel=None, preview: bool = False) -> str:
        if not self._prepared:
            self.prepare(cancel=cancel)
        progress = progress or (lambda f: None)
        audio = self.mixed_audio()
        tmpdir = tempfile.mkdtemp(prefix="viralcut_")
        apath = os.path.join(tmpdir, "audio.f32")
        audio.astype(np.float32).tofile(apath)
        enc = self.s.encoder or ff.best_encoder()
        tmp_out = out_path + ".part.mp4"
        vf = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
        if preview:
            vf = f"scale={self.W // 2}:{self.H // 2}:out_color_matrix=bt709:out_range=tv,format=yuv420p"
        venc = ff.encoder_args(enc, self.s.quality)
        if preview and enc == "libx264":
            venc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "27"]
        enc_args = [ff.tool("ffmpeg"), "-v", "error", "-y",
                    "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{self.W}x{self.H}",
                    "-r", str(self.fps), "-i", "-",
                    "-f", "f32le", "-ar", str(sfx.SR), "-ac", "2", "-i", apath,
                    "-map", "0:v", "-map", "1:a", "-vf", vf, *venc,
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-r", str(self.fps),
                    "-af", "acompressor=threshold=0.125:ratio=3:attack=5:release=150:makeup=2,"
                    "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
                    tmp_out]
        errf = open(os.path.join(tmpdir, "enc.log"), "w+b")
        dec = ff.popen(self._decode_args(self.fps), stdout=ff.subprocess.PIPE,
                       stderr=ff.subprocess.DEVNULL)
        encp = ff.popen(enc_args, stdin=ff.subprocess.PIPE, stdout=ff.subprocess.DEVNULL,
                        stderr=errf)
        fb = self.work_w * self.work_h * 3
        q: queue.Queue = queue.Queue(maxsize=6)

        def reader():
            try:
                while True:
                    buf = dec.stdout.read(fb)
                    if len(buf) < fb:
                        break
                    q.put(np.frombuffer(buf, np.uint8).reshape(self.work_h, self.work_w, 3))
            except Exception:
                pass
            finally:
                q.put(None)

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        written = 0
        last = None
        ok = False
        try:
            while written < self.n_frames:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                fr = q.get()
                if fr is None:
                    if last is None:
                        break
                    while written < self.n_frames:
                        encp.stdin.write(self.compose(last, written / self.fps).tobytes())
                        written += 1
                    break
                last = fr
                encp.stdin.write(self.compose(fr, written / self.fps).tobytes())
                written += 1
                if written % 10 == 0:
                    progress(written / self.n_frames)
            ok = written > 0
        except (BrokenPipeError, OSError) as e:
            if not (cancel is not None and cancel.is_set()):
                raise ff.FFError(f"The encoder stopped: {self._err(errf)}") from e
        finally:
            try:
                encp.stdin.close()
            except Exception:
                pass
            try:
                dec.stdout.close()
            except Exception:
                pass
            dec.kill()
            dec.wait()
            if getattr(self, "bg_src", None) is not None:
                self.bg_src.close()
                self.bg_src = None
            if cancel is not None and cancel.is_set():
                encp.kill()
            encp.wait()
            th.join(timeout=2)
        if cancel is not None and cancel.is_set():
            _rm(tmp_out)
            raise Cancelled()
        if encp.returncode != 0 or not ok:
            msg = self._err(errf)
            errf.close()
            _rm(tmp_out)
            if enc != "libx264" and self.s.encoder is None:
                self.log(f"{enc} failed, retrying with CPU: {msg}")
                self.s.encoder = "libx264"
                try:
                    return self.render(out_path, progress, cancel, preview)
                finally:
                    self.s.encoder = None
            raise ff.FFError(f"Export failed: {msg}")
        errf.close()
        _rm(apath)
        try:
            os.remove(os.path.join(tmpdir, "enc.log"))
            os.rmdir(tmpdir)
        except OSError:
            pass
        if os.path.exists(out_path):
            os.remove(out_path)
        os.replace(tmp_out, out_path)
        progress(1.0)
        return out_path

    @staticmethod
    def _err(f) -> str:
        try:
            f.flush()
            f.seek(0)
            return f.read().decode("utf-8", "replace").strip()[-600:] or "unknown error"
        except Exception:
            return "unknown error"

    # ---------------------------------------------------------- stills
    def _frame_at(self, t_out: float):
        t_out = max(0.0, min(self.duration - 0.02, t_out))
        img = ff.grab_frame(self.info.path, self.tm.to_src(t_out))
        if img is None:
            return None
        return cv2.resize(img, (self.work_w, self.work_h), interpolation=cv2.INTER_AREA)

    def preview(self, t_out: float | None = None) -> np.ndarray | None:
        """One finished frame at output time t_out (default: the big moment)."""
        if not self._prepared:
            self.prepare(reframe=False)
        if t_out is None:
            t_out = min(self.duration - 0.05, self.peak + 0.35)
            for ch in self.chunks:
                if ch.start <= t_out < ch.end:
                    break
            else:
                near = [ch for ch in self.chunks if abs(ch.start - t_out) < 4]
                if near:
                    t_out = min(near, key=lambda ch: abs(ch.start - t_out)).start + 0.3
        t_out = max(0.0, min(self.duration - 0.02, t_out))
        img = self._frame_at(t_out)
        if img is None:
            return None
        out = self.compose(img, t_out)
        if getattr(self, "bg_src", None) is not None:
            self.bg_src.close()
        return out

    def cover(self, out_path: str, title: str | None = None, rank: int | None = None) -> str | None:
        """Cover / thumbnail image: the big moment + a huge title."""
        if not self._prepared:
            self.prepare(reframe=False)
        img = self._frame_at(self.peak + 0.2)
        if img is None:
            return None
        out = self.base_frame(img, -1.0)
        if getattr(self, "bg_src", None) is not None:
            self.bg_src.close()
        W, H, k = self.W, self.H, self.k
        grad = np.linspace(0.35, 0.0, H // 2, dtype=np.float32)
        if self.landscape:
            out[:] = (out * 0.8).astype(np.uint8)
        else:
            out[: H // 2] = (out[: H // 2] * (1 - grad[:, None, None])).astype(np.uint8)
        text = (title if title is not None else self.clip.title).strip()
        if text:
            toks = marked_tokens(text.upper(), self.ts["color"], self.ts["hi"])
            spr = render_tokens(toks, self.ts["font"], int(150 * k if not self.landscape else 120),
                                int(980 if not self.landscape else 1100), 16, shadow=True, max_lines=4)
            if self.landscape:
                blend(out, spr.transformed(1.0, -2.0), W * 0.36, H * 0.5)
            else:
                blend(out, spr.transformed(1.0, -3.0), W / 2, H * 0.36)
        if rank is not None:
            badge = render_tokens([(f"#{rank}", YELLOW, False)], "montserrat-black", int(170 * k), 600, 16,
                                  shadow=True, max_lines=1)
            blend(out, badge.transformed(1.0, -8.0), 40 + badge.w / 2, (H * 0.13 if not self.landscape else 140))
        if self.brand is not None:
            self.overlays_brand_only(out)
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            return None
        with open(out_path, "wb") as f:
            f.write(buf.tobytes())
        return out_path

    def overlays_brand_only(self, out):
        k, W, H = self.k, self.W, self.H
        m = int(34 * k)
        pos = self.s.brand_pos
        bx = m + self.brand.w / 2 if "left" in pos else W - m - self.brand.w / 2
        by = int(40 * k) + 12 + self.brand.h / 2 if "top" in pos else H - int(70 * k) - self.brand.h / 2
        blend(out, self.brand, bx, by, max(0.05, min(1.0, self.s.brand_opacity)))


def _rm(p):
    try:
        if p and os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


def safe_name(s: str, n: int = 40) -> str:
    s = style.strip_marks(s)
    s = "".join(ch for ch in s if ch.isalnum() or ch in " -_").strip()
    s = "_".join(s.split())[:n]
    return s or "clip"
