"""Export everything for one analysed video (used by the app and by batch mode)."""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass

from . import analyze, compile as comp, download, extras
from .model import RenderSettings
from .render import ClipRenderer, safe_name


@dataclass
class ExportOptions:
    shorts: bool = True          # each moment as its own 9:16 short
    top5: bool = False           # Top-N countdown video
    top5_n: int = 5
    top5_header: str = ""
    top5_len: str = "medium"     # short | medium | long  (seconds per moment)
    reel: bool = False           # 16:9 highlight reel
    post_text: bool = True       # title + description + hashtags (.txt) next to each short


def export_all(an, clips, settings: RenderSettings, out_dir: str, tx=None, opts: ExportOptions | None = None,
               progress=None, status=None, cancel=None, log=None, clip_done=None) -> list[str]:
    """clips: [(index, Clip)] already filtered to the ticked ones. Returns written files."""
    opts = opts or ExportOptions()
    progress = progress or (lambda f: None)
    status = status or (lambda s: None)
    log = log or (lambda s: None)
    os.makedirs(out_dir, exist_ok=True)
    clips = [(i, copy.deepcopy(c)) for i, c in clips]
    jobs = (len(clips) if opts.shorts else 0) + (2 if opts.top5 else 0) + (2 if opts.reel else 0)
    jobs = max(1, jobs)
    done = 0.0
    outs: list[str] = []
    posts: list[tuple[str, str]] = []
    s = copy.deepcopy(settings)

    def sub(w):
        return lambda f, d=done: progress(min(1.0, (d + f * w) / jobs))

    if s.captions and tx is not None:
        for n, (i, c) in enumerate(clips):
            if cancel is not None and cancel.is_set():
                raise analyze.Cancelled()
            status(f"Listening to the words… ({n + 1}/{len(clips)})")
            try:
                analyze.ensure_words(c, an.info.path, tx, cancel)
            except analyze.Cancelled:
                raise
            except Exception as e:
                log(f"ensure_words failed: {e!r}")

    if opts.shorts:
        for n, (i, c) in enumerate(clips):
            if cancel is not None and cancel.is_set():
                raise analyze.Cancelled()
            status(f"Short {n + 1}/{len(clips)}: editing & exporting…")
            r = ClipRenderer(an.info, c, copy.deepcopy(s), an.layout, an.db, log=log)
            name = f"{i + 1:02d}_{safe_name(c.title)}"
            path = os.path.join(out_dir, name + ".mp4")
            r.render(path, progress=sub(1.0), cancel=cancel)
            outs.append(path)
            if opts.post_text:
                try:
                    txt = extras.post_text(c, s.brand_text)
                    with open(os.path.join(out_dir, name + ".txt"), "w", encoding="utf-8") as f:
                        f.write(txt)
                    posts.append((name, txt))
                except Exception as e:
                    log(f"caption text failed: {e!r}")
            if s.covers:
                try:
                    cov = r.cover(os.path.join(out_dir, name + "_cover.jpg"))
                    if cov:
                        outs.append(cov)
                except Exception as e:
                    log(f"cover failed: {e!r}")
            if clip_done:
                clip_done(i, path)
            done += 1

    if opts.top5 and clips:
        status(f"Making the Top {min(opts.top5_n, len(clips))} countdown…")
        path = os.path.join(out_dir, f"TOP{min(opts.top5_n, len(clips))}_countdown.mp4")
        comp.countdown(an, [c for _, c in clips], s, path, header=opts.top5_header, n=opts.top5_n,
                       seg_length=opts.top5_len, progress=sub(2.0), cancel=cancel, log=log,
                       cover_path=path[:-4] + "_cover.jpg" if s.covers else None)
        outs.append(path)
        done += 2

    if opts.reel and clips:
        status("Making the 16:9 highlight reel…")
        path = os.path.join(out_dir, "highlight_reel_16x9.mp4")
        comp.highlight_reel(an, [c for _, c in clips], s, path, progress=sub(2.0), cancel=cancel, log=log,
                            cover_path=path[:-4] + "_thumbnail.jpg" if s.covers else None)
        outs.append(path)
        done += 2
    if len(posts) > 1:     # every caption in one file, easy to copy from your phone
        try:
            with open(os.path.join(out_dir, "ALL_CAPTIONS.txt"), "w", encoding="utf-8") as f:
                for name, txt in posts:
                    f.write(f"===== {name} =====\n{txt}\n")
        except Exception as e:
            log(f"caption list failed: {e!r}")
    progress(1.0)
    return outs


def shorts_dir(video_path: str) -> str:
    return os.path.join(os.path.dirname(video_path),
                        os.path.splitext(os.path.basename(video_path))[0] + "_shorts")


def process_one(item: str, settings: RenderSettings, opts: ExportOptions, n_clips: int, length: str,
                tx=None, quality: str = "1080", download_dir: str | None = None, use_chat: bool = True,
                progress=None, status=None, cancel=None, log=None) -> dict:
    """Batch step: (download) -> find moments -> export. item = file path or link."""
    progress = progress or (lambda f: None)
    status = status or (lambda s: None)
    path, chat_path = item, None
    if download.looks_like_url(item):
        res = download.download(item, download_dir, quality, progress=lambda f: progress(0.25 * f),
                                status=status, cancel=cancel, log=log, want_chat=use_chat)
        path, chat_path = res["path"], res["chat"]
    an = analyze.Analyzer(path, n_clips, length, tx, progress=lambda f: progress(0.25 + 0.35 * f),
                          status=status, cancel=cancel, log=log, chat_path=chat_path,
                          use_chat=use_chat).run()
    out_dir = shorts_dir(path)
    clips = [(i, c) for i, c in enumerate(an.clips)]
    outs = export_all(an, clips, settings, out_dir, tx, opts, progress=lambda f: progress(0.6 + 0.4 * f),
                      status=status, cancel=cancel, log=log) if clips else []
    return {"video": path, "out_dir": out_dir, "files": outs, "clips": len(an.clips), "notes": an.notes}
