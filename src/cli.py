"""Command line: python cli.py video.mp4 [--count 5] [--length medium] [--layout auto]"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import analyze, render, transcribe  # noqa: E402
from core.model import RenderSettings  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="ViralCut: find viral moments and export 9:16 shorts")
    ap.add_argument("video")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--length", default="medium", choices=list(analyze.LENGTHS))
    ap.add_argument("--layout", default="auto", choices=["auto", "split", "fill", "fit"])
    ap.add_argument("--style", default="beast", choices=list(render.CAPTION_STYLES))
    ap.add_argument("--speech", default="balanced", help="fast | balanced | best | off")
    ap.add_argument("--language", default=None)
    ap.add_argument("--fake-words", default=None, help="(testing) json [[start,end,text],...]")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--fps", type=int, default=30)
    a = ap.parse_args(argv)

    if a.fake_words:
        tx = transcribe.FakeTranscriber(json.load(open(a.fake_words)))
    elif a.speech == "off":
        tx = None
    else:
        tx = transcribe.Transcriber(a.speech, a.language, status=print, log=print)
    t0 = time.time()
    an = analyze.Analyzer(a.video, a.count, a.length, tx, status=print, log=print).run()
    print(f"analysis {time.time() - t0:.1f}s  layout={an.layout.mode} {an.layout.reason} speech={an.speech}")
    for n in an.notes:
        print("note:", n)
    for i, c in enumerate(an.clips, 1):
        print(f"#{i} score={c.score} {c.start:.1f}-{c.end:.1f} ({c.length:.1f}s) peak={c.peak:.1f} "
              f"kind={c.kind} hits={c.hits} title={c.title!r} words={len(c.words)}")
    if a.no_render:
        return an
    out = a.out or os.path.splitext(a.video)[0] + "_viral"
    os.makedirs(out, exist_ok=True)
    st = RenderSettings(layout=a.layout, caption_style=a.style, fps=a.fps)
    for i, c in enumerate(an.clips, 1):
        t1 = time.time()
        r = render.ClipRenderer(an.info, c, st, an.layout, an.db, log=print)
        p = os.path.join(out, f"{i:02d}_{render.safe_name(c.title)}.mp4")
        r.render(p)
        print(f"rendered {p} in {time.time() - t1:.1f}s ({r.duration:.1f}s, mode={r.mode}, keep={len(r.keep)})")
    return an


if __name__ == "__main__":
    main()
