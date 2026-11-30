"""Speech-to-text with faster-whisper (optional - the app works without it)."""
from __future__ import annotations

import os
import sys
import threading

from . import ff, style
from .model import Segment, Word

MODELS = {"fast": "base", "balanced": "small", "best": "medium"}
MODEL_SIZES_MB = {"base": 145, "small": 470, "medium": 1500}
FILLER_PROMPT = "Umm, so, uh, I was like, hmm... uh, okay, um, let me think."


def models_dir() -> str:
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "ViralCut", "models")
    os.makedirs(d, exist_ok=True)
    return d


class Transcriber:
    def __init__(self, quality: str = "balanced", language: str | None = None,
                 translate: bool = False, status=None, log=None):
        self.model_name = MODELS.get(quality, quality if quality in MODEL_SIZES_MB else "small")
        self.language = language or None           # None = auto-detect once, then keep it
        self.translate = translate
        self.status = status or (lambda s: None)
        self.log = log or (lambda s: None)
        self._model = None
        self._device = None
        self._lock = threading.Lock()
        self._why = None
        self.fillers = False      # transcribe "um" / "uh" too (for the filler-word remover)

    # ---------------------------------------------------------------- setup
    def available(self) -> tuple[bool, str]:
        if self._why is not None:
            return (self._why == "", self._why)
        try:
            import faster_whisper  # noqa: F401
            self._why = ""
        except Exception as e:  # not installed / failed to load
            self._why = f"the speech package isn't installed ({type(e).__name__})"
        return (self._why == "", self._why)

    def _load(self):
        if self._model is not None:
            return self._model
        from faster_whisper import WhisperModel
        mb = MODEL_SIZES_MB.get(self.model_name, 300)
        here = models_dir()
        first = not any(self.model_name in n for n in os.listdir(here))
        if first:
            self.status(f"Downloading the speech model (first time only, ~{mb} MB)…")
        else:
            self.status("Loading the speech model…")
        tries = []
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                tries.append(("cuda", "float16"))
        except Exception:
            pass
        tries.append(("cpu", "int8"))
        last = None
        for dev, ct in tries:
            try:
                threads = max(1, (os.cpu_count() or 4) - 1)
                self._model = WhisperModel(self.model_name, device=dev, compute_type=ct,
                                           download_root=here, cpu_threads=threads)
                self._device = dev
                self.log(f"whisper {self.model_name} on {dev}/{ct}")
                return self._model
            except Exception as e:
                last = e
                self.log(f"whisper load {dev} failed: {e!r}")
        raise RuntimeError(f"couldn't load the speech model: {last}")

    # ---------------------------------------------------------------- work
    def transcribe(self, path: str, start: float, end: float, cancel=None, progress=None):
        """Words and segments (source-video times) for path[start:end]."""
        with self._lock:
            model = self._load()
            audio = ff.read_audio(path, start, end - start, rate=16000, channels=1)
            if len(audio) < 1600:
                return [], []
            try:
                return self._run(model, audio, start, end, cancel, progress)
            except Exception as e:
                if self._device == "cuda":  # missing CUDA libraries etc. -> CPU
                    self.log(f"cuda transcribe failed, using cpu: {e!r}")
                    from faster_whisper import WhisperModel
                    self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                               download_root=models_dir())
                    self._device = "cpu"
                    return self._run(self._model, audio, start, end, cancel, progress)
                raise

    def _run(self, model, audio, start, end, cancel, progress):
        kw = {}
        if self.fillers and not self.translate and self.language in (None, "en"):
            kw["initial_prompt"] = FILLER_PROMPT     # makes Whisper write down "um" / "uh" so they can be cut
        segs_iter, info = model.transcribe(
            audio, language=self.language, task="translate" if self.translate else "transcribe",
            word_timestamps=True, beam_size=1 if self.model_name == "base" else 3,
            condition_on_previous_text=False, vad_filter=False,
            no_speech_threshold=0.6, **kw)
        if self.language is None and getattr(info, "language", None):
            if getattr(info, "language_probability", 0) > 0.6:
                self.language = info.language  # keep one language for the whole video
        words: list[Word] = []
        segs: list[Segment] = []
        total = max(0.1, end - start)
        for s in segs_iter:
            if cancel is not None and cancel.is_set():
                break
            txt = (s.text or "").strip()
            low = txt.lower()
            if any(h in low for h in style.HALLUCINATIONS) and len(low) < 60:
                continue
            if getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -0.9:
                continue
            seg_words = []
            for w in (s.words or []):
                t = (w.word or "").strip()
                if not t or (w.probability is not None and w.probability < 0.15):
                    continue
                ws, we = start + float(w.start), start + float(w.end)
                if we <= ws:
                    we = ws + 0.12
                seg_words.append(Word(round(ws, 3), round(we, 3), t, float(w.probability or 1)))
            if seg_words:
                words.extend(seg_words)
                segs.append(Segment(seg_words[0].start, seg_words[-1].end, txt))
            if progress:
                progress(min(1.0, float(s.end) / total))
        return words, segs


class FakeTranscriber:
    """For testing: words come from a list [(start, end, text), ...] in source time."""

    def __init__(self, words):
        self.words = [Word(*w) for w in words]
        self.language = "en"

    def available(self):
        return True, ""

    def transcribe(self, path, start, end, cancel=None, progress=None):
        ws = [w for w in self.words if start <= w.start < end]
        segs, cur = [], []
        for w in ws:
            if cur and (w.start - cur[-1].end > 0.6 or cur[-1].text[-1:] in ".!?"):
                segs.append(Segment(cur[0].start, cur[-1].end, " ".join(x.text for x in cur)))
                cur = []
            cur.append(w)
        if cur:
            segs.append(Segment(cur[0].start, cur[-1].end, " ".join(x.text for x in cur)))
        return ws, segs
