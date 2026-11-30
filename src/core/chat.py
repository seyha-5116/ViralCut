"""Live-chat replays (Twitch / YouTube) as a 'hype' signal.

When chat suddenly floods with KEKW, W, POG, 💀, "CLIP IT"... that's usually a viral moment.
Supported files:
  - ViralCut's own  <video>.chat.json   [[seconds, "message"], ...]
  - TwitchDownloader JSON (comments[].content_offset_seconds / message.body)
  - yt-dlp YouTube live chat  *.live_chat.json  (one JSON object per line)
  - plain text lines like  "[1:02:03] name: message"  or  "01:02:03 message"
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d

CHAT_DELAY = 4.0   # viewers react a few seconds after the moment happens

HYPE_TOKENS = {
    # laughs
    "kekw": 2.0, "kekl": 2.0, "lul": 1.5, "lulw": 1.8, "omegalul": 2.5, "lmao": 1.8, "lmfao": 2.0,
    "icant": 2.0, "pepelaugh": 1.8, "😂": 1.5, "🤣": 1.8, "💀": 2.0, "dead": 1.2, "haha": 1.2,
    "hahaha": 1.5, "lol": 1.0, "xd": 1.0,
    # hype / wins
    "pog": 1.8, "pogchamp": 2.0, "poggers": 2.0, "pogu": 2.0, "w": 1.2, "ww": 1.5, "www": 1.8,
    "letsgo": 2.0, "gg": 1.2, "ez": 1.0, "clutch": 2.0, "insane": 1.8, "goated": 1.5, "🔥": 1.5,
    "clap": 1.0, "hype": 1.2,
    # shock / fails
    "wtf": 2.0, "omg": 1.8, "holy": 1.6, "noway": 2.2, "what": 0.8, "???": 1.5, "monkas": 1.6,
    "monkaw": 1.8, "😱": 1.8, "l": 0.8, "rip": 1.2, "f": 1.0, "sadge": 1.0, "nooo": 1.5,
    # clip requests
    "clip": 3.0, "clipit": 3.5, "!clip": 3.5, "clipthat": 3.5,
}

KIND_TOKENS = {
    "laugh": ("kekw", "kekl", "lul", "lulw", "omegalul", "lmao", "lmfao", "icant", "pepelaugh",
              "😂", "🤣", "💀", "haha", "hahaha", "lol", "xd"),
    "win": ("pog", "pogchamp", "poggers", "pogu", "w", "ww", "www", "letsgo", "gg", "ez", "clutch",
            "🔥", "goated"),
    "fail": ("l", "rip", "f", "sadge", "nooo"),
    "scare": ("monkas", "monkaw", "😱"),
    "shock": ("wtf", "omg", "holy", "noway", "what", "???"),
}


# ------------------------------------------------------------------ loading
def sidecar(video_path: str) -> str | None:
    base = os.path.splitext(video_path)[0]
    for p in (base + ".chat.json", base + ".live_chat.json", base + ".chat.txt"):
        if os.path.isfile(p):
            return p
    return None


def save(msgs, path: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([[round(t, 2), m] for t, m in msgs], f, ensure_ascii=False)
    return path


def _ts(s: str) -> float | None:
    try:
        parts = [float(p) for p in s.split(":")]
    except ValueError:
        return None
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v


def load(path: str) -> list[tuple[float, str]]:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read()
    raw_s = raw.lstrip("﻿").strip()
    msgs: list[tuple[float, str]] = []
    if raw_s.startswith("[") or raw_s.startswith("{"):
        try:
            data = json.loads(raw_s)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, list):
            for it in data:
                if isinstance(it, (list, tuple)) and len(it) >= 2:
                    msgs.append((float(it[0]), str(it[1])))
            if msgs:
                return sorted(msgs)
        if isinstance(data, dict) and "comments" in data:   # TwitchDownloader
            for cm in data["comments"]:
                t = cm.get("content_offset_seconds")
                body = (cm.get("message") or {}).get("body") or ""
                if t is not None:
                    msgs.append((float(t), body))
            return sorted(msgs)
        # YouTube live chat: one JSON object per line
        for line in raw_s.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            m = _yt_message(obj)
            if m:
                msgs.append(m)
        if msgs:
            return sorted(msgs)
    pat = re.compile(r"^\s*\[?((?:\d+:)?\d{1,2}:\d{2}(?:\.\d+)?)\]?\s*(?:<?[^:>\]]{1,40}>?:)?\s*(.*)$")
    for line in raw.splitlines():
        m = pat.match(line)
        if m:
            t = _ts(m.group(1))
            if t is not None:
                msgs.append((t, m.group(2)))
    return sorted(msgs)


def _yt_message(obj) -> tuple[float, str] | None:
    try:
        rep = obj.get("replayChatItemAction") or obj
        off = float(rep.get("videoOffsetTimeMsec", 0)) / 1000.0
        for act in rep.get("actions", []):
            item = (act.get("addChatItemAction") or {}).get("item") or {}
            r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
            if not r:
                continue
            parts = []
            for run in (r.get("message") or {}).get("runs", []):
                if "text" in run:
                    parts.append(run["text"])
                elif "emoji" in run:
                    sc = run["emoji"].get("shortcuts") or []
                    parts.append(sc[0].strip(":") if sc else run["emoji"].get("emojiId", ""))
            return off, " ".join(parts)
    except Exception:
        return None
    return None


# ------------------------------------------------------------------ signal
def _tokens(msg: str) -> list[str]:
    low = msg.lower()
    toks = re.findall(r"[!\w']+|[^\w\s]", low)
    joined = re.sub(r"[\s']", "", low)
    extra = []
    for k in ("letsgo", "noway", "clipit", "clipthat"):
        if k in joined:
            extra.append(k)
    if "???" in low:
        extra.append("???")
    if re.search(r"\bno+o+\b", low):
        extra.append("nooo")
    return toks + extra


def message_weight(msg: str) -> float:
    w = 1.0
    for t in _tokens(msg):
        w += HYPE_TOKENS.get(t, 0.0)
    if len(msg) > 4 and msg.isupper():
        w += 0.6
    return min(w, 8.0)


def curve(msgs, duration: float, hop: float = 0.1, delay: float = CHAT_DELAY) -> np.ndarray:
    """Chat hype per hop, ~0..1.25, already shifted back by the chat delay."""
    n = max(1, int(duration / hop))
    sec = np.zeros(int(duration) + 2, np.float32)
    for t, m in msgs:
        i = int(t - delay)
        if 0 <= i < len(sec):
            sec[i] += message_weight(m)
    if sec.sum() <= 0:
        return np.zeros(n, np.float32)
    rate = uniform_filter1d(sec, size=4)
    base = median_filter(rate, size=121, mode="nearest")
    mad = median_filter(np.abs(rate - base), size=121, mode="nearest") * 1.4826
    z = np.clip((rate - base) / np.maximum(mad, 0.5 + 0.1 * base), 0, 8)
    z = uniform_filter1d(z, size=3)
    th = (np.arange(n) + 0.5) * hop
    out = np.interp(th, np.arange(len(z)) + 0.5, z)
    top = np.percentile(out, 99.7) if np.any(out > 0) else 1.0
    return np.clip(out / max(top, 1e-6), 0, 1.25).astype(np.float32)


def window_tokens(msgs, start: float, end: float, delay: float = CHAT_DELAY) -> dict[str, float]:
    """Kind scores ('laugh', 'win'...) from chat during [start, end]."""
    out = {k: 0.0 for k in KIND_TOKENS}
    for t, m in msgs:
        if start + delay <= t <= end + delay:
            toks = set(_tokens(m))
            for kind, words in KIND_TOKENS.items():
                if toks.intersection(words):
                    out[kind] += 1
    return out
