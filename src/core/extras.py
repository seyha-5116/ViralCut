"""ViralCut 1.4 extras: filler words, smooth face-follow camera, split-screen background video,
meme stickers, the FOLLOW pop-up, ready-to-post caption text and platform safe zones."""
from __future__ import annotations

import colorsys
import math
import os
import random
import re
from collections import Counter

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import ff
from .graphics import Sprite, emoji_image, font

VIDEO_EXT = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".ts", ".wmv")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
SOUND_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac", ".opus")

# ------------------------------------------------------------------ filler words
FILLERS = {"um", "umm", "ummm", "uh", "uhh", "uhhh", "uhm", "uhmm", "erm", "er", "err", "ah", "ahh",
           "hmm", "hm", "hmmm", "mm", "mmm", "eh", "ehh"}
_FILLER_RE = re.compile(r"^(u+h+m*|u+m+|e+r+m*|a+h+|h+m+|m{2,}|e+h+)$")


def norm_word(text: str) -> str:
    return re.sub(r"[^\w']", "", (text or "").lower())


def is_filler(text: str) -> bool:
    w = norm_word(text)
    return bool(w) and (w in FILLERS or bool(_FILLER_RE.match(w)))


def filler_spans(words, start: float, end: float, pad: float = 0.03) -> list[tuple[float, float]]:
    out = []
    for w in words:
        if is_filler(w.text) and w.end > start and w.start < end and w.end - w.start < 1.5:
            out.append((max(start, w.start - pad), min(end, w.end + pad)))
    return out


def subtract_spans(keep, spans, min_len: float = 0.08):
    """keep minus spans (both lists of (start, end)); drops pieces shorter than min_len."""
    res = list(keep)
    for cs, ce in sorted(spans):
        nxt = []
        for a, b in res:
            if ce <= a or cs >= b:
                nxt.append((a, b))
                continue
            if cs - a >= min_len:
                nxt.append((a, cs))
            if b - ce >= min_len:
                nxt.append((ce, b))
        res = nxt
    return res or list(keep)


# ------------------------------------------------------------------ face-follow camera
_PROFILE = None


def _profile_detector():
    global _PROFILE
    if _PROFILE is not None:
        return _PROFILE or None
    paths = [ff.asset("haarcascade_profileface.xml")]
    try:
        paths.insert(0, os.path.join(cv2.data.haarcascades, "haarcascade_profileface.xml"))
    except Exception:
        pass
    for p in paths:
        if os.path.isfile(p):
            c = cv2.CascadeClassifier(p)
            if not c.empty():
                _PROFILE = c
                return c
    _PROFILE = False
    return None


def profile_faces(img) -> list[tuple[float, float, float, float]]:
    """Side-on faces (both directions), normalised (x, y, w, h)."""
    det = _profile_detector()
    if det is None or img is None:
        return []
    h, w = img.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    ms = (max(24, w // 30), max(24, w // 30))
    out = [(x / w, y / h, fw / w, fh / h) for (x, y, fw, fh) in
           det.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=7, minSize=ms)]
    flipped = cv2.flip(gray, 1)
    out += [((w - x - fw) / w, y / h, fw / w, fh / h) for (x, y, fw, fh) in
            det.detectMultiScale(flipped, scaleFactor=1.1, minNeighbors=7, minSize=ms)]
    return out


def pick_face(faces, prev_x: float | None, min_w: float = 0.05):
    """The face to follow: stay with the one we're on, otherwise the biggest."""
    big = [f for f in faces if f[2] >= min_w]
    if not big:
        return None
    if prev_x is not None:
        near = [f for f in big if abs(f[0] + f[2] / 2 - prev_x) < 0.14]
        if near:
            return max(near, key=lambda f: f[2] * f[3])
    return max(big, key=lambda f: f[2] * f[3])


def follow_camera(ts, xs, duration: float, fps: float = 4.0, dead: float = 0.045,
                  center_after: float = 2.5):
    """Smooth 'camera operator' path through raw face positions (normalised x centres).
    Holds still inside a dead zone, eases toward the face when it moves away, drifts back to
    the middle when nobody is found for a while."""
    from scipy.ndimage import median_filter, uniform_filter1d
    tt = np.arange(0, duration + 0.5, 1 / fps)
    ts = np.asarray(ts, float)
    xs = np.asarray(xs, float)
    if len(xs) >= 5:
        xs = median_filter(xs, size=3, mode="nearest")
    raw = np.interp(tt, ts, xs)
    gap = np.min(np.abs(tt[:, None] - ts[None, :]), axis=1)
    w = np.clip((gap - center_after) / 1.5, 0, 1)
    raw = raw * (1 - w) + 0.5 * w
    cam = float(raw[0])
    path = np.empty_like(raw)
    for i, r in enumerate(raw):
        d = r - cam
        if abs(d) > dead:
            cam += (d - math.copysign(dead, d)) * 0.38
        path[i] = cam
    path = uniform_filter1d(path, size=max(1, int(round(0.9 * fps))), mode="nearest")
    return tt, path


# ------------------------------------------------------------------ split-screen background
def list_files(folder: str | None, exts) -> list[str]:
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for root, _dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(exts):
                out.append(os.path.join(root, f))
        if len(out) > 500:
            break
    return sorted(out)


class BgSource:
    """The 'satisfying' video under the clip: one of the user's clips (looped, random start)
    or the built-in bouncing-ball-in-a-ring animation."""

    def __init__(self, mode: str, folder: str | None, w: int, h: int, fps: int, duration: float,
                 seed: int = 0, log=None):
        self.w, self.h, self.fps, self.duration = w, h, fps, duration
        self.log = log or (lambda m: None)
        self.rng = random.Random(seed)
        self.path = None
        self.proc = None
        self.next_i = 0
        self.last = None
        files = list_files(folder, VIDEO_EXT) if mode == "folder" else []
        if files:
            self.path = self.rng.choice(files)
            try:
                d = ff.probe(self.path).duration
            except Exception as e:
                self.log(f"background video unreadable: {e}")
                d = 0
            if d <= 1:
                self.path = None
            else:
                self.offset = self.rng.uniform(0, max(0.0, d - duration - 1)) if d > duration + 2 else 0.0
        if self.path is None:
            self._sim(seed)

    @property
    def name(self) -> str:
        return os.path.basename(self.path) if self.path else "built-in bouncing ball"

    # ---- user video
    def _open(self, t: float):
        self.close()
        vf = (f"fps={self.fps},scale={self.w}:{self.h}:force_original_aspect_ratio=increase,"
              f"crop={self.w}:{self.h}")
        args = [ff.tool("ffmpeg"), "-v", "error", "-stream_loop", "-1", "-ss", f"{self.offset + t:.3f}",
                "-i", self.path, "-an", "-sn", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        self.proc = ff.popen(args, stdout=ff.subprocess.PIPE, stderr=ff.subprocess.DEVNULL)
        self.next_i = int(round(t * self.fps))

    def _read(self):
        fb = self.w * self.h * 3
        buf = self.proc.stdout.read(fb) if self.proc else b""
        if len(buf) < fb:
            return None
        self.next_i += 1
        return np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)

    def frame(self, t: float) -> np.ndarray:
        t = max(0.0, t)
        if self.path is None:
            return self._draw(t)
        i = int(round(t * self.fps))
        if self.last is not None and i == self.next_i - 1:
            return self.last
        if self.proc is None or i != self.next_i:
            self._open(t)
        fr = self._read()
        if fr is None:
            self._open(t)
            fr = self._read()
        if fr is None:
            return self._fallback(t)
        self.last = fr
        return fr

    def _fallback(self, t):
        if not hasattr(self, "pos"):
            self._sim(1)
        return self._draw(t)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def close(self):
        if self.proc is not None:
            try:
                self.proc.stdout.close()
            except Exception:
                pass
            try:
                self.proc.kill()
                self.proc.wait(timeout=2)
            except Exception:
                pass
            self.proc = None

    # ---- built-in: ball bouncing inside a ring, growing on every bounce
    def _sim(self, seed: int):
        w, h = self.w, self.h
        r = np.random.default_rng(seed + 11)
        self.cx, self.cy = w / 2, h / 2
        self.R = 0.43 * min(w, h)
        n = int((self.duration + 1) * self.fps) + 2
        sub = 8
        dt = 1 / (self.fps * sub)
        p = np.array([self.cx + r.uniform(-60, 60), self.cy - self.R * 0.4])
        v = np.array([r.uniform(-420, 420), r.uniform(-80, 80)])
        rad = 16.0
        g = 1500.0
        bounces = 0
        pos, rads, hues, hits = [], [], [], []
        hue = r.random()
        for i in range(n):
            hit = False
            for _ in range(sub):
                v[1] += g * dt
                p += v * dt
                d = p - (self.cx, self.cy)
                dist = float(np.hypot(*d))
                if dist + rad >= self.R:
                    nrm = d / max(dist, 1e-6)
                    v = v - 2 * np.dot(v, nrm) * nrm
                    sp = float(np.hypot(*v))
                    sp = min(2300.0, max(900.0, sp * 1.01))
                    v = v / max(np.hypot(*v), 1e-6) * sp
                    # a little sideways kick keeps it chaotic
                    v += np.array([-nrm[1], nrm[0]]) * r.uniform(-60, 60)
                    p = np.array([self.cx, self.cy]) + nrm * (self.R - rad - 1)
                    bounces += 1
                    rad += 2.4
                    hue = (hue + 0.045) % 1.0
                    hit = True
                    if rad > self.R * 0.62:
                        rad = 16.0
            pos.append(p.copy())
            rads.append(rad)
            hues.append(hue)
            hits.append(hit)
        self.pos = np.array(pos)
        self.rads = np.array(rads)
        self.hues = np.array(hues)
        self.hits = np.array(hits)
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        top, bot = np.array([34, 12, 18], np.float32), np.array([60, 18, 8], np.float32)   # BGR
        self.bg = np.repeat((top * (1 - yy) + bot * yy)[:, None, :], w, axis=1).reshape(h, w, 3).astype(np.uint8)

    @staticmethod
    def _bgr(hue, s=0.85, v=1.0):
        r, g, b = colorsys.hsv_to_rgb(hue, s, v)
        return int(b * 255), int(g * 255), int(r * 255)

    def _draw(self, t: float) -> np.ndarray:
        i = min(len(self.pos) - 1, int(t * self.fps))
        out = self.bg.copy()
        ring = self._bgr(self.hues[i], 0.7, 1.0)
        flash = any(self.hits[max(0, i - 2):i + 1])
        c = (int(self.cx), int(self.cy))
        cv2.circle(out, c, int(self.R + 10), tuple(int(x * 0.35) for x in ring), 18, cv2.LINE_AA)
        cv2.circle(out, c, int(self.R), ring, 7 if not flash else 11, cv2.LINE_AA)
        for j in range(max(0, i - 40), i, 2):         # rainbow ghost rings
            a = (j - (i - 40)) / 40
            col = self._bgr((self.hues[j] + 0.25 * (1 - a)) % 1.0, 0.9, 0.25 + 0.75 * a)
            cv2.circle(out, (int(self.pos[j][0]), int(self.pos[j][1])), int(self.rads[j]), col, 2, cv2.LINE_AA)
        x, y, rad = int(self.pos[i][0]), int(self.pos[i][1]), int(self.rads[i])
        cv2.circle(out, (x, y), rad, self._bgr(self.hues[i], 0.75, 1.0), -1, cv2.LINE_AA)
        cv2.circle(out, (x - rad // 3, y - rad // 3), max(2, rad // 3), (255, 255, 255), -1, cv2.LINE_AA)
        return out


# ------------------------------------------------------------------ memes
MEME_BUILTIN = {
    "fail": ("BRUH", "💀", "bruh"), "shock": ("NO WAY", "😱", "shock"), "laugh": ("LMAO", "😂", "vineboom"),
    "win": ("W", "🏆", "rizz"), "rage": ("BRO IS MAD", "😡", "core"), "money": ("CASH", "💰", "cash"),
    "scare": ("NOPE", "😨", "shock"), "hype": ("SHEESH", "🔥", "boom"),
}
MEME_KEYS = {
    "laugh": ("laugh", "lol", "lmao", "funny", "haha", "dead", "skull", "joke"),
    "fail": ("fail", "bruh", "oof", "sad", "cry", "violin", "l_", "_l."),
    "shock": ("shock", "wow", "omg", "wtf", "what", "surprise", "huh"),
    "win": ("win", "rizz", "aura", "sigma", "gigachad", "chad", "cool", "w_", "_w."),
    "rage": ("rage", "angry", "mad", "scream"),
    "money": ("money", "cash", "rich", "dollar"),
    "scare": ("scare", "scary", "horror", "jump"),
    "hype": ("hype", "fire", "lets", "sheesh", "goat"),
}
_meme_cache: dict = {}


def _sprite_from_pil(im: Image.Image) -> Sprite:
    return Sprite.from_pil(im.convert("RGBA"))


def builtin_sticker(kind: str, px: int) -> Sprite:
    """Emoji + a tilted white label, like a sticker."""
    key = ("b", kind, px)
    if key in _meme_cache:
        return _meme_cache[key]
    text, emo, _snd = MEME_BUILTIN.get(kind, MEME_BUILTIN["shock"])
    e = emoji_image(emo, int(px * 0.62))
    f = font("anton", int(px * 0.24))
    tw = int(f.getlength(text)) + int(px * 0.16)
    th = int(px * 0.34)
    W = max(tw, e.width if e else 0) + 40
    H = (e.height if e else 0) + th + 40
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if e is not None:
        im.alpha_composite(e, ((W - e.width) // 2, 10))
    lab = Image.new("RGBA", (tw + 24, th + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(lab)
    d.rounded_rectangle([12, 12, tw + 12, th + 12], radius=int(th * 0.28), fill=(255, 255, 255, 255),
                        outline=(20, 20, 20, 255), width=max(3, px // 90))
    d.text((12 + tw / 2, 12 + th / 2), text, font=f, fill=(15, 15, 15, 255), anchor="mm")
    lab = lab.rotate(-5, resample=Image.BICUBIC, expand=True)
    im.alpha_composite(lab, ((W - lab.width) // 2, H - lab.height))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(im.getchannel("A").point(lambda a: int(a * 0.45)).filter(ImageFilter.GaussianBlur(8)))
    out = Image.new("RGBA", (W + 12, H + 12), (0, 0, 0, 0))
    out.alpha_composite(sh, (10, 12))
    out.alpha_composite(im, (0, 0))
    spr = _sprite_from_pil(out)
    _meme_cache[key] = spr
    return spr


def load_sticker(path: str, px: int, max_frames: int = 60):
    """Image or animated GIF -> ([Sprite...], seconds per frame). Fits inside px x px."""
    key = ("f", path, px)
    if key in _meme_cache:
        return _meme_cache[key]
    frames, dur = [], 0.1
    try:
        im = Image.open(path)
        n = getattr(im, "n_frames", 1)
        dur = max(0.03, (im.info.get("duration", 100) or 100) / 1000)
        step = max(1, int(math.ceil(n / max_frames)))
        for i in range(0, n, step):
            im.seek(i)
            fr = im.convert("RGBA")
            s = px / max(fr.width, fr.height)
            fr = fr.resize((max(1, int(fr.width * s)), max(1, int(fr.height * s))), Image.LANCZOS)
            if fr.getchannel("A").getextrema()[0] == 255:      # no transparency: white border, sticker-like
                b = max(4, px // 60)
                bg = Image.new("RGBA", (fr.width + 2 * b, fr.height + 2 * b), (255, 255, 255, 255))
                bg.alpha_composite(fr, (b, b))
                fr = bg
            frames.append(_sprite_from_pil(fr))
        dur *= step
    except Exception:
        frames = []
    res = (frames, dur)
    _meme_cache[key] = res
    return res


def load_sound(path: str, max_s: float = 4.0):
    """Any audio file -> mono float32 at 48 kHz (None if unreadable)."""
    key = ("s", path)
    if key in _meme_cache:
        return _meme_cache[key]
    a = None
    try:
        p = ff.run([ff.tool("ffmpeg"), "-v", "error", "-i", path, "-t", f"{max_s:.2f}", "-vn",
                    "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], timeout=30)
        if p.returncode == 0 and p.stdout:
            a = np.frombuffer(p.stdout, np.float32).copy()
            m = float(np.max(np.abs(a))) if len(a) else 0
            if m > 0:
                a *= 0.9 / m
            n = len(a)
            fade = min(n, 2400)
            if fade:
                a[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    except Exception:
        a = None
    _meme_cache[key] = a
    return a


def _match(files, kind, rng):
    keys = MEME_KEYS.get(kind, ())
    hit = [f for f in files if any(k in os.path.basename(f).lower() for k in keys)]
    pool = hit or files
    return rng.choice(pool) if pool else None


def pick_meme(mode: str, folder: str | None, kind: str, seed: int):
    """-> (image path or None, sound path or None). None image = use a built-in sticker."""
    if mode != "folder":
        return None, None
    rng = random.Random(seed)
    return _match(list_files(folder, IMAGE_EXT), kind, rng), _match(list_files(folder, SOUND_EXT), kind, rng)


# ------------------------------------------------------------------ follow pop-up
def _pill(text: str, px: int, top, bot, txt_col=(255, 255, 255, 255), icon: str | None = None) -> Image.Image:
    f = font("montserrat-black", px)
    tw = int(f.getlength(text))
    ih = int(px * 1.15)
    icon_im = emoji_image(icon, ih) if icon else None
    pad = int(px * 0.7)
    gap = int(px * 0.35) if icon_im is not None else 0
    w = tw + 2 * pad + (icon_im.width + gap if icon_im is not None else 0)
    h = int(px * 1.9)
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for x in range(w):
        a = x / max(1, w - 1)
        gd.line([(x, 0), (x, h)], fill=tuple(int(top[i] + (bot[i] - top[i]) * a) for i in range(3)) + (255,))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=255)
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pill.paste(grad, (0, 0), mask)
    gloss = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).rounded_rectangle([4, 3, w - 5, h // 2], radius=h // 2, fill=(255, 255, 255, 46))
    gm = Image.new("L", (w, h), 0)
    gm.paste(gloss.getchannel("A"), (0, 0), mask)
    gloss.putalpha(gm)
    pill.alpha_composite(gloss)
    d = ImageDraw.Draw(pill)
    x = pad
    if icon_im is not None:
        pill.alpha_composite(icon_im, (x, (h - icon_im.height) // 2))
        x += icon_im.width + gap
    d.text((x + tw / 2, h / 2), text, font=f, fill=txt_col, anchor="mm")
    out = Image.new("RGBA", (w + 24, h + 28), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 150), (12, 20), mask)
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
    out.alpha_composite(pill, (12, 10))
    return out


def follow_sprites(text: str, k: float = 1.0):
    """(FOLLOW button, FOLLOWING button, tapping hand) sprites."""
    key = ("follow", text, k)
    if key in _meme_cache:
        return _meme_cache[key]
    px = int(60 * k)
    a = _pill(text.upper(), px, (255, 45, 85), (255, 122, 0), icon="🔔")
    b = _pill("FOLLOWING", px, (70, 70, 78), (110, 110, 120), icon="✅")
    hand = emoji_image("👆", int(140 * k))
    res = (_sprite_from_pil(a), _sprite_from_pil(b), _sprite_from_pil(hand) if hand is not None else None)
    _meme_cache[key] = res
    return res


# ------------------------------------------------------------------ ready-to-post caption text
STOP = set("""a an the and or but so to of in on at for with from by is are was were be been being it its
this that these those i you he she we they me him her us them my your his our their what which who whom
just like really very got get gets going gonna wanna gotta yeah yes no not dont don't im i'm youre you're
thats that's its it's there here then than too also oh okay ok well right know think thing things one
can could would should will shall have has had do does did done make made say said see look come came
go went because about into over out up down off now all any some more most other only own same such
when where why how again still even ever much many lot lots way back guys chat need want people time
bro dude man little actually literally something nothing everything everyone someone stuff today maybe
sure alright wait lets let's gonna yall y'all okay huh wow""".split())

KIND_TAGS = {
    "laugh": ["#funny", "#comedy", "#lol"], "fail": ["#fail", "#fails", "#bruh"],
    "shock": ["#omg", "#shocking", "#unexpected"], "win": ["#win", "#clutch", "#aura"],
    "rage": ["#rage", "#angry", "#streamer"], "money": ["#money", "#rich", "#cash"],
    "scare": ["#scary", "#jumpscare", "#horror"], "hype": ["#hype", "#insane", "#crazy"],
}
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]+")


def clean_title(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("*", "")).strip()


def spoken_text(t: str) -> str:
    """Title -> something a narrator can read: no emojis / asterisks, sentence case."""
    t = _EMOJI_RE.sub("", clean_title(t)).strip(" .!?")
    if not t:
        return ""
    t = t.lower()
    t = re.sub(r"\bi\b", "I", t)
    return t[0].upper() + t[1:] + ("..." if len(t) < 40 else ".")


def keywords(words, n: int = 3) -> list[str]:
    c = Counter()
    for w in words:
        x = norm_word(getattr(w, "text", w)).replace("'", "")
        if len(x) > 3 and x.isalpha() and x not in STOP and not is_filler(x):
            c[x] += 1
    return [w for w, _ in c.most_common(n)]


def post_text(clip, brand: str = "", streamer: str = "") -> str:
    """Title, description and hashtags for one short."""
    title = clean_title(clip.title) or "You won't believe this"
    words = [w for w in (clip.words or []) if clip.start <= w.start <= clip.end]
    quote = ""
    segs = [s for s in (clip.segments or []) if s.end > clip.start and s.start < clip.end and s.text.strip()]
    if segs:
        best = min(segs, key=lambda s: abs((s.start + s.end) / 2 - clip.peak))
        quote = best.text.strip()
    elif words:
        near = [w.text for w in words if abs(w.start - clip.peak) < 4]
        quote = " ".join(near).strip()
    if len(quote) > 140:
        quote = quote[:137].rsplit(" ", 1)[0] + "…"
    tags = ["#shorts", "#viral", "#fyp"] + KIND_TAGS.get(clip.kind, ["#crazy"])
    tags += ["#" + k for k in keywords(words) if "#" + k not in tags]
    for name in (streamer, brand):
        tag = re.sub(r"[^\w]", "", (name or "").lstrip("@"))
        if tag and "#" + tag.lower() not in [t.lower() for t in tags]:
            tags.append("#" + tag)
    lines = [title]
    if quote:
        lines += ["", f"“{quote}”"]
    lines += ["", "Follow for more 🔥" if not brand else f"Follow {brand} for more 🔥", "", " ".join(tags[:12])]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ platform safe zones (1080 x 1920)
SAFE_ZONES = {
    "tiktok": [(0, 0, 1080, 140, "top bar"), (900, 700, 1080, 1580, "buttons"), (0, 1540, 1080, 1920, "caption & sound")],
    "youtube": [(0, 0, 1080, 120, "top bar"), (930, 880, 1080, 1680, "buttons"), (0, 1620, 1080, 1920, "title & channel")],
    "reels": [(0, 0, 1080, 130, "top bar"), (940, 1000, 1080, 1700, "buttons"), (0, 1560, 1080, 1920, "caption & audio")],
}
SAFE_NAMES = {"off": "Off", "tiktok": "TikTok", "youtube": "YouTube Shorts", "reels": "Instagram / Facebook Reels"}


def draw_safe_zone(img: np.ndarray, platform: str) -> np.ndarray:
    """Red tint where the app's buttons and text cover the video (preview only)."""
    zones = SAFE_ZONES.get(platform)
    if not zones:
        return img
    h, w = img.shape[:2]
    sx, sy = w / 1080, h / 1920
    out = img.copy()
    over = img.copy()
    for x0, y0, x1, y1, _ in zones:
        cv2.rectangle(over, (int(x0 * sx), int(y0 * sy)), (int(x1 * sx), int(y1 * sy)), (40, 40, 230), -1)
    out = cv2.addWeighted(over, 0.32, out, 0.68, 0)
    for x0, y0, x1, y1, label in zones:
        p0, p1 = (int(x0 * sx), int(y0 * sy)), (int(x1 * sx) - 1, int(y1 * sy) - 1)
        cv2.rectangle(out, p0, p1, (60, 60, 255), max(1, int(3 * sx)), cv2.LINE_AA)
        fs = 0.9 * sx
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, max(1, int(2 * sx)))
        tx = min(max(p0[0] + 6, (p0[0] + p1[0] - tw) // 2), w - tw - 4)
        ty = (p0[1] + p1[1] + th) // 2
        if p1[0] - p0[0] < tw + 8:     # narrow column: write it vertically-ish (short label)
            label = label[:7]
            tx = p0[0] + 4
        cv2.putText(out, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), max(1, int(2 * sx)),
                    cv2.LINE_AA)
    return out
