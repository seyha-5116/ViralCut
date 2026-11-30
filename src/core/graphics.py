"""Text / emoji sprites (rendered with Pillow) and fast blending onto frames (OpenCV)."""
from __future__ import annotations

import glob
import os
import sys
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import ff, style

FONT_FILES = {
    "montserrat-black": "Montserrat-Black.ttf",
    "montserrat-xb": "Montserrat-ExtraBold.ttf",
    "montserrat-bold": "Montserrat-Bold.ttf",
    "anton": "Anton-Regular.ttf",
    "archivo": "ArchivoBlack-Regular.ttf",
}

# Fonts for writing systems our bundled fonts don't cover (Windows first, then Mac, then Linux).
SCRIPT_FONTS = {
    "khmer": ["KhmerUIb.ttf", "KhmerUI.ttf", "LeelUIsl.ttf", "LeelaUIb.ttf",
              "Khmer Sangam MN.ttf", "Khmer MN.ttc", "NotoSansKhmer-Bold.ttf",
              "NotoSansKhmer-Regular.ttf", "KhmerOS.ttf"],
    "thai": ["LeelaUIb.ttf", "leelawdb.ttf", "tahomabd.ttf", "Thonburi.ttc", "Ayuthaya.ttf",
             "NotoSansThai-Bold.ttf"],
    "hangul": ["malgunbd.ttf", "malgun.ttf", "AppleSDGothicNeo.ttc", "AppleGothic.ttf",
               "NotoSansCJK-Bold.ttc"],
    "kana": ["YuGothB.ttc", "meiryob.ttc", "msgothic.ttc", "ヒラギノ角ゴシック W6.ttc",
             "Hiragino Sans GB.ttc", "NotoSansCJK-Bold.ttc"],
    "han": ["msyhbd.ttc", "msyh.ttc", "simhei.ttf", "PingFang.ttc", "Hiragino Sans GB.ttc",
            "STHeiti Medium.ttc", "NotoSansCJK-Bold.ttc"],
    "arabic": ["segoeuib.ttf", "arialbd.ttf", "GeezaPro.ttc", "Arial Bold.ttf", "NotoSansArabic-Bold.ttf"],
    "indic": ["NirmalaB.ttf", "Nirmala.ttc", "Nirmala.ttf", "Kohinoor.ttc", "KohinoorDevanagari.ttc"],
    "other": ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "Arial Unicode.ttf",
              "DejaVuSans-Bold.ttf"],
}

EMOJI_SCALE = 1.22
_font_cache: dict = {}
_file_cache: dict = {}
_emoji_cache: dict = {}


def _font_dirs():
    d = []
    win = os.environ.get("WINDIR")
    if win:
        d.append(os.path.join(win, "Fonts"))
        local = os.environ.get("LOCALAPPDATA")
        if local:
            d.append(os.path.join(local, "Microsoft", "Windows", "Fonts"))
    if sys.platform == "darwin":
        d += ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
              os.path.expanduser("~/Library/Fonts")]
    d += ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts")]
    return d


def _find_font_file(name: str) -> str | None:
    if name in _file_cache:
        return _file_cache[name]
    found = None
    for d in _font_dirs():
        p = os.path.join(d, name)
        if os.path.isfile(p):
            found = p
            break
        hits = glob.glob(os.path.join(d, "**", name), recursive=True) if d.startswith("/usr") else []
        if hits:
            found = hits[0]
            break
    _file_cache[name] = found
    return found


def script_of(text: str) -> str:
    for ch in text:
        o = ord(ch)
        if o < 0x0250 or 0x1E00 <= o <= 0x1EFF or 0x0370 <= o <= 0x04FF or 0x2000 <= o <= 0x206F:
            continue  # Latin (incl. Vietnamese), Greek, Cyrillic, punctuation
        if 0x1780 <= o <= 0x17FF or 0x19E0 <= o <= 0x19FF:
            return "khmer"
        if 0x0E00 <= o <= 0x0EFF:
            return "thai"
        if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            return "hangul"
        if 0x3040 <= o <= 0x30FF:
            return "kana"
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            return "han"
        if 0x0590 <= o <= 0x06FF:
            return "arabic"
        if 0x0900 <= o <= 0x0DFF:
            return "indic"
        if unicodedata.category(ch).startswith("L"):
            return "other"
    return "latin"


def font(name: str, size: int, text: str = "") -> ImageFont.FreeTypeFont:
    scr = script_of(text) if text else "latin"
    key = (name, size, scr)
    if key in _font_cache:
        return _font_cache[key]
    f = None
    if scr != "latin":
        for fn in SCRIPT_FONTS.get(scr, []) + SCRIPT_FONTS["other"]:
            p = _find_font_file(fn)
            if p:
                try:
                    f = ImageFont.truetype(p, size)
                    break
                except OSError:
                    pass
    if f is None and name and os.path.isfile(name):  # a font file the user picked
        try:
            f = ImageFont.truetype(name, size)
        except OSError:
            f = None
    if f is None:
        f = ImageFont.truetype(ff.asset("fonts", FONT_FILES.get(name, FONT_FILES["montserrat-black"])), size)
    _font_cache[key] = f
    return f


def emoji_image(e: str, px: int) -> Image.Image | None:
    key = (style.emoji_key(e), px)
    if key in _emoji_cache:
        return _emoji_cache[key]
    im = None
    p = ff.asset("emoji", style.emoji_key(e) + ".png")
    if os.path.isfile(p):
        im = Image.open(p).convert("RGBA")
    else:  # any other emoji: try the system colour emoji font
        for fn in ("seguiemj.ttf", "Apple Color Emoji.ttc", "NotoColorEmoji.ttf"):
            fp = _find_font_file(fn)
            if not fp:
                continue
            try:
                size = 109 if "Noto" in fn else 160 if "Apple" in fn else 96
                ef = ImageFont.truetype(fp, size)
                c = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
                ImageDraw.Draw(c).text((size // 3, size // 3), e, font=ef, embedded_color=True)
                bb = c.getbbox()
                if bb:
                    im = c.crop(bb)
                    break
            except Exception:
                pass
    if im is not None:
        w, h = im.size
        s = px / max(w, h)
        im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    _emoji_cache[key] = im
    return im


# ------------------------------------------------------------------ sprites
class Sprite:
    """Premultiplied BGR (float32 0..255) + alpha (float32 0..1)."""
    __slots__ = ("bgr", "a", "w", "h")

    def __init__(self, rgba: np.ndarray):
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        bgr = rgba[..., 2::-1].astype(np.float32) * a
        self.bgr = np.ascontiguousarray(bgr)
        self.a = np.ascontiguousarray(a)
        self.h, self.w = rgba.shape[:2]

    @classmethod
    def from_pil(cls, im: Image.Image) -> "Sprite":
        return cls(np.asarray(im.convert("RGBA")))

    def transformed(self, scale: float, angle: float) -> "Sprite":
        if abs(scale - 1.0) < 1e-3 and abs(angle) < 0.05:
            return self
        scale = max(scale, 0.01)
        cx, cy = self.w / 2, self.h / 2
        M = cv2.getRotationMatrix2D((cx, cy), angle, scale)
        cos, sin = abs(M[0, 0]), abs(M[0, 1])
        nw = int(self.w * cos + self.h * sin) + 2
        nh = int(self.w * sin + self.h * cos) + 2
        M[0, 2] += nw / 2 - cx
        M[1, 2] += nh / 2 - cy
        out = Sprite.__new__(Sprite)
        out.bgr = cv2.warpAffine(self.bgr, M, (nw, nh), flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        a = cv2.warpAffine(self.a, M, (nw, nh), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        out.a = a[..., None] if a.ndim == 2 else a
        out.h, out.w = nh, nw
        return out


def skewed(spr: "Sprite", k: float = -0.2) -> "Sprite":
    """Slant a sprite (fake italics): k < 0 leans the text to the right."""
    extra = int(abs(k) * spr.h) + 2
    tx = abs(k) * spr.h if k < 0 else 0.0
    M = np.array([[1, k, tx], [0, 1, 0]], np.float32)
    nw = spr.w + extra
    out = Sprite.__new__(Sprite)
    out.bgr = cv2.warpAffine(spr.bgr, M, (nw, spr.h), flags=cv2.INTER_LINEAR, borderValue=0)
    a = cv2.warpAffine(spr.a, M, (nw, spr.h), flags=cv2.INTER_LINEAR, borderValue=0)
    out.a = a[..., None] if a.ndim == 2 else a
    out.h, out.w = spr.h, nw
    return out


def blend(dst: np.ndarray, spr: Sprite, cx: float, cy: float, alpha: float = 1.0) -> None:
    """Draw sprite centred at (cx, cy) onto dst (uint8 BGR) in place."""
    if alpha <= 0.003:
        return
    H, W = dst.shape[:2]
    x0, y0 = int(round(cx - spr.w / 2)), int(round(cy - spr.h / 2))
    x1, y1 = x0 + spr.w, y0 + spr.h
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(W, x1), min(H, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sw, sh = dx1 - dx0, dy1 - dy0
    s_bgr = spr.bgr[sy0:sy0 + sh, sx0:sx0 + sw]
    s_a = spr.a[sy0:sy0 + sh, sx0:sx0 + sw]
    roi = dst[dy0:dy1, dx0:dx1].astype(np.float32)
    if alpha < 0.999:
        roi = roi * (1.0 - s_a * alpha) + s_bgr * alpha
    else:
        roi = roi * (1.0 - s_a) + s_bgr
    np.clip(roi, 0, 255, out=roi)
    dst[dy0:dy1, dx0:dx1] = roi.astype(np.uint8)


# ------------------------------------------------------------------ rich text
def _runs_from_marked(text: str, base, hi):
    """'NOBODY SAW *THIS* COMING 😱' -> [(word, colour, is_emoji)] tokens."""
    toks = []
    for piece, is_emo in style.split_emojis(text):
        if is_emo:
            toks.append((piece, None, True))
            continue
        for w in piece.split():
            col = base
            if w.startswith("*") or w.endswith("*") or "*" in w:
                col = hi
                w = w.replace("*", "")
            if w:
                toks.append((w, col, False))
    return toks


def render_tokens(tokens, font_name: str, size: int, max_width: int, stroke: int,
                  shadow: bool = True, box_index: int | None = None, box_color=None,
                  max_lines: int = 3, line_gap: float = 0.08,
                  scale_index: int | None = None, scale_amt: float = 1.0,
                  one_line_min: float = 0.0, glow: float = 0.0) -> Sprite:
    """tokens: [(text, rgb, is_emoji)] -> centred multi-line sprite with outline + shadow.
    one_line_min > 0: shrink the text (down to that fraction) to keep it on one line first."""
    if one_line_min > 0 and len(tokens) > 1:
        s0 = size
        while size > s0 * one_line_min:
            if len(_layout(tokens, font_name, size, max_width, stroke, scale_index, scale_amt)) == 1:
                break
            size = int(size * 0.94)
        if len(_layout(tokens, font_name, size, max_width, stroke, scale_index, scale_amt)) > 1:
            size = s0
    while True:
        lines = _layout(tokens, font_name, size, max_width, stroke, scale_index, scale_amt)
        if len(lines) <= max_lines or size <= 30:
            if all(lw <= max_width for lw, _ in lines) or size <= 30:
                break
        size = int(size * 0.9)
    asc, desc = font(font_name, size).getmetrics()
    line_h = int((asc + desc) * (1 + line_gap))
    pad = stroke + (int(size * 0.12) if shadow else 0) + 12 + (int(size * 0.32) if glow > 0 else 0)
    W = max(lw for lw, _ in lines) + 2 * pad
    H = line_h * len(lines) + 2 * pad
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow_l = Image.new("L", (W, H), 0) if shadow else None
    sd = ImageDraw.Draw(shadow_l) if shadow else None
    stroke_l = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    std = ImageDraw.Draw(stroke_l)
    fill_l = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fill_l)
    boxes = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(boxes)
    glow_l = Image.new("RGBA", (W, H), (0, 0, 0, 0)) if glow > 0 else None
    gd = ImageDraw.Draw(glow_l) if glow_l is not None else None
    emojis = []
    for li, (lw, items) in enumerate(lines):
        x = pad + (W - 2 * pad - lw) / 2
        ybase = pad + li * line_h
        for (txt, col, is_emo, w_px, fsize, idx) in items:
            f = font(font_name, fsize, txt)
            fasc, fdesc = f.getmetrics()
            yoff = ybase + (asc - fasc)  # align baselines
            if col is None and not is_emo:   # not revealed yet (typewriter): keep the space
                x += w_px + _space(font_name, size)
                continue
            if is_emo and col == "hidden":
                x += w_px + _space(font_name, size)
                continue
            if is_emo:
                px = int(fsize * EMOJI_SCALE)
                cap = f.getbbox("H")  # (l, top, r, bottom) relative to the draw origin
                cap_mid = yoff + (cap[1] + cap[3]) / 2
                emojis.append((txt, int(x), int(cap_mid - px / 2), px))
            else:
                if box_index is not None and idx == box_index and box_color is not None:
                    bx0 = x - fsize * 0.18
                    bx1 = x + w_px + fsize * 0.18
                    by0 = ybase + (asc + desc) * 0.06
                    by1 = ybase + (asc + desc) * 0.98
                    bd.rounded_rectangle([bx0, by0, bx1, by1], radius=int(fsize * 0.22),
                                         fill=tuple(box_color) + (255,))
                std.text((x, yoff), txt, font=f, fill=(0, 0, 0, 255), stroke_width=stroke,
                         stroke_fill=(0, 0, 0, 255))
                fd.text((x, yoff), txt, font=f, fill=tuple(col) + (255,))
                if gd is not None and tuple(col) != (255, 255, 255):
                    gw = max(2, int(fsize * 0.09))
                    gd.text((x, yoff), txt, font=f, fill=tuple(col) + (255,), stroke_width=gw,
                            stroke_fill=tuple(col) + (255,))
                if sd is not None:
                    sd.text((x, yoff), txt, font=f, fill=255, stroke_width=stroke, stroke_fill=255)
            x += w_px + _space(font_name, size)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if shadow_l is not None:
        off = max(3, int(size * 0.07))
        sh = shadow_l.filter(ImageFilter.GaussianBlur(max(2, size * 0.06)))
        sh_rgba = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh_rgba.putalpha(sh.point(lambda v: int(v * 0.75)))
        out = _shift(sh_rgba, off // 2, off)
    if glow_l is not None:
        g = glow_l.filter(ImageFilter.GaussianBlur(max(3, size * 0.2)))
        r_, g_, b_, a_ = g.split()
        a_ = a_.point(lambda v: min(255, int(v * 1.9 * glow)))
        g = Image.merge("RGBA", (r_, g_, b_, a_))
        out = Image.alpha_composite(out, g)
        g2 = glow_l.filter(ImageFilter.GaussianBlur(max(2, size * 0.07)))
        r_, g_, b_, a_ = g2.split()
        g2 = Image.merge("RGBA", (r_, g_, b_, a_.point(lambda v: int(v * 0.7 * glow))))
        out = Image.alpha_composite(out, g2)
    if box_index is not None:
        out = Image.alpha_composite(out, boxes)
    out = Image.alpha_composite(out, stroke_l)
    out = Image.alpha_composite(out, fill_l)
    for e, ex, ey, px in emojis:
        im = emoji_image(e, px)
        if im is not None:
            out.alpha_composite(im, (ex, max(0, ey)))
    return Sprite.from_pil(out)


def _shift(im: Image.Image, dx: int, dy: int) -> Image.Image:
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im, (dx, dy))
    return out


def _space(font_name, size):
    return int(font(font_name, size).getlength(" ") * 1.15)


def _layout(tokens, font_name, size, max_width, stroke, scale_index, scale_amt):
    items = []
    for i, (txt, col, is_emo) in enumerate(tokens):
        fsize = int(size * (scale_amt if i == scale_index else 1.0))
        if is_emo:
            w = int(fsize * EMOJI_SCALE)
        else:
            w = int(font(font_name, fsize, txt).getlength(txt)) + stroke
        items.append((txt, col, is_emo, w, fsize, i))
    lines, cur, cur_w = [], [], 0
    sp = _space(font_name, size)
    for it in items:
        add = it[3] + (sp if cur else 0)
        if cur and cur_w + add > max_width and not it[2]:  # an emoji never starts a new line
            lines.append((cur_w, cur))
            cur, cur_w = [], 0
            add = it[3]
        cur.append(it)
        cur_w += add
    if cur:
        lines.append((cur_w, cur))
    # avoid a lonely last word on 2+ line titles
    if len(lines) >= 2 and len(lines[-1][1]) == 1 and len(lines[-2][1]) >= 3:
        moved = lines[-2][1][-1]
        a = lines[-2][1][:-1]
        b = [moved] + lines[-1][1]
        wa = sum(x[3] for x in a) + sp * (len(a) - 1)
        wb = sum(x[3] for x in b) + sp * (len(b) - 1)
        if wb <= max_width:
            lines[-2] = (wa, a)
            lines[-1] = (wb, b)
    return lines


def marked_tokens(text: str, base=(255, 255, 255), hi=(255, 230, 0)):
    return _runs_from_marked(text, base, hi)
