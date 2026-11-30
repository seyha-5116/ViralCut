"""Download a video (YouTube, Twitch, TikTok, Kick, X...) plus its chat replay, using yt-dlp."""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import string
import urllib.request

from . import chat, ff

QUALITIES = {"720": "720p", "1080": "1080p (recommended)", "best": "Best available"}
MIN_FREE_BYTES = 1024 ** 3


class DownloadError(RuntimeError):
    pass


def available() -> tuple[bool, str]:
    try:
        import yt_dlp  # noqa: F401
        return True, ""
    except Exception as e:
        return False, f"the downloader isn't installed ({type(e).__name__})"


def default_dir() -> str:
    home = os.path.expanduser("~")
    if os.name == "nt":
        drives = []
        for letter in string.ascii_uppercase:
            root = letter + ":" + os.sep
            if not os.path.isdir(root):
                continue
            try:
                if ctypes.windll.kernel32.GetDriveTypeW(root) != 3:
                    continue
                free = shutil.disk_usage(root).free
            except Exception:
                continue
            drives.append((free, root))
        for _, root in sorted(drives, reverse=True):
            out = os.path.join(root, "ViralCut downloads")
            try:
                os.makedirs(out, exist_ok=True)
                return out
            except OSError:
                continue
    for d in (os.path.join(home, "Videos"), os.path.join(home, "Downloads"), home):
        if os.path.isdir(d):
            out = os.path.join(d, "ViralCut downloads")
            os.makedirs(out, exist_ok=True)
            return out
    return home


def looks_like_url(s: str) -> bool:
    return bool(re.match(r"^\s*(https?://|www\.)\S+$", s or ""))


def download(url: str, out_dir: str | None = None, quality: str = "1080", progress=None,
             status=None, cancel=None, log=None, want_chat: bool = True) -> dict:
    """Returns {"path": video file, "chat": chat file or None, "title": str, "site": str}."""
    try:
        import yt_dlp
    except Exception as e:
        raise DownloadError("The downloader isn't available in this build.") from e
    progress = progress or (lambda f: None)
    status = status or (lambda s: None)
    log = log or (lambda s: None)
    out_dir = out_dir or default_dir()
    os.makedirs(out_dir, exist_ok=True)
    try:
        if shutil.disk_usage(out_dir).free < MIN_FREE_BYTES:
            raise DownloadError(f"Not enough free space in {out_dir}. "
                                "Choose a download folder on a drive with at least 1 GB free.")
    except OSError:
        pass
    url = url.strip()
    if url.startswith("www."):
        url = "https://" + url

    h = "" if quality == "best" else f"[height<={quality}]"
    fmt = f"bv*{h}[vcodec^=avc1]+ba[ext=m4a]/bv*{h}+ba/b{h}/bv*+ba/b"

    class _Logger:
        def debug(self, m):
            if not m.startswith("[debug]"):
                log(m)

        def info(self, m):
            log(m)

        def warning(self, m):
            log("WARN " + m)

        def error(self, m):
            log("ERR " + m)

    def hook(d):
        if cancel is not None and cancel.is_set():
            raise yt_dlp.utils.DownloadCancelled("cancelled")
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            got = d.get("downloaded_bytes") or 0
            if tot:
                progress(min(0.99, got / tot))
            sp = d.get("speed") or 0
            eta = d.get("eta")
            msg = f"Downloading… {got / 1e6:.0f} MB"
            if tot:
                msg += f" of {tot / 1e6:.0f} MB"
            if sp:
                msg += f"  ({sp / 1e6:.1f} MB/s"
                msg += f", {int(eta) // 60}:{int(eta) % 60:02d} left)" if eta else ")"
            status(msg)
        elif d.get("status") == "finished":
            status("Finishing the download…")

    opts = {
        "format": fmt,
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(out_dir, "%(title).70B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "logger": _Logger(),
        "progress_hooks": [hook],
        "concurrent_fragment_downloads": 4,
        "retries": 5,
        "fragment_retries": 10,
    }
    try:
        opts["ffmpeg_location"] = os.path.dirname(ff.tool("ffmpeg"))
    except FileNotFoundError:
        pass
    if want_chat:
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = ["live_chat"]

    status("Reading the link…")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info is None:
                raise DownloadError("Nothing to download at that link.")
            if info.get("_type") == "playlist" and info.get("entries"):
                info = next(e for e in info["entries"] if e)
            path = None
            for rd in info.get("requested_downloads") or []:
                path = rd.get("filepath") or path
            if not path:
                path = ydl.prepare_filename(info)
                if not os.path.isfile(path):
                    base = os.path.splitext(path)[0]
                    for ext in (".mp4", ".mkv", ".webm"):
                        if os.path.isfile(base + ext):
                            path = base + ext
                            break
    except DownloadError:
        raise
    except Exception as e:
        if cancel is not None and cancel.is_set():
            raise
        msg = str(e)
        msg = re.sub(r"\x1b\[[0-9;]*m", "", msg)
        raise DownloadError(f"Couldn't download that link:\n{msg[-400:]}") from e
    if not path or not os.path.isfile(path):
        raise DownloadError("The download finished but the video file wasn't found.")
    progress(1.0)

    chat_path = None
    site = (info.get("extractor_key") or info.get("extractor") or "").lower()
    if want_chat:
        try:
            yt_chat = (info.get("requested_subtitles") or {}).get("live_chat", {}).get("filepath")
            if yt_chat and os.path.isfile(yt_chat):
                msgs = chat.load(yt_chat)
                if msgs:
                    chat_path = chat.save(msgs, os.path.splitext(path)[0] + ".chat.json")
            elif "twitch" in site and info.get("id"):
                status("Downloading Twitch chat…")
                msgs = twitch_chat(str(info["id"]).lstrip("v"), info.get("duration") or 0,
                                   progress=progress, cancel=cancel, log=log)
                if msgs:
                    chat_path = chat.save(msgs, os.path.splitext(path)[0] + ".chat.json")
        except Exception as e:
            log(f"chat download failed: {e!r}")
    return {"path": path, "chat": chat_path, "title": info.get("title") or "", "site": site}


# ------------------------------------------------------------------ Twitch chat replay
_GQL = "https://gql.twitch.tv/gql"
_CLIENT_IDS = ("kd1unb4b3q4t58fwlpcbzcbnm76a8fp", "kimne78kx3ncx6brgo4mv6wki5h1ko")
_HASH = "b70a3591ff0f4e0313d126c6a1502d79a1c02baebb288227c582044aa76adf6a"


def _gql(payload, client_id):
    req = urllib.request.Request(_GQL, data=json.dumps(payload).encode(),
                                 headers={"Client-Id": client_id, "Content-Type": "application/json",
                                          "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def twitch_chat(video_id: str, duration: float = 0, progress=None, cancel=None, log=None,
                max_pages: int = 20000) -> list[tuple[float, str]]:
    """Chat replay of a Twitch VOD as [(seconds, text)]."""
    log = log or (lambda s: None)
    msgs: list[tuple[float, str]] = []
    cursor = None
    client = _CLIENT_IDS[0]
    for _ in range(max_pages):
        if cancel is not None and cancel.is_set():
            break
        variables = {"videoID": video_id}
        if cursor:
            variables["cursor"] = cursor
        else:
            variables["contentOffsetSeconds"] = 0
        payload = [{"operationName": "VideoCommentsByOffsetOrCursor", "variables": variables,
                    "extensions": {"persistedQuery": {"version": 1, "sha256Hash": _HASH}}}]
        node = None
        for cid in ([client] if cursor else _CLIENT_IDS):
            try:
                data = _gql(payload, cid)
            except Exception as e:
                log(f"twitch chat request failed ({cid[:4]}): {e!r}")
                continue
            node = data[0] if isinstance(data, list) else data
            if node.get("errors"):
                log(f"twitch chat error ({cid[:4]}): {node['errors']}")
                node = None
                continue
            client = cid
            break
        if node is None:
            break
        comments = (((node.get("data") or {}).get("video") or {}).get("comments") or {})
        edges = comments.get("edges") or []
        for e in edges:
            n = e.get("node") or {}
            t = n.get("contentOffsetSeconds")
            frags = (n.get("message") or {}).get("fragments") or []
            text = "".join(f.get("text", "") for f in frags)
            if t is not None:
                msgs.append((float(t), text))
        if progress and duration and msgs:
            progress(min(0.99, msgs[-1][0] / duration))
        if not (comments.get("pageInfo") or {}).get("hasNextPage") or not edges:
            break
        cursor = edges[-1].get("cursor")
        if not cursor:
            break
    return msgs
