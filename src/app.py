"""ViralCut - drop a stream, a long video or a link, get MrBeast-style vertical shorts of its best moments."""
from __future__ import annotations

import copy
import ctypes
import datetime
import json
import os
import queue
import sys
import tempfile
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# windowed exe: no console, so give libraries that print (progress bars) somewhere to write
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings, QThread, QTimer, QUrl, Qt, Signal  # noqa: E402
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QIcon, QImage,  # noqa: E402
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QColorDialog,  # noqa: E402
                               QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QGraphicsDropShadowEffect,
                               QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

try:  # in-app video playback
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    HAVE_MM = True
except Exception:  # pragma: no cover
    HAVE_MM = False
try:
    from PySide6.QtMultimedia import QSoundEffect
except Exception:  # pragma: no cover
    QSoundEffect = None

if HAVE_MM:
    class ClickVideo(QVideoWidget):
        """Video area that pauses / plays when clicked."""
        clicked = Signal()

        def mousePressEvent(self, e):
            self.clicked.emit()

from core import __version__, analyze, chat, download, extras, ff, i18n, music, pipeline, render, style, transcribe, tts
from core.i18n import T  # noqa: E402
from core import sfx as sfx_mod  # noqa: E402
from core.model import Clip, RenderSettings  # noqa: E402

APP = "ViralCut"
VIDEO_EXT = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts", ".m4v", ".wmv", ".mpg", ".mpeg")
SWEARS = ("fuck", "shit", "bitch", "damn", "ass", "dick", "pussy", "cunt", "bastard", "motherfucker",
          "fucking", "fucked", "bullshit", "nigga", "whore", "slut", "piss", "cock")


def data_dir() -> str:
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    d = os.path.join(base, APP)
    os.makedirs(d, exist_ok=True)
    return d


def log(msg: str) -> None:
    try:
        with open(os.path.join(data_dir(), "viralcut.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass


def fmt_time(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    if h >= 1:
        return f"{int(h)}:{int(m):02d}:{s:04.1f}"
    return f"{int(m)}:{s:04.1f}"


def parse_time(s: str) -> float | None:
    try:
        parts = [float(p) for p in s.strip().replace(",", ".").split(":")]
    except ValueError:
        return None
    if not parts or len(parts) > 3 or any(p < 0 for p in parts):
        return None
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v


def censor(text: str) -> str:
    out = []
    for w in text.split():
        core_w = w.strip(".,!?;:\"'").lower()
        if core_w in SWEARS and len(core_w) > 1:
            i = w.lower().find(core_w)
            w = w[:i + 1] + "*" * (len(core_w) - 1) + w[i + len(core_w):]
        out.append(w)
    return " ".join(out)


# ======================================================================= theme
THEMES = {
    "dark": dict(bg="#090c13", panel="#10151f", panel2="#151b28", border="#20283a", text="#eef2fa",
                 muted="#8a94ab", input="#0c111b", accent1="#7c5cff", accent2="#ff4d8d", gold1="#ffe066",
                 gold2="#ffb020", sel="#2b2a55", hover="#1b2233", track="#232b3f", tab_sel="#1e2539",
                 tl_bg="#0c111b", grid="#1a2132", tl_text="#5b6680", preview="#04060b", bezel="#1d2333",
                 shadow=(0, 0, 0, 120), ok="#33d17a", root_bg="#090c13", popup="#10151f"),
    "light": dict(bg="#eef0f6", panel="#ffffff", panel2="#f6f7fb", border="#e1e4ee", text="#141826",
                  muted="#6a7189", input="#f4f5fa", accent1="#6b4dff", accent2="#ff3d7f", gold1="#ffd84a",
                  gold2="#ffa11a", sel="#e7e2ff", hover="#eceff7", track="#dfe3ee", tab_sel="#ffffff",
                  tl_bg="#f6f7fb", grid="#e6e9f2", tl_text="#8a90a5", preview="#0b0e16", bezel="#d5d9e6",
                  shadow=(40, 50, 90, 45), ok="#1e9e57", root_bg="#eef0f6", popup="#ffffff"),
    # Vice-City-at-sunset look: deep purple night, hot pink -> orange sunset gradients, mint accents
    "vice": dict(bg="#140a26", panel="rgba(30, 14, 58, 0.88)", panel2="rgba(48, 22, 86, 0.85)",
                 border="#4a2a78", text="#fff4fb", muted="#c4a9e3", input="rgba(20, 9, 42, 0.92)",
                 accent1="#ff2e88", accent2="#ff8c42", gold1="#ffd166", gold2="#ff5e7e", sel="#56206e",
                 hover="rgba(70, 30, 110, 0.9)", track="#3d2466", tab_sel="rgba(74, 34, 118, 0.95)",
                 tl_bg="#1a0c34", grid="#2f1a52", tl_text="#a88cd0", preview="#07030e", bezel="#2c1552",
                 shadow=(255, 46, 136, 80), ok="#2dffd2", popup="#1f0e3b",
                 root_bg="qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #10072a, stop:0.5 #260b45, "
                         "stop:0.8 #4a1146, stop:1 #7a2a3c)"),
}
THEME_ICONS = {"dark": "🌙", "light": "☀️", "vice": "🌴"}
THEME_NAMES = {"dark": "Dark", "light": "Light", "vice": "Vice Sunset"}
ACCENT = THEMES["dark"]["accent1"]
YELLOW = "#ffd400"


def build_stylesheet(p: dict) -> str:
    g = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['accent1']}, stop:1 {p['accent2']})"
    gold = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['gold1']}, stop:1 {p['gold2']})"
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", ".AppleSystemUIFont", "Inter", "Helvetica Neue", Arial,
     "Khmer UI", "Leelawadee UI", "Khmer Sangam MN", "Noto Sans Khmer"; }}
QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 13px; }}
QWidget#root {{ background: {p['root_bg']}; }}
QTabWidget, QTabWidget > QStackedWidget, QStackedWidget#tabs_stack {{ background: transparent; }}
QAbstractScrollArea > QWidget#qt_scrollarea_viewport {{ background: transparent; }}
QMenu {{ background: {p['popup']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 7px; background: transparent; }}
QMenu::item:selected {{ background: {p['sel']}; }}
QPushButton::menu-indicator {{ image: none; width: 0px; }}
QFrame#card, QWidget#card {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 16px; }}
QFrame#phone {{ background: {p['bezel']}; border-radius: 30px; }}
QLabel {{ background: transparent; }}
QLabel#h1 {{ font-size: 21px; font-weight: 800; }}
QLabel#h2 {{ font-size: 11px; font-weight: 800; color: {p['muted']}; letter-spacing: 1.2px; }}
QLabel#muted {{ color: {p['muted']}; }}
QLabel#logo {{ background: {g}; color: white; border-radius: 12px; font-size: 20px; font-weight: 900; }}
QLabel#pill {{ background: {p['panel2']}; border: 1px solid {p['border']}; border-radius: 11px;
              padding: 3px 10px; color: {p['muted']}; font-size: 12px; font-weight: 600; }}
QLabel#vpill {{ background: {g}; color: white; border-radius: 9px; padding: 2px 8px; font-size: 11px; font-weight: 800; }}
QPushButton {{ background: {p['panel2']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 8px 14px;
              font-weight: 600; }}
QPushButton:hover {{ background: {p['hover']}; border-color: {p['accent1']}; }}
QPushButton:pressed {{ background: {p['sel']}; }}
QPushButton:disabled {{ color: {p['muted']}; background: {p['panel2']}; border-color: {p['border']}; }}
QPushButton#primary {{ background: {g}; border: none; color: white; font-weight: 800; padding: 9px 18px; }}
QPushButton#primary:hover {{ background: {p['accent2']}; }}
QPushButton#primary:disabled {{ background: {p['track']}; color: {p['muted']}; }}
QPushButton#export {{ background: {gold}; border: none; color: #17120a; font-weight: 900; padding: 10px 24px;
                     font-size: 14px; letter-spacing: 0.5px; }}
QPushButton#export:hover {{ background: {p['gold1']}; }}
QPushButton#export:disabled {{ background: {p['track']}; color: {p['muted']}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid {p['border']}; border-radius: 12px;
                    padding: 6px 10px; font-size: 15px; }}
QPushButton#ghost:hover {{ background: {p['hover']}; }}
QComboBox, QSpinBox, QLineEdit {{ background: {p['input']}; border: 1px solid {p['border']}; border-radius: 9px;
                                 padding: 5px 9px; min-height: 22px; selection-background-color: {p['accent1']}; }}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {p['accent1']}; }}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border: 1px solid {p['accent1']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p['popup']}; border: 1px solid {p['border']}; border-radius: 8px;
                              selection-background-color: {p['sel']}; selection-color: {p['text']}; padding: 4px; }}
QCheckBox {{ background: transparent; spacing: 9px; padding: 2px 0; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {p['border']};
                       background: {p['input']}; }}
QCheckBox::indicator:hover {{ border-color: {p['accent1']}; }}
QCheckBox::indicator:checked {{ background: {g}; border: none; }}
QTableWidget, QListWidget {{ background: {p['panel']}; alternate-background-color: {p['panel2']};
                             border: 1px solid {p['border']}; border-radius: 12px; gridline-color: transparent;
                             selection-background-color: {p['sel']}; selection-color: {p['text']}; }}
QTableWidget::item {{ padding: 6px; border: none; }}
QTableWidget::item:hover {{ background: {p['hover']}; }}
QHeaderView::section {{ background: {p['panel']}; color: {p['muted']}; border: none;
                        border-bottom: 1px solid {p['border']}; padding: 8px 6px; font-weight: 800; font-size: 11px; }}
QProgressBar {{ background: {p['track']}; border: none; border-radius: 6px; height: 10px; text-align: center; }}
QProgressBar::chunk {{ background: {g}; border-radius: 6px; }}
QSlider::groove:horizontal {{ height: 6px; background: {p['track']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {g}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; border: 3px solid {p['accent1']}; width: 12px; height: 12px;
                              margin: -6px 0; border-radius: 9px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['track']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['track']}; border-radius: 4px; min-width: 30px; }}
QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {p['muted']}; padding: 7px 9px; margin: 2px 1px;
               border-radius: 9px; font-weight: 700; font-size: 12px; }}
QTabBar::tab:hover {{ color: {p['text']}; background: {p['hover']}; }}
QTabBar::tab:selected {{ background: {p['tab_sel']}; color: {p['text']}; border: 1px solid {p['border']}; }}
QToolTip {{ background: {p['popup']}; color: {p['text']}; border: 1px solid {p['border']}; padding: 6px;
           border-radius: 8px; }}
QDialog {{ background: {p['root_bg']}; }}
"""


STYLE_SHEET = build_stylesheet(THEMES["dark"])


# ======================================================================= workers
class Worker(QThread):
    progress = Signal(float)
    status = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kw):
        super().__init__()
        self.fn, self.args, self.kw = fn, args, kw
        self.cancel = threading.Event()

    def run(self):
        try:
            res = self.fn(*self.args, progress=self.progress.emit, status=self.status.emit,
                          cancel=self.cancel, **self.kw)
            self.done.emit(res)
        except analyze.Cancelled:
            self.failed.emit("")
        except Exception as e:
            if self.cancel.is_set():
                self.failed.emit("")
                return
            log(f"{getattr(self.fn, '__name__', 'job')} error:\n" + traceback.format_exc())
            self.failed.emit(str(e) or type(e).__name__)


class ExportWorker(Worker):
    clip_done = Signal(int, str)


class BatchWorker(QThread):
    progress = Signal(float)
    status = Signal(str)
    item_status = Signal(int, str)
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, items, settings, opts, n, length, tx, quality, ddir, use_chat):
        super().__init__()
        self.items, self.s, self.opts = items, settings, opts
        self.n, self.length, self.tx = n, length, tx
        self.quality, self.ddir, self.use_chat = quality, ddir, use_chat
        self.cancel = threading.Event()

    def run(self):
        results = []
        total = len(self.items)
        for i, item in enumerate(self.items):
            if self.cancel.is_set():
                break
            self.item_status.emit(i, "⏳ working…")
            try:
                res = pipeline.process_one(
                    item, copy.deepcopy(self.s), self.opts, self.n, self.length, self.tx,
                    self.quality, self.ddir, self.use_chat,
                    progress=lambda f, i=i: self.progress.emit((i + f) / total),
                    status=lambda s, i=i: self.status.emit(f"[{i + 1}/{total}] {s}"),
                    cancel=self.cancel, log=log)
                results.append(res)
                self.item_status.emit(i, f"✔ {res['clips']} moments, {len(res['files'])} files")
            except analyze.Cancelled:
                self.item_status.emit(i, "cancelled")
                break
            except Exception as e:
                if self.cancel.is_set():
                    self.item_status.emit(i, "cancelled")
                    break
                log("batch error:\n" + traceback.format_exc())
                self.item_status.emit(i, f"✖ {str(e).splitlines()[0][:80] if str(e) else 'failed'}")
                results.append({"video": item, "error": str(e)})
        self.done.emit(results)


class PreviewWorker(QThread):
    ready = Signal(int, object, float, float)   # request id, QImage, t, duration

    def __init__(self):
        super().__init__()
        self.q: queue.Queue = queue.Queue()
        self._stop = False
        self.safe = "off"

    def request(self, rid, info, clip, settings, layout, db, t):
        self.q.put((rid, info, copy.deepcopy(clip), copy.deepcopy(settings), layout, db, t))

    def stop(self):
        self._stop = True
        self.q.put(None)

    def run(self):
        while not self._stop:
            job = self.q.get()
            while True:  # newest request wins
                try:
                    nxt = self.q.get_nowait()
                except queue.Empty:
                    break
                job = nxt
            if job is None or self._stop:
                break
            rid, info, clip, st, layout, db, t = job
            try:
                st.sfx = False
                r = render.ClipRenderer(info, clip, st, layout, db, log=log)
                r.prepare(reframe=False)
                img = r.preview(t)
                if img is None:
                    continue
                if self.safe and self.safe != "off" and not r.landscape:
                    img = extras.draw_safe_zone(img, self.safe)
                img = np.ascontiguousarray(img[::2, ::2])
                h, w = img.shape[:2]
                qimg = QImage(img.data, w, h, w * 3, QImage.Format.Format_BGR888).copy()
                tt = t if t is not None else min(r.duration - 0.05, r.peak + 0.35)
                self.ready.emit(rid, qimg, float(tt), float(r.duration))
            except Exception:
                log("preview error:\n" + traceback.format_exc())


def _quick_render(info, clip, settings, layout, db, path, tx=None, progress=None, status=None, cancel=None):
    if tx is not None and settings.captions and not clip.words:
        status("Listening to the words…")
        try:
            analyze.ensure_words(clip, info.path, tx, cancel)
        except analyze.Cancelled:
            raise
        except Exception as e:
            log(f"preview words failed: {e!r}")
    status("Rendering a quick preview…")
    r = render.ClipRenderer(info, clip, settings, layout, db, log=log)
    r.render(path, progress=progress, cancel=cancel, preview=True)
    return path


# ======================================================================= widgets
class Timeline(QWidget):
    clipClicked = Signal(int)
    addRequested = Signal(float)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.curve = None
        self.chat = None
        self.duration = 0.0
        self.clips: list[Clip] = []
        self.selected = -1
        self.pal = THEMES["dark"]
        self.setMouseTracking(True)
        self.setToolTip("Hype curve: higher = louder reactions / more action (green line = chat).\n"
                        "Click a box to select a clip. Double-click empty space to add your own clip.")

    def set_theme(self, pal):
        self.pal = pal
        self.update()

    def set_data(self, curve, duration, clips, chat_curve=None):
        self.curve, self.duration, self.clips, self.chat = curve, duration, clips, chat_curve
        self.update()

    def _x(self, t):
        return 10 + (self.width() - 20) * (t / max(1e-6, self.duration))

    def _t(self, x):
        return max(0.0, min(self.duration, (x - 10) / max(1, self.width() - 20) * self.duration))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(0, 0, -1, -1)
        pal = self.pal
        p.setPen(QPen(QColor(pal["border"])))
        p.setBrush(QColor(pal["tl_bg"]))
        p.drawRoundedRect(r, 14, 14)
        if self.curve is None or self.duration <= 0:
            p.setPen(QColor(pal["tl_text"]))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "The hype timeline appears here")
            p.end()
            return
        h = self.height()
        top, bottom = 22, h - 22
        step = 60.0
        for cand in (30, 60, 120, 300, 600, 900, 1800, 3600):
            if self.duration / cand <= 12:
                step = cand
                break
        f = QFont()
        f.setPointSize(8)
        p.setFont(f)
        t = 0.0
        while t <= self.duration:
            x = self._x(t)
            p.setPen(QPen(QColor(pal["grid"])))
            p.drawLine(int(x), top, int(x), bottom)
            p.setPen(QColor(pal["tl_text"]))
            p.drawText(int(x) + 3, h - 6, fmt_time(t)[:-2])
            t += step
        n = len(self.curve)
        path = QPainterPath()
        path.moveTo(self._x(0), bottom)
        vmax = max(1e-6, float(np.max(self.curve)))
        for i, v in enumerate(self.curve):
            x = self._x(self.duration * i / max(1, n - 1))
            y = bottom - (bottom - top) * min(1.0, float(v) / vmax)
            path.lineTo(x, y)
        path.lineTo(self._x(self.duration), bottom)
        path.closeSubpath()
        g = QLinearGradient(0, top, 0, bottom)
        a1, a2 = QColor(pal["accent2"]), QColor(pal["accent1"])
        a1.setAlpha(225)
        a2.setAlpha(150)
        a3 = QColor(pal["accent1"])
        a3.setAlpha(30)
        g.setColorAt(0, a1)
        g.setColorAt(0.55, a2)
        g.setColorAt(1, a3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(path)
        if self.chat is not None and len(self.chat):
            cp = QPainterPath()
            cm = max(1e-6, float(np.max(self.chat)))
            m = len(self.chat)
            for i, v in enumerate(self.chat):
                x = self._x(self.duration * i / max(1, m - 1))
                y = bottom - (bottom - top) * min(1.0, float(v) / cm)
                if i == 0:
                    cp.moveTo(x, y)
                else:
                    cp.lineTo(x, y)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(60, 255, 120, 200), 1.5))
            p.drawPath(cp)
        for i, c in enumerate(self.clips):
            x0, x1 = self._x(c.start), self._x(c.end)
            sel = i == self.selected
            col = QColor(pal["gold2"] if sel else pal["accent1"])
            col.setAlpha((80 if sel else 55) if c.enabled else 22)
            p.setBrush(col)
            p.setPen(QPen(QColor(pal["gold2"] if sel else pal["accent1"]), 2 if sel else 1))
            p.drawRoundedRect(int(x0), top - 14, max(4, int(x1 - x0)), bottom - top + 14, 4, 4)
            p.setPen(QColor(pal["text"]))
            fb = QFont()
            fb.setBold(True)
            fb.setPointSize(9)
            p.setFont(fb)
            p.drawText(int(x0) + 4, top - 2, f"{i + 1}")
        p.end()

    def _hit(self, x):
        t = self._t(x)
        for i, c in enumerate(self.clips):
            if c.start <= t <= c.end:
                return i
        return -1

    def mousePressEvent(self, e):
        if self.duration <= 0:
            return
        i = self._hit(e.position().x())
        if i >= 0:
            self.clipClicked.emit(i)

    def mouseDoubleClickEvent(self, e):
        if self.duration <= 0:
            return
        x = e.position().x()
        if self._hit(x) < 0:
            self.addRequested.emit(self._t(x))

    def mouseMoveEvent(self, e):
        if self.duration > 0:
            self.setToolTip(f"{fmt_time(self._t(e.position().x()))}  —  double-click to add a clip here")


class DropZone(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 10)
        outer.setSpacing(8)
        lay = QHBoxLayout()
        self.icon = QLabel("⬇")
        self.icon.setObjectName("logo")
        self.icon.setFixedSize(46, 46)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = QLabel("<span style='font-size:15px; font-weight:800'>Drop a stream VOD or any long video</span><br>"
                           "ViralCut finds the craziest moments and edits them into vertical shorts.")
        self.text.setWordWrap(True)
        lay.addWidget(self.icon)
        lay.addWidget(self.text, 1)
        self.browse = QPushButton("Open video…")
        self.browse.setObjectName("primary")
        lay.addWidget(self.browse)
        outer.addLayout(lay)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("…or paste a YouTube / Twitch / TikTok / Kick link and press Download")
        row.addWidget(self.link, 1)
        self.dl = QPushButton("⬇ Download")
        row.addWidget(self.dl)
        outer.addLayout(row)

    def set_video(self, name, info_line):
        self.icon.setText(T("🎬"))
        self.text.setText(f"<span style='font-size:15px; font-weight:800'>{name}</span><br>{info_line}")


class FacecamCanvas(QLabel):
    def __init__(self, img, rect):
        super().__init__()
        self.base = img
        self.rect_n = rect
        self._drag = None
        self.setMinimumSize(640, 360)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._redraw()

    def _geom(self):
        pm = self.base
        s = min(self.width() / pm.width(), self.height() / pm.height())
        w, h = pm.width() * s, pm.height() * s
        return (self.width() - w) / 2, (self.height() - h) / 2, w, h

    def _redraw(self):
        if self.width() < 10:
            return
        ox, oy, w, h = self._geom()
        canvas = QPixmap(self.size())
        canvas.fill(QColor("#0b1220"))
        p = QPainter(canvas)
        p.drawPixmap(int(ox), int(oy), int(w), int(h), self.base)
        if self.rect_n:
            x, y, rw, rh = self.rect_n
            p.setPen(QPen(QColor(YELLOW), 3))
            p.setBrush(QColor(255, 212, 0, 50))
            p.drawRect(int(ox + x * w), int(oy + y * h), int(rw * w), int(rh * h))
            p.setPen(QColor("#ffffff"))
            p.drawText(int(ox + x * w) + 6, int(oy + y * h) + 18, "FACE CAM")
        p.end()
        self.setPixmap(canvas)

    def resizeEvent(self, e):
        self._redraw()

    def _norm(self, pos):
        ox, oy, w, h = self._geom()
        return (min(1, max(0, (pos.x() - ox) / w)), min(1, max(0, (pos.y() - oy) / h)))

    def mousePressEvent(self, e):
        self._drag = self._norm(e.position())

    def mouseMoveEvent(self, e):
        if self._drag:
            a, b = self._drag, self._norm(e.position())
            self.rect_n = (min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1]))
            self._redraw()

    def mouseReleaseEvent(self, e):
        self._drag = None
        if self.rect_n and (self.rect_n[2] < 0.03 or self.rect_n[3] < 0.03):
            self.rect_n = None
            self._redraw()


class TDialog(QDialog):
    """Dialog that shows itself in the app's current language."""

    def showEvent(self, e):
        try:
            i18n.apply(self)
        except Exception:
            pass
        super().showEvent(e)


class FacecamDialog(TDialog):
    def __init__(self, parent, img_bgr, rect):
        super().__init__(parent)
        self.setWindowTitle("Mark your face cam")
        self.resize(980, 640)
        self.result_rect = rect
        self.reset_auto = False
        lay = QVBoxLayout(self)
        tip = QLabel("Drag a box around your face cam. It goes on top of the short, the gameplay goes below.")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        rgb = np.ascontiguousarray(img_bgr)
        h, w = rgb.shape[:2]
        qimg = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_BGR888).copy()
        self.canvas = FacecamCanvas(QPixmap.fromImage(qimg), rect)
        lay.addWidget(self.canvas, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        auto = bb.addButton("Use auto-detect", QDialogButtonBox.ButtonRole.ResetRole)
        auto.clicked.connect(self._auto)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _auto(self):
        self.reset_auto = True
        self.result_rect = None
        self.accept()

    def _ok(self):
        self.result_rect = self.canvas.rect_n
        self.accept()


class CaptionDialog(TDialog):
    """Fix wrong words, delete lines, change emojis."""

    def __init__(self, parent, clip: Clip, caption_style: str, emojis: bool):
        super().__init__(parent)
        self.setWindowTitle("Edit captions")
        self.resize(760, 620)
        self.clip = clip
        self.reset = False
        self.lines = copy.deepcopy(clip.captions) if clip.captions is not None else \
            render.caption_lines(clip, caption_style, emojis)
        lay = QVBoxLayout(self)
        tip = QLabel("Double-click a line to fix the words or the emoji (paste any emoji, or leave it empty). "
                     "Times are in the original video.")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        lay.addWidget(tip)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Time", "Caption", "Emoji"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        b_del = QPushButton("Delete line")
        b_del.clicked.connect(self._delete)
        b_cen = QPushButton("Censor swear words")
        b_cen.clicked.connect(self._censor)
        b_rst = QPushButton("Reset to automatic")
        b_rst.clicked.connect(self._reset)
        for b in (b_del, b_cen, b_rst):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    def _fill(self):
        self.table.setRowCount(len(self.lines))
        for r, ln in enumerate(self.lines):
            t = QTableWidgetItem(fmt_time(ln["start"]))
            t.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(r, 0, t)
            self.table.setItem(r, 1, QTableWidgetItem(ln["text"]))
            self.table.setItem(r, 2, QTableWidgetItem(ln.get("emoji") or ""))

    def _read(self):
        for r, ln in enumerate(self.lines):
            it, ie = self.table.item(r, 1), self.table.item(r, 2)
            if it is not None:
                ln["text"] = it.text().strip()
            if ie is not None:
                ln["emoji"] = ie.text().strip()

    def _delete(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        self._read()
        del self.lines[rows[0].row()]
        self._fill()

    def _censor(self):
        self._read()
        for ln in self.lines:
            ln["text"] = censor(ln["text"])
        self._fill()

    def _reset(self):
        self.reset = True
        self.accept()

    def _ok(self):
        self._read()
        self.accept()


class StyleDialog(TDialog):
    """Fonts and colours for captions and titles."""

    def __init__(self, parent, custom: dict | None, caption_style: str):
        super().__init__(parent)
        self.setWindowTitle("Fonts & colours")
        self.resize(460, 520)
        base = render.CAPTION_STYLES.get(caption_style, render.CAPTION_STYLES["beast"])
        self.c = dict(custom or {})
        lay = QVBoxLayout(self)
        g = QGridLayout()
        r = 0

        def font_combo(key):
            cb = QComboBox()
            cb.addItem("Style default", "")
            for k, v in render.FONT_CHOICES.items():
                cb.addItem(v, k)
            cur = self.c.get(key) or ""
            if cur and cb.findData(cur) < 0:
                cb.addItem(os.path.basename(cur), cur)
            cb.addItem("Choose a font file…", "__file__")
            cb.setCurrentIndex(max(0, cb.findData(cur)))
            cb.currentIndexChanged.connect(lambda _i, cb=cb: self._maybe_file(cb))
            return cb

        g.addWidget(QLabel("Caption font"), r, 0)
        self.cb_font = font_combo("font")
        g.addWidget(self.cb_font, r, 1)
        r += 1
        g.addWidget(QLabel("Caption size %"), r, 0)
        self.sp_size = QSpinBox()
        self.sp_size.setRange(60, 160)
        self.sp_size.setValue(int(float(self.c.get("size_scale", 1.0)) * 100))
        g.addWidget(self.sp_size, r, 1)
        r += 1
        g.addWidget(QLabel("Outline thickness %"), r, 0)
        self.sp_stroke = QSpinBox()
        self.sp_stroke.setRange(0, 250)
        self.sp_stroke.setValue(int(float(self.c.get("stroke_scale", 1.0)) * 100))
        g.addWidget(self.sp_stroke, r, 1)
        r += 1
        self.ck_upper = QCheckBox("CAPITAL LETTERS")
        self.ck_upper.setChecked(bool(self.c.get("upper", base["upper"])))
        g.addWidget(self.ck_upper, r, 0, 1, 2)
        r += 1
        self.colors = {}
        defaults = {"text_color": "#ffffff", "active_color": "#%02x%02x%02x" % base["active"],
                    "box_color": "#%02x%02x%02x" % (base["box"] or (230, 30, 60)),
                    "title_color": "#ffffff", "title_hi": "#ffe600"}
        for key, label in (("text_color", "Caption colour"), ("active_color", "Spoken word colour"),
                           ("box_color", "Box colour (Boxed style)"), ("title_color", "Title colour"),
                           ("title_hi", "Title *highlight* colour")):
            g.addWidget(QLabel(label), r, 0)
            b = QPushButton()
            self.colors[key] = self.c.get(key) or defaults[key]
            self._paint(b, self.colors[key])
            b.clicked.connect(lambda _=False, k=key, b=b: self._pick(k, b))
            g.addWidget(b, r, 1)
            r += 1
        g.addWidget(QLabel("Title font"), r, 0)
        self.cb_tfont = font_combo("title_font")
        g.addWidget(self.cb_tfont, r, 1)
        r += 1
        lay.addLayout(g)
        lay.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        rst = bb.addButton("Reset", QDialogButtonBox.ButtonRole.ResetRole)
        rst.clicked.connect(self._reset)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    @staticmethod
    def _paint(btn, hexcol):
        btn.setText(hexcol.upper())
        btn.setStyleSheet(f"background:{hexcol}; color:{'#000' if QColor(hexcol).lightness() > 140 else '#fff'};"
                          "border-radius:6px; padding:6px;")

    def _pick(self, key, btn):
        col = QColorDialog.getColor(QColor(self.colors[key]), self, "Pick a colour")
        if col.isValid():
            self.colors[key] = col.name()
            self._paint(btn, col.name())

    def _maybe_file(self, cb):
        if cb.currentData() != "__file__":
            return
        path, _ = QFileDialog.getOpenFileName(self, "Choose a font", "", "Fonts (*.ttf *.otf *.ttc)")
        cb.blockSignals(True)
        if path:
            cb.insertItem(cb.count() - 1, os.path.basename(path), path)
            cb.setCurrentIndex(cb.count() - 2)
        else:
            cb.setCurrentIndex(0)
        cb.blockSignals(False)

    def _reset(self):
        self.c = {}
        self.done(2)

    def result_dict(self) -> dict:
        d = {"font": self.cb_font.currentData() or None,
             "size_scale": self.sp_size.value() / 100,
             "stroke_scale": self.sp_stroke.value() / 100,
             "upper": self.ck_upper.isChecked(),
             "title_font": self.cb_tfont.currentData() or None}
        d.update(self.colors)
        return {k: v for k, v in d.items() if v not in (None, "__file__")}


class BatchDialog(TDialog):
    def __init__(self, main: "Main"):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Batch mode")
        self.resize(720, 520)
        self.worker = None
        lay = QVBoxLayout(self)
        tip = QLabel("Add videos and links, press Start and walk away. Each one gets its own “_shorts” folder "
                     "with everything ticked in the Export tab, using your current settings.")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        lay.addWidget(tip)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("Paste a link and press Add")
        self.link.returnPressed.connect(self._add_link)
        row.addWidget(self.link, 1)
        b_link = QPushButton("Add link")
        b_link.clicked.connect(self._add_link)
        row.addWidget(b_link)
        b_files = QPushButton("Add videos…")
        b_files.clicked.connect(self._add_files)
        row.addWidget(b_files)
        b_rm = QPushButton("Remove")
        b_rm.clicked.connect(self._remove)
        row.addWidget(b_rm)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        lay.addWidget(self.status)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        lay.addWidget(self.prog)
        row2 = QHBoxLayout()
        row2.addStretch(1)
        self.b_cancel = QPushButton("Cancel")
        self.b_cancel.clicked.connect(self._cancel)
        self.b_cancel.setEnabled(False)
        row2.addWidget(self.b_cancel)
        self.b_start = QPushButton("▶ Start batch")
        self.b_start.setObjectName("export")
        self.b_start.clicked.connect(self._start)
        row2.addWidget(self.b_start)
        lay.addLayout(row2)
        self.items: list[str] = []

    def _add(self, item):
        self.items.append(item)
        self.list.addItem(f"{os.path.basename(item) if os.path.isfile(item) else item}   —   waiting")

    def _add_link(self):
        t = self.link.text().strip()
        if download.looks_like_url(t):
            self._add(t)
            self.link.setText("")

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add videos", self.main.settings.value("last_dir", ""),
                                                "Videos (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.ts *.m4v *.wmv)")
        for p in paths:
            self._add(p)

    def _remove(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.items) and not (self.worker and self.worker.isRunning()):
            self.list.takeItem(r)
            del self.items[r]

    def _start(self):
        if not self.items or (self.worker and self.worker.isRunning()):
            return
        m = self.main
        m._save_settings()
        st = m.render_settings()
        tx = m.transcriber()
        self.worker = BatchWorker(list(self.items), st, m.export_options(), m.sp_count.value(),
                                  m.cb_len.currentData(), tx, m.cb_quality_dl.currentData(),
                                  m.download_dir(), m.ck_chat.isChecked())
        self.worker.progress.connect(lambda f: self.prog.setValue(int(f * 1000)))
        self.worker.status.connect(lambda t: self.status.setText(T(t)))
        self.worker.item_status.connect(self._item_status)
        self.worker.done.connect(self._done)
        self.b_start.setEnabled(False)
        self.b_cancel.setEnabled(True)
        self.worker.start()

    def _item_status(self, i, text):
        if 0 <= i < self.list.count():
            name = os.path.basename(self.items[i]) if os.path.isfile(self.items[i]) else self.items[i]
            self.list.item(i).setText(f"{name}   —   {text}")

    def _done(self, results):
        self.b_start.setEnabled(True)
        self.b_cancel.setEnabled(False)
        ok = [r for r in results if "error" not in r]
        self.status.setText(T(f"Batch finished: {len(ok)} of {len(self.items)} done."))
        self.prog.setValue(1000)
        if ok:
            QDesktopServices.openUrl(QUrl.fromLocalFile(ok[-1]["out_dir"]))

    def _cancel(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel.set()
            self.status.setText(T("Cancelling…"))

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, APP, T("The batch is still running. Stop it?")) != \
                    QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.worker.cancel.set()
            self.worker.wait(5000)
        e.accept()


class WatchDialog(TDialog):
    """Watch a folder: every new video that lands there is turned into shorts automatically."""

    SCAN_MS = 10000

    def __init__(self, main: "Main"):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Watch folder")
        self.resize(640, 460)
        self.worker = None
        self.queue: list[str] = []
        self.pending: dict = {}         # path -> (size, mtime, stable_count)
        self.baseline: set = set()
        self.current = None
        self.processed = self._load_done()
        lay = QVBoxLayout(self)
        tip = QLabel("Pick a folder (for example where OBS saves your streams). Every new video that "
                     "appears there is turned into shorts with your current settings, even overnight. "
                     "Keep ViralCut open; you can close this window, watching keeps going.")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        lay.addWidget(tip)
        row = QHBoxLayout()
        self.b_pick = QPushButton("📁 Choose folder…")
        self.b_pick.clicked.connect(self._pick)
        row.addWidget(self.b_pick)
        self.folder_label = QLabel("")
        self.folder_label.setWordWrap(True)
        row.addWidget(self.folder_label, 1)
        lay.addLayout(row)
        self.ck_existing = QCheckBox("Also do the videos already in the folder")
        lay.addWidget(self.ck_existing)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.status = QLabel("Not watching")
        self.status.setObjectName("muted")
        lay.addWidget(self.status)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        lay.addWidget(self.prog)
        row2 = QHBoxLayout()
        row2.addStretch(1)
        self.b_go = QPushButton("👁 Start watching")
        self.b_go.setObjectName("export")
        self.b_go.clicked.connect(self._toggle)
        row2.addWidget(self.b_go)
        lay.addLayout(row2)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._scan)
        self.folder = str(main.settings.value("watch_dir", "") or "")
        self._show_folder()

    # ---- state
    @staticmethod
    def _done_path():
        return os.path.join(data_dir(), "watched.json")

    def _load_done(self) -> set:
        try:
            with open(self._done_path(), encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()

    def _save_done(self):
        try:
            with open(self._done_path(), "w", encoding="utf-8") as f:
                json.dump(sorted(self.processed)[-2000:], f)
        except Exception:
            pass

    @property
    def watching(self) -> bool:
        return self.timer.isActive()

    def _show_folder(self):
        self.folder_label.setText(T(self.folder if self.folder else "No folder chosen"))

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Folder to watch", self.folder or os.path.expanduser("~"))
        if d:
            self.folder = d
            self.main.settings.setValue("watch_dir", d)
            self._show_folder()

    def _log(self, text):
        self.list.addItem(time.strftime("%H:%M  ") + text)
        self.list.scrollToBottom()

    def _videos(self) -> list[str]:
        try:
            names = os.listdir(self.folder)
        except OSError:
            return []
        return sorted(os.path.join(self.folder, n) for n in names
                      if n.lower().endswith(VIDEO_EXT) and os.path.isfile(os.path.join(self.folder, n)))

    def _toggle(self):
        if self.watching:
            self.timer.stop()
            self.b_go.setText(T("👁 Start watching"))
            self.status.setText("Stopped watching" + (" (finishing the current video…)"
                                                      if self.worker and self.worker.isRunning() else ""))
            self._log("Stopped")
            self.main._watch_changed()
            return
        if not self.folder or not os.path.isdir(self.folder):
            self._pick()
            if not self.folder or not os.path.isdir(self.folder):
                return
        vids = self._videos()
        self.baseline = set() if self.ck_existing.isChecked() else set(vids)
        self.pending.clear()
        self.timer.start(self.SCAN_MS)
        self.b_go.setText(T("⏹ Stop watching"))
        self._log(f"Watching {self.folder}")
        self.status.setText(T("Watching… new videos are picked up when they've finished saving"))
        self.main._watch_changed()
        self._scan()

    def _scan(self):
        for p in self._videos():
            if p in self.baseline or p in self.processed or p in self.queue or p == self.current:
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            size, mt = st.st_size, st.st_mtime
            old = self.pending.get(p)
            if old and old[0] == size and old[1] == mt and size > 0:
                cnt = old[2] + 1
                if cnt >= 2:                       # unchanged for ~20 s: finished saving
                    self.pending.pop(p, None)
                    self.queue.append(p)
                    self._log(f"New video: {os.path.basename(p)}")
                    continue
                self.pending[p] = (size, mt, cnt)
            else:
                if not old:
                    self.status.setText(T(f"Waiting for {os.path.basename(p)} to finish saving…"))
                self.pending[p] = (size, mt, 0)
        self._next()

    def _next(self):
        if (self.worker and self.worker.isRunning()) or not self.queue:
            return
        if self.main._busy():
            self.status.setText(T("Waiting: ViralCut is busy with something else…"))
            return
        p = self.queue.pop(0)
        self.current = p
        m = self.main
        m._save_settings()
        self.worker = BatchWorker([p], m.render_settings(), m.export_options(), m.sp_count.value(),
                                  m.cb_len.currentData(), m.transcriber(), m.cb_quality_dl.currentData(),
                                  m.download_dir(), m.ck_chat.isChecked())
        self.worker.progress.connect(lambda f: self.prog.setValue(int(f * 1000)))
        self.worker.status.connect(lambda t: self.status.setText(T(t)))
        self.worker.done.connect(self._finished)
        self._log(f"Making shorts: {os.path.basename(p)}")
        self.worker.start()

    def _finished(self, results):
        p = self.current
        self.current = None
        if p:
            self.processed.add(p)
            self._save_done()
        r = results[0] if results else {}
        if "error" in r:
            self._log(f"✖ {os.path.basename(p or '')}: {str(r['error']).splitlines()[0][:90]}")
        elif r:
            self._log(f"✔ {os.path.basename(p or '')}: {len(r.get('files', []))} files in "
                      f"{os.path.basename(r.get('out_dir', ''))}")
        self.prog.setValue(0)
        self.status.setText(T("Watching…" if self.watching else "Not watching"))
        self._next()

    def shutdown(self):
        self.timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.cancel.set()
            self.worker.wait(5000)

    def closeEvent(self, e):
        e.accept()          # just hides; watching continues in the background


class SoundLibraryDialog(TDialog):
    """Listen to every built-in sound effect."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Sound library")
        self.resize(480, 820)
        self.tmpdir = tempfile.mkdtemp(prefix="viralcut_sfx_")
        self.effect = QSoundEffect(self) if QSoundEffect is not None else None
        self.player = None
        if self.effect is None and HAVE_MM:
            try:
                self.player = QMediaPlayer(self)
                self.audio = QAudioOutput(self)
                self.player.setAudioOutput(self.audio)
            except Exception:
                self.player = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        head = QLabel("🎧  Sound library")
        head.setObjectName("h1")
        lay.addWidget(head)
        tip = QLabel("Every sound is generated by ViralCut itself, so they're free to use in your videos. "
                     "Pick which one plays where in the Sound tab.")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        lay.addWidget(tip)
        card = QFrame()
        card.setObjectName("card")
        g = QGridLayout(card)
        g.setContentsMargins(14, 12, 14, 12)
        g.setVerticalSpacing(6)
        uses = {"boom": "big moment", "explosion": "big moment", "vineboom": "big moment / ending",
                "fahh": "big moment / ending", "whoosh": "titles, transitions", "camera": "transitions, ending",
                "magic": "emojis, transitions, ending", "riser": "builds up to the big moment",
                "pop": "emojis, small zooms", "click": "caption words, emojis", "cling": "caption words, emojis",
                "ding": "wins", "typing": "typewriter titles, caption words",
                "huh": "big moment / ending / memes", "bruh": "fails, big moment / ending", "punch": "big moment, transitions",
                "cash": "money moments, 💰 emojis", "shock": "shocks, big moment / ending", "rizz": "wins, big moment / ending",
                "core": "rage moments", "ding_hi": "emojis", "subscribe": "follow pop-up"}
        for r, (k, label) in enumerate(sfx_mod.LABELS.items()):
            b = QPushButton("▶")
            b.setFixedWidth(46)
            b.clicked.connect(lambda _=False, k=k: self.play(k))
            g.addWidget(b, r, 0)
            name = QLabel(f"<b>{label}</b>")
            g.addWidget(name, r, 1)
            use = QLabel(uses.get(k, ""))
            use.setObjectName("muted")
            g.addWidget(use, r, 2)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(card)
        lay.addWidget(sc, 1)
        self.mplayer = None
        if HAVE_MM:
            try:
                self.mplayer = QMediaPlayer(self)
                self.maudio = QAudioOutput(self)
                self.mplayer.setAudioOutput(self.maudio)
            except Exception:
                self.mplayer = None
        mhead = QLabel("Background music")
        mhead.setObjectName("h2")
        lay.addWidget(mhead)
        mcard = QFrame()
        mcard.setObjectName("card")
        mg = QGridLayout(mcard)
        mg.setContentsMargins(14, 12, 14, 12)
        mg.setVerticalSpacing(6)
        for r, (k, label) in enumerate(music.BUILTIN.items()):
            b = QPushButton("▶")
            b.setFixedWidth(46)
            b.clicked.connect(lambda _=False, k=k: self.play_music(k))
            mg.addWidget(b, r, 0)
            mg.addWidget(QLabel(f"<b>{label}</b>"), r, 1)
        stop = QPushButton("■ Stop music")
        stop.clicked.connect(self.stop_music)
        mg.addWidget(stop, len(music.BUILTIN), 0, 1, 2)
        lay.addWidget(mcard)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)

    def play_music(self, kind):
        path = music.track_path(kind)
        if not path:
            return
        if self.mplayer is not None:
            self.mplayer.setSource(QUrl.fromLocalFile(path))
            self.mplayer.play()
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def stop_music(self):
        if self.mplayer is not None:
            try:
                self.mplayer.stop()
            except Exception:
                pass

    def done(self, r):
        self.stop_music()
        super().done(r)

    def play(self, name):
        path = os.path.join(self.tmpdir, name + ".wav")
        try:
            if not os.path.isfile(path):
                sfx_mod.write_wav(name, path)
            url = QUrl.fromLocalFile(path)
            if self.effect is not None:
                self.effect.setSource(url)
                self.effect.setVolume(0.8)
                self.effect.play()
            elif self.player is not None:
                self.player.setSource(url)
                self.player.play()
            else:
                QDesktopServices.openUrl(url)
        except Exception:
            log("sound preview failed:\n" + traceback.format_exc())


# ======================================================================= main window
COL_ON, COL_NUM, COL_SCORE, COL_START, COL_END, COL_LEN, COL_TITLE, COL_KIND = range(8)


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP} {__version__} — viral shorts from streams")
        self.resize(1480, 920)
        self.setAcceptDrops(True)
        self.settings = QSettings(APP, APP)
        self.an = None
        self.tx = None
        self.tx_key = None
        self.worker = None
        self.preview_rid = 0
        self.preview_dur = 0.0
        self.manual_facecam = None
        self.out_dir = ""
        self.path = None
        self.chat_path = None
        self.custom: dict = {}
        self.logo_path = None
        self.music_file = None
        self.exported: dict[int, str] = {}
        self.play_tmp = None
        self.play_key = None
        self.watch_dlg = None
        self.bg_folder = None
        self.meme_folder = None
        self.play_counter = 0
        self.play_duration = 0
        self.theme = "dark"

        self.preview = PreviewWorker()
        self.preview.ready.connect(self._preview_ready)
        self.preview.start()
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self._request_preview)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        logo = QLabel("⚡")
        logo.setObjectName("logo")
        logo.setFixedSize(40, 40)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(logo)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        trow = QHBoxLayout()
        trow.setSpacing(8)
        title = QLabel(APP)
        title.setObjectName("h1")
        trow.addWidget(title)
        ver = QLabel(f"v{__version__}")
        ver.setObjectName("vpill")
        trow.addWidget(ver, 0, Qt.AlignmentFlag.AlignVCenter)
        trow.addStretch(1)
        tcol.addLayout(trow)
        sub = QLabel("Drop a stream or paste a link → viral vertical shorts, edited for you")
        sub.setObjectName("muted")
        tcol.addWidget(sub)
        head.addLayout(tcol)
        head.addStretch(1)
        self.speech_badge = QLabel("")
        self.speech_badge.setObjectName("pill")
        head.addWidget(self.speech_badge)
        self.btn_sounds = QPushButton("🎧 Sounds")
        self.btn_sounds.setObjectName("ghost")
        self.btn_sounds.setToolTip("Sound library: listen to every sound effect")
        self.btn_sounds.clicked.connect(self.open_sound_library)
        head.addWidget(self.btn_sounds)
        self.btn_theme = QPushButton("🌙")
        self.btn_theme.setObjectName("ghost")
        self.btn_theme.setToolTip("Theme: Dark, Light or Vice Sunset")
        self.theme_menu = QMenu(self)
        self.theme_actions = {}
        for key in ("dark", "light", "vice"):
            act = self.theme_menu.addAction(f"{THEME_ICONS[key]}   {THEME_NAMES[key]}")
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            self.theme_actions[key] = act
        self.btn_theme.setMenu(self.theme_menu)
        head.addWidget(self.btn_theme)
        self.btn_lang = QPushButton("🌐 ខ្មែរ")
        self.btn_lang.setObjectName("ghost")
        self.btn_lang.setToolTip("Switch the app to Khmer / English")
        self.btn_lang.clicked.connect(self.toggle_language)
        head.addWidget(self.btn_lang)
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)
        self.settings_panel = self._build_settings()
        body.addWidget(self.settings_panel)

        center = QVBoxLayout()
        center.setSpacing(10)
        self.drop = DropZone()
        self.drop.browse.clicked.connect(self.browse)
        self.drop.dl.clicked.connect(self.download_link)
        self.drop.link.returnPressed.connect(self.download_link)
        center.addWidget(self.drop)
        self.timeline = Timeline()
        self.timeline.clipClicked.connect(self._select_row)
        self.timeline.addRequested.connect(self.add_clip_at)
        center.addWidget(self.timeline)

        self.table = QTableWidget(0, 8)
        self.table.kind_col = 7
        self.table.setHorizontalHeaderLabels(["", "#", "🔥", "Start", "End", "Length",
                                              "Hook title (double-click to edit, *word* = colour)", "Moment"])
        hh = self.table.horizontalHeader()
        for c in (COL_ON, COL_NUM, COL_SCORE, COL_START, COL_END, COL_LEN, COL_KIND):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked |
                                   QAbstractItemView.EditTrigger.EditKeyPressed)
        self.table.itemChanged.connect(self._item_changed)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(self._cell_double)
        center.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.btn_add = QPushButton("+ Add clip")
        self.btn_add.setToolTip("Adds a clip (or double-click the timeline)")
        self.btn_add.clicked.connect(self.add_clip)
        self.btn_del = QPushButton("Remove")
        self.btn_del.clicked.connect(self.remove_clip)
        self.btn_caps = QPushButton("✏ Edit captions")
        self.btn_caps.setToolTip("Fix wrong words, delete lines, change emojis for the selected clip")
        self.btn_caps.clicked.connect(self.edit_captions)
        self.btn_dice = QPushButton("🎲 New hook title")
        self.btn_dice.clicked.connect(self.new_title)
        self.btn_all = QPushButton("Tick all")
        self.btn_all.clicked.connect(lambda: self._tick_all(True))
        self.btn_none = QPushButton("Untick all")
        self.btn_none.clicked.connect(lambda: self._tick_all(False))
        for b in (self.btn_add, self.btn_del, self.btn_caps, self.btn_dice, self.btn_all, self.btn_none):
            row.addWidget(b)
        row.addStretch(1)
        center.addLayout(row)
        self.notes = QLabel("")
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        center.addWidget(self.notes)
        cw = QWidget()
        cw.setLayout(center)
        cw.setStyleSheet("background: transparent;")
        body.addWidget(cw, 1)

        self.preview_panel = self._build_preview()
        body.addWidget(self.preview_panel)

        foot = QHBoxLayout()
        self.status = QLabel("Drop a video or paste a link to start.")
        self.status.setObjectName("muted")
        foot.addWidget(self.status, 1)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setFixedWidth(260)
        self.prog.setTextVisible(False)
        foot.addWidget(self.prog)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_cancel.setEnabled(False)
        foot.addWidget(self.btn_cancel)
        self.btn_find = QPushButton("🔍 Find viral moments")
        self.btn_find.setObjectName("primary")
        self.btn_find.clicked.connect(self.analyze)
        foot.addWidget(self.btn_find)
        self.btn_batch = QPushButton("📚 Batch…")
        self.btn_batch.setToolTip("Process many videos / links in one go")
        self.btn_batch.clicked.connect(self.open_batch)
        foot.addWidget(self.btn_batch)
        self.btn_watch = QPushButton("👁 Watch folder…")
        self.btn_watch.setToolTip("Turn every new video in a folder into shorts automatically")
        self.btn_watch.clicked.connect(self.open_watch)
        foot.addWidget(self.btn_watch)
        self.btn_folder = QPushButton("📂 Open folder")
        self.btn_folder.clicked.connect(self.open_folder)
        foot.addWidget(self.btn_folder)
        self.btn_export = QPushButton("⚡ EXPORT")
        self.btn_export.setObjectName("export")
        self.btn_export.clicked.connect(self.export)
        foot.addWidget(self.btn_export)
        outer.addLayout(foot)

        self._load_settings()
        self._shadowed = [self.settings_panel, self.preview_panel, self.drop]
        self.apply_theme(str(self.settings.value("theme", "dark")))
        self._refresh_buttons()
        self._check_speech()
        if str(self.settings.value("lang", "en")) == "km":
            i18n.LANG = "km"
            self._apply_language()

    # ------------------------------------------------------------------ UI build
    @staticmethod
    def _section(lay, text):
        lab = QLabel(text.upper())
        lab.setObjectName("h2")
        lay.addWidget(lab)

    @staticmethod
    def _tab_page(tabs, name):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        scroll.setWidget(inner)
        tabs.addTab(scroll, name)
        return lay

    def _build_settings(self):
        panel = QFrame()
        panel.setObjectName("card")
        panel.setFixedWidth(352)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(6, 8, 6, 8)
        tabs = QTabWidget()
        tabs.setUsesScrollButtons(False) if hasattr(tabs, "setUsesScrollButtons") else None
        pl.addWidget(tabs)

        def grid():
            g = QGridLayout()
            g.setHorizontalSpacing(10)
            g.setVerticalSpacing(8)
            g.setColumnStretch(1, 1)
            return g

        def combo(items, tip=None):
            cb = QComboBox()
            for data, text in items:
                cb.addItem(text, data)
            if tip:
                cb.setToolTip(tip)
            return cb

        # ---------------- Moments
        lay = self._tab_page(tabs, "Moments")
        self._section(lay, "Find moments")
        g = grid()
        g.addWidget(QLabel("Number of shorts"), 0, 0)
        self.sp_count = QSpinBox()
        self.sp_count.setRange(1, 30)
        self.sp_count.setValue(5)
        g.addWidget(self.sp_count, 0, 1)
        g.addWidget(QLabel("Short length"), 1, 0)
        self.cb_len = combo([("short", "Short (15–30 s)"), ("medium", "Medium (25–45 s)"), ("long", "Long (40–60 s)"),
                             ("xlong", "Extra long (1–2 min)")],
                            "1–2 min works on YouTube Shorts, TikTok and Facebook / Instagram Reels")
        g.addWidget(self.cb_len, 1, 1)
        lay.addLayout(g)
        self.ck_auto = QCheckBox("Find moments right after a drop")
        self.ck_auto.setChecked(True)
        lay.addWidget(self.ck_auto)
        lay.addSpacing(6)
        self._section(lay, "Live chat")
        self.ck_chat = QCheckBox("Use chat explosions to find moments")
        self.ck_chat.setChecked(True)
        self.ck_chat.setToolTip("Twitch / YouTube chat replay: spam of KEKW, W, POG, 💀, CLIP IT… = viral moment")
        lay.addWidget(self.ck_chat)
        self.chat_label = QLabel("Chat: none (downloaded automatically with Twitch / YouTube links)")
        self.chat_label.setObjectName("muted")
        self.chat_label.setWordWrap(True)
        lay.addWidget(self.chat_label)
        self.btn_chat = QPushButton("💬 Load chat file…")
        self.btn_chat.setToolTip("TwitchDownloader .json, YouTube live_chat.json or a text log")
        self.btn_chat.clicked.connect(self.load_chat)
        lay.addWidget(self.btn_chat)
        lay.addSpacing(6)
        self._section(lay, "Speech & captions")
        g = grid()
        g.addWidget(QLabel("Speech AI"), 0, 0)
        self.cb_speech = combo([("off", "Off (no captions)"), ("fast", "Fast"), ("balanced", "Balanced"),
                                ("best", "Best (slow)")])
        g.addWidget(self.cb_speech, 0, 1)
        g.addWidget(QLabel("Language"), 1, 0)
        self.cb_lang = combo([("", "Auto-detect"), ("en", "English"), ("km", "Khmer"), ("th", "Thai"),
                              ("vi", "Vietnamese"), ("id", "Indonesian"), ("tl", "Filipino"), ("zh", "Chinese"),
                              ("ja", "Japanese"), ("ko", "Korean"), ("hi", "Hindi"), ("es", "Spanish"),
                              ("pt", "Portuguese"), ("fr", "French"), ("de", "German"), ("ru", "Russian"),
                              ("ar", "Arabic"), ("tr", "Turkish")])
        g.addWidget(self.cb_lang, 1, 1)
        lay.addLayout(g)
        self.ck_translate = QCheckBox("Translate captions to English")
        lay.addWidget(self.ck_translate)
        lay.addSpacing(6)
        self._section(lay, "Links")
        g = grid()
        g.addWidget(QLabel("Download quality"), 0, 0)
        self.cb_quality_dl = combo(list(download.QUALITIES.items()))
        g.addWidget(self.cb_quality_dl, 0, 1)
        lay.addLayout(g)
        self.btn_ddir = QPushButton("📁 Download folder…")
        self.btn_ddir.clicked.connect(self.pick_download_dir)
        lay.addWidget(self.btn_ddir)
        self.ddir_label = QLabel("")
        self.ddir_label.setObjectName("muted")
        self.ddir_label.setWordWrap(True)
        lay.addWidget(self.ddir_label)
        lay.addStretch(1)

        # ---------------- Style
        lay = self._tab_page(tabs, "Style")
        self._section(lay, "Preset")
        self.cb_preset = QComboBox()
        self.cb_preset.setToolTip("★ = built-in looks. Save your own with “Save preset”.")
        lay.addWidget(self.cb_preset)
        row = QHBoxLayout()
        self.btn_custom = QPushButton("🎨 Fonts & colours…")
        self.btn_custom.clicked.connect(self.customize_style)
        row.addWidget(self.btn_custom)
        self.btn_save_preset = QPushButton("💾 Save preset")
        self.btn_save_preset.clicked.connect(self.save_preset)
        row.addWidget(self.btn_save_preset)
        lay.addLayout(row)
        lay.addSpacing(6)
        self._section(lay, "Layout & text")
        g = grid()
        r = 0
        g.addWidget(QLabel("Layout"), r, 0)
        self.cb_layout = combo([("auto", "Auto (recommended)"), ("split", "Face cam top + game"),
                                ("fill", "Full screen"), ("fit", "Fit + blur background")])
        g.addWidget(self.cb_layout, r, 1)
        r += 1
        g.addWidget(QLabel("Crop focus"), r, 0)
        self.cb_focus = combo([("face", "🙂 Follow the face"), ("center", "Center"), ("left", "Left side"),
                               ("right", "Right side")],
                              "Full-screen crop: smoothly follows the person, or stays on one part of the picture")
        g.addWidget(self.cb_focus, r, 1)
        r += 1
        g.addWidget(QLabel("Captions"), r, 0)
        self.cb_style = combo(list(render.STYLE_NAMES.items()))
        g.addWidget(self.cb_style, r, 1)
        r += 1
        g.addWidget(QLabel("Caption spot"), r, 0)
        self.cb_pos = combo([("auto", "Auto"), ("center", "Middle"), ("lower", "Lower")])
        g.addWidget(self.cb_pos, r, 1)
        r += 1
        g.addWidget(QLabel("Hook title"), r, 0)
        self.cb_hook = combo([("auto", "Auto"), ("short", "First 4 seconds"), ("full", "Whole clip"), ("off", "Off")])
        g.addWidget(self.cb_hook, r, 1)
        r += 1
        g.addWidget(QLabel("Title style"), r, 0)
        self.cb_hstyle = combo([("outline", "Big outline (MrBeast)"), ("glow", "Neon *story* (Speed edit)")])
        g.addWidget(self.cb_hstyle, r, 1)
        r += 1
        g.addWidget(QLabel("Title animation"), r, 0)
        self.cb_hanim = combo([("pop", "Pop in"), ("type", "⌨ Typewriter")])
        g.addWidget(self.cb_hanim, r, 1)
        lay.addLayout(g)
        self.btn_cam = QPushButton("🎥 Set face cam area…")
        self.btn_cam.clicked.connect(self.set_facecam)
        lay.addWidget(self.btn_cam)
        self.cam_label = QLabel("Face cam: auto")
        self.cam_label.setObjectName("muted")
        lay.addWidget(self.cam_label)
        lay.addSpacing(6)
        self._section(lay, "Split screen")
        g = grid()
        g.addWidget(QLabel("Bottom video"), 0, 0)
        self.cb_bgv = combo([("off", "Off"), ("builtin", "🔵 Built-in bouncing ball"), ("folder", "📁 My clips folder")],
                            "Clip on top, a satisfying video underneath (Subway Surfers / parkour style) "
                            "to keep people watching")
        g.addWidget(self.cb_bgv, 0, 1)
        lay.addLayout(g)
        self.btn_bgdir = QPushButton("📁 Choose clips folder…")
        self.btn_bgdir.setToolTip("A folder with your own satisfying videos; a random one is used for each short")
        self.btn_bgdir.clicked.connect(self.pick_bg_folder)
        lay.addWidget(self.btn_bgdir)
        self.bg_label = QLabel("")
        self.bg_label.setObjectName("muted")
        self.bg_label.setWordWrap(True)
        lay.addWidget(self.bg_label)
        lay.addStretch(1)

        # ---------------- Effects
        lay = self._tab_page(tabs, "Effects")
        self._section(lay, "Editing effects")
        self.ck_caps = QCheckBox("Word-by-word captions")
        self.ck_emoji = QCheckBox("Emoji pops 😱🔥💀")
        self.ck_zoom = QCheckBox("Zoom punches")
        self.ck_shake = QCheckBox("Camera shake on the big moment")
        self.ck_cut = QCheckBox("Cut dead air (jump cuts)")
        self.ck_bar = QCheckBox("Progress bar")
        for ck in (self.ck_caps, self.ck_emoji, self.ck_zoom, self.ck_shake, self.ck_cut, self.ck_bar):
            ck.setChecked(True)
            lay.addWidget(ck)
        self.ck_fill = QCheckBox("Remove “um” and “uh”")
        self.ck_fill.setToolTip("Cuts filler words out of the video. Works best when it's on before "
                                "you press Find viral moments (English).")
        lay.addWidget(self.ck_fill)
        lay.addSpacing(6)
        self._section(lay, "Speed-edit effects")
        g = grid()
        g.addWidget(QLabel("Flash"), 0, 0)
        self.cb_flash = combo([("white", "White flash"), ("color", "🌈 Colour flashes"), ("off", "Off")],
                              "Screen flash on big moments. Colour = red / green / orange tints like Speed edits")
        g.addWidget(self.cb_flash, 0, 1)
        g.addWidget(QLabel("Look"), 1, 0)
        self.cb_look = combo([("normal", "Normal"), ("film", "🎞 Warm film"), ("vibrant", "✨ Vibrant")])
        g.addWidget(self.cb_look, 1, 1)
        lay.addLayout(g)
        self.ck_fx = QCheckBox("Transitions: zoom blur, glitch, light streak, light leak")
        self.ck_tags = QCheckBox("Action tags: *LAUGHS*, *SHOCKED*, *FAILED*")
        self.ck_ending = QCheckBox("Meme ending: B&W + snow + emoji + glow text")
        for ck in (self.ck_fx, self.ck_tags, self.ck_ending):
            lay.addWidget(ck)
        g = grid()
        g.addWidget(QLabel("Ending text"), 0, 0)
        self.ed_ending = QLineEdit()
        self.ed_ending.setPlaceholderText("Auto, e.g. -1000 AURA 💀")
        g.addWidget(self.ed_ending, 0, 1)
        lay.addLayout(g)
        lay.addSpacing(6)
        self._section(lay, "Memes & pop-ups")
        g = grid()
        g.addWidget(QLabel("Meme stickers"), 0, 0)
        self.cb_memes = combo([("off", "Off"), ("builtin", "😂 Built-in stickers"), ("folder", "📁 My meme folder")],
                              "Reaction stickers + meme sounds on the big moments. Your folder: images / GIFs "
                              "and sounds; name them laugh, fail, shock, win, rage, money, scare or hype to match")
        g.addWidget(self.cb_memes, 0, 1)
        lay.addLayout(g)
        self.btn_memedir = QPushButton("📁 Choose meme folder…")
        self.btn_memedir.clicked.connect(self.pick_meme_folder)
        lay.addWidget(self.btn_memedir)
        self.meme_label = QLabel("")
        self.meme_label.setObjectName("muted")
        self.meme_label.setWordWrap(True)
        lay.addWidget(self.meme_label)
        self.ck_follow = QCheckBox("🔔 Follow pop-up (button gets tapped mid-clip)")
        lay.addWidget(self.ck_follow)
        g = grid()
        g.addWidget(QLabel("Button text"), 0, 0)
        self.ed_follow = QLineEdit()
        self.ed_follow.setPlaceholderText("Auto: FOLLOW + your channel name")
        g.addWidget(self.ed_follow, 0, 1)
        lay.addLayout(g)
        lay.addStretch(1)

        # ---------------- Sound
        lay = self._tab_page(tabs, "Sound")
        self._section(lay, "Sound effects")
        self.ck_sfx = QCheckBox("Sound effects on")
        self.ck_sfx.setChecked(True)
        lay.addWidget(self.ck_sfx)
        L = sfx_mod.LABELS
        g = grid()
        r = 0
        g.addWidget(QLabel("Big moment"), r, 0)
        self.cb_sbig = combo([("auto", "Auto (matches the moment)")] +
                             [(k, L[k]) for k in ("boom", "explosion", "vineboom", "fahh", "punch", "shock",
                                                  "rizz", "core", "bruh", "huh", "cash")] + [("off", "Off")])
        g.addWidget(self.cb_sbig, r, 1)
        r += 1
        g.addWidget(QLabel("Transitions"), r, 0)
        self.cb_strans = combo([(k, L[k]) for k in ("whoosh", "camera", "magic", "punch")] + [("off", "Off")])
        g.addWidget(self.cb_strans, r, 1)
        r += 1
        g.addWidget(QLabel("Emoji pops"), r, 0)
        self.cb_semoji = combo([(k, L[k]) for k in ("pop", "click", "cling", "magic", "ding_hi")] + [("off", "Off")])
        g.addWidget(self.cb_semoji, r, 1)
        r += 1
        g.addWidget(QLabel("Meme ending"), r, 0)
        self.cb_send = combo([(k, L[k]) for k in ("fahh", "bruh", "huh", "shock", "rizz", "camera", "magic",
                                                  "vineboom")] + [("off", "Off")])
        g.addWidget(self.cb_send, r, 1)
        r += 1
        g.addWidget(QLabel("Word sound"), r, 0)
        self.cb_wsound = combo([("off", "Off"), ("key", "⌨ Keyboard typing"), ("click", "Pop click"),
                                ("cling", "✨ Cling")], "A little sound each time a caption word pops up")
        g.addWidget(self.cb_wsound, r, 1)
        lay.addLayout(g)
        self.ck_riser = QCheckBox("Metallic riser building up to the big moment")
        lay.addWidget(self.ck_riser)
        self.btn_lib = QPushButton("🎧 Listen to all sounds…")
        self.btn_lib.clicked.connect(self.open_sound_library)
        lay.addWidget(self.btn_lib)
        lay.addSpacing(8)
        self._section(lay, "AI voice")
        self.ck_voice = QCheckBox("🗣 AI voice reads the hook at the start")
        self.ck_voice.setToolTip("Uses the voices built into Windows / Mac, no internet needed")
        lay.addWidget(self.ck_voice)
        g = grid()
        g.addWidget(QLabel("Voice"), 0, 0)
        self.cb_voice = combo([("male", "Male"), ("female", "Female")])
        g.addWidget(self.cb_voice, 0, 1)
        g.addWidget(QLabel("Says"), 1, 0)
        self.ed_voice = QLineEdit()
        self.ed_voice.setPlaceholderText("Auto: reads the hook title")
        g.addWidget(self.ed_voice, 1, 1)
        lay.addLayout(g)
        lay.addSpacing(8)
        self._section(lay, "Background music")
        g = grid()
        g.addWidget(QLabel("Music"), 0, 0)
        self.cb_music = QComboBox()
        self.cb_music.addItem("Off", "off")
        self.cb_music.addItem("🎯 Auto (fits each moment)", "auto")
        for k, v in music.BUILTIN.items():
            self.cb_music.addItem("♪ " + v, k)
        self.cb_music.addItem("📁 My music file…", "custom")
        self.cb_music.setToolTip("Auto: funny moments get funny music, fails get sad piano, wins get epic, "
                                 "hype gets phonk, shocks get suspense")
        g.addWidget(self.cb_music, 0, 1)
        g.addWidget(QLabel("Volume"), 1, 0)
        self.sl_mvol = QSlider(Qt.Orientation.Horizontal)
        self.sl_mvol.setRange(5, 100)
        self.sl_mvol.setValue(35)
        g.addWidget(self.sl_mvol, 1, 1)
        lay.addLayout(g)
        self.ck_duck = QCheckBox("Lower the music when people talk")
        self.ck_duck.setChecked(True)
        lay.addWidget(self.ck_duck)
        self.music_label = QLabel("")
        self.music_label.setObjectName("muted")
        self.music_label.setWordWrap(True)
        lay.addWidget(self.music_label)
        lay.addStretch(1)

        # ---------------- Brand
        lay = self._tab_page(tabs, "Brand")
        self._section(lay, "Your logo / channel")
        row = QHBoxLayout()
        self.btn_logo = QPushButton("🖼 Logo…")
        self.btn_logo.clicked.connect(self.pick_logo)
        row.addWidget(self.btn_logo)
        self.btn_logo_clear = QPushButton("✕")
        self.btn_logo_clear.setToolTip("Remove the logo")
        self.btn_logo_clear.clicked.connect(lambda: (self._set_logo(None), self._style_changed()))
        row.addWidget(self.btn_logo_clear)
        lay.addLayout(row)
        self.logo_label = QLabel("No logo")
        self.logo_label.setObjectName("muted")
        lay.addWidget(self.logo_label)
        g = grid()
        g.addWidget(QLabel("Channel name"), 0, 0)
        self.ed_brand = QLineEdit()
        self.ed_brand.setPlaceholderText("@yourname")
        g.addWidget(self.ed_brand, 0, 1)
        g.addWidget(QLabel("Position"), 1, 0)
        self.cb_bpos = combo([("top-right", "Top right"), ("top-left", "Top left"),
                              ("bottom-left", "Bottom left"), ("bottom-right", "Bottom right")])
        g.addWidget(self.cb_bpos, 1, 1)
        g.addWidget(QLabel("Opacity"), 2, 0)
        self.sl_bop = QSlider(Qt.Orientation.Horizontal)
        self.sl_bop.setRange(20, 100)
        self.sl_bop.setValue(90)
        g.addWidget(self.sl_bop, 2, 1)
        lay.addLayout(g)
        lay.addStretch(1)

        # ---------------- Export
        lay = self._tab_page(tabs, "Export")
        self._section(lay, "What to make")
        self.ck_shorts = QCheckBox("Each moment as its own 9:16 short")
        self.ck_shorts.setChecked(True)
        lay.addWidget(self.ck_shorts)
        self.ck_top5 = QCheckBox("🏆 Top 5 countdown video (#5 → #1)")
        self.ck_top5.setToolTip("One vertical video ranking the best moments, with the 1–5 list on the left")
        lay.addWidget(self.ck_top5)
        g = grid()
        g.addWidget(QLabel("Countdown title"), 0, 0)
        self.ed_top5 = QLineEdit()
        self.ed_top5.setPlaceholderText("TOP 5 *CRAZIEST* MOMENTS 😱")
        g.addWidget(self.ed_top5, 0, 1)
        g.addWidget(QLabel("How many"), 1, 0)
        self.sp_topn = QSpinBox()
        self.sp_topn.setRange(3, 10)
        self.sp_topn.setValue(5)
        g.addWidget(self.sp_topn, 1, 1)
        g.addWidget(QLabel("Each moment"), 2, 0)
        self.cb_toplen = combo([("short", "Quick (~8 s)"), ("medium", "Normal (~12 s)"), ("long", "Long (~18 s)")])
        g.addWidget(self.cb_toplen, 2, 1)
        lay.addLayout(g)
        self.ck_reel = QCheckBox("📺 16:9 highlight reel (for YouTube)")
        lay.addWidget(self.ck_reel)
        self.ck_covers = QCheckBox("🖼 Cover images / thumbnails")
        self.ck_covers.setChecked(True)
        lay.addWidget(self.ck_covers)
        self.ck_post = QCheckBox("📝 Title + description + hashtags (.txt)")
        self.ck_post.setToolTip("A ready-to-paste caption next to each short, plus ALL_CAPTIONS.txt")
        self.ck_post.setChecked(True)
        lay.addWidget(self.ck_post)
        lay.addSpacing(8)
        self._section(lay, "Quality")
        self.cb_quality = combo([("high", "High"), ("smaller", "Smaller files")])
        lay.addWidget(self.cb_quality)
        self.ck_60 = QCheckBox("60 fps (smoother, slower export)")
        lay.addWidget(self.ck_60)
        lay.addStretch(1)

        for w in (self.cb_layout, self.cb_style, self.cb_pos, self.cb_hook, self.cb_hanim, self.cb_bpos,
                  self.cb_hstyle, self.cb_flash, self.cb_look, self.cb_focus):
            w.currentIndexChanged.connect(self._style_changed)
        self.cb_bgv.currentIndexChanged.connect(self._bg_changed)
        self.cb_memes.currentIndexChanged.connect(self._memes_changed)
        for ck in (self.ck_fill, self.ck_follow, self.ck_voice):
            ck.toggled.connect(self._style_changed)
        self.ed_follow.textChanged.connect(self._style_changed)
        self.cb_voice.currentIndexChanged.connect(lambda *_: self._sound_changed())
        self.ed_voice.textChanged.connect(lambda *_: self._sound_changed())
        for ck in (self.ck_caps, self.ck_emoji, self.ck_zoom, self.ck_shake, self.ck_cut, self.ck_bar,
                   self.ck_fx, self.ck_tags, self.ck_ending):
            ck.toggled.connect(self._style_changed)
        for w in (self.cb_sbig, self.cb_strans, self.cb_semoji, self.cb_send, self.cb_wsound):
            w.currentIndexChanged.connect(lambda *_: self._sound_changed())
        self.ck_riser.toggled.connect(lambda *_: self._sound_changed())
        self.ck_sfx.toggled.connect(lambda *_: self._sound_changed())
        self.ed_brand.textChanged.connect(self._style_changed)
        self.ed_ending.textChanged.connect(self._style_changed)
        self.sl_bop.valueChanged.connect(self._style_changed)
        self.cb_speech.currentIndexChanged.connect(self._check_speech)
        self.cb_music.currentIndexChanged.connect(self._music_changed)
        self.cb_preset.currentIndexChanged.connect(self._apply_preset)
        return panel

    def _build_preview(self):
        panel = QFrame()
        panel.setObjectName("card")
        panel.setFixedWidth(410)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        self._section(lay, "9:16 preview")
        phone = QFrame()
        phone.setObjectName("phone")
        phone.setFixedSize(380, 660)
        pl = QVBoxLayout(phone)
        pl.setContentsMargins(10, 10, 10, 10)
        self.pv_stack = QStackedWidget()
        self.pv_stack.setFixedSize(360, 640)
        self.pv = QLabel("Preview of the selected short")
        self.pv.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pv.setFixedSize(360, 640)
        self.pv_stack.addWidget(self.pv)
        self.player = None
        if HAVE_MM:
            try:
                self.video = ClickVideo()
                self.video.setFixedSize(360, 640)
                self.video.setToolTip("Click to pause / play")
                self.video.clicked.connect(self.play_preview)
                self.player = QMediaPlayer(self)
                self.audio_out = QAudioOutput(self)
                self.player.setAudioOutput(self.audio_out)
                self.player.setVideoOutput(self.video)
                self.player.positionChanged.connect(self._on_position)
                self.player.durationChanged.connect(self._on_duration)
                self.player.playbackStateChanged.connect(self._on_play_state)
                self.player.mediaStatusChanged.connect(self._on_media_status)
                self.pv_stack.addWidget(self.video)
            except Exception:
                log("media player unavailable:\n" + traceback.format_exc())
                self.player = None
        pl.addWidget(self.pv_stack)
        lay.addWidget(phone, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pv_slider = QSlider(Qt.Orientation.Horizontal)
        self.pv_slider.setRange(0, 1000)
        self.pv_slider.valueChanged.connect(self._slider_changed)
        self.pv_slider.sliderMoved.connect(self._slider_moved)
        lay.addWidget(self.pv_slider)
        self.pv_time = QLabel("")
        self.pv_time.setObjectName("muted")
        self.pv_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.pv_time)
        row = QHBoxLayout()
        self.btn_play = QPushButton("▶ Play preview")
        self.btn_play.setObjectName("primary")
        self.btn_play.setToolTip("Play / pause a quick version of the selected short with sound")
        self.btn_play.clicked.connect(self.play_preview)
        row.addWidget(self.btn_play, 1)
        self.btn_stop = QPushButton("⏹")
        self.btn_stop.setToolTip("Stop and go back to the still preview")
        self.btn_stop.setFixedWidth(48)
        self.btn_stop.clicked.connect(self.stop_preview)
        row.addWidget(self.btn_stop)
        self.btn_play_exp = QPushButton("Open exported")
        self.btn_play_exp.clicked.connect(self.play_selected)
        row.addWidget(self.btn_play_exp)
        lay.addLayout(row)
        row = QHBoxLayout()
        lab = QLabel("Safe zone")
        lab.setObjectName("muted")
        row.addWidget(lab)
        self.cb_safe = QComboBox()
        for k_, v_ in extras.SAFE_NAMES.items():
            self.cb_safe.addItem(v_, k_)
        self.cb_safe.setToolTip("Shows (in red) where TikTok / YouTube / Reels put their buttons and text, "
                                "so your captions don't hide behind them. Preview only.")
        self.cb_safe.currentIndexChanged.connect(self._safe_changed)
        row.addWidget(self.cb_safe, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return panel

    # ------------------------------------------------------------------ settings
    COMBOS = [("length", "cb_len", "medium"), ("speech", "cb_speech", "balanced"), ("language", "cb_lang", ""),
              ("layout", "cb_layout", "auto"), ("style", "cb_style", "beast"), ("pos", "cb_pos", "auto"),
              ("hook", "cb_hook", "auto"), ("quality", "cb_quality", "high"), ("wsound", "cb_wsound", "off"),
              ("hanim", "cb_hanim", "pop"), ("bpos", "cb_bpos", "top-right"), ("dlq", "cb_quality_dl", "1080"),
              ("toplen", "cb_toplen", "medium"), ("hstyle", "cb_hstyle", "outline"), ("flash", "cb_flash", "white"),
              ("look", "cb_look", "normal"), ("sbig", "cb_sbig", "boom"), ("strans", "cb_strans", "whoosh"),
              ("semoji", "cb_semoji", "pop"), ("send", "cb_send", "fahh"), ("focus", "cb_focus", "face"),
              ("bgv", "cb_bgv", "off"), ("memes", "cb_memes", "off"), ("voice", "cb_voice", "male"),
              ("safe", "cb_safe", "off")]
    CHECKS = [("auto", "ck_auto", True), ("translate", "ck_translate", False), ("caps", "ck_caps", True),
              ("emoji", "ck_emoji", True), ("zoom", "ck_zoom", True), ("shake", "ck_shake", True),
              ("sfx", "ck_sfx", True), ("cut", "ck_cut", True), ("bar", "ck_bar", True), ("fps60", "ck_60", False),
              ("chat", "ck_chat", True), ("duck", "ck_duck", True), ("shorts", "ck_shorts", True),
              ("top5", "ck_top5", False), ("reel", "ck_reel", False), ("covers", "ck_covers", True),
              ("fx", "ck_fx", False), ("tags", "ck_tags", False), ("ending", "ck_ending", False),
              ("riser", "ck_riser", False), ("fillers", "ck_fill", False), ("follow", "ck_follow", False),
              ("voicehook", "ck_voice", False), ("post", "ck_post", True)]

    def _load_settings(self):
        s = self.settings
        for key, name, d in self.COMBOS:
            cb = getattr(self, name)
            cb.blockSignals(True)
            i = cb.findData(s.value(key, d))
            cb.setCurrentIndex(i if i >= 0 else max(0, cb.findData(d)))
            cb.blockSignals(False)
        for key, name, d in self.CHECKS:
            ck = getattr(self, name)
            ck.blockSignals(True)
            ck.setChecked(str(s.value(key, d)).lower() in ("true", "1"))
            ck.blockSignals(False)
        self.sp_count.setValue(int(s.value("count", 5)))
        self.sp_topn.setValue(int(s.value("topn", 5)))
        self.ed_brand.setText(str(s.value("brand", "")))
        self.ed_top5.setText(str(s.value("top5_header", "")))
        self.ed_ending.setText(str(s.value("ending_text", "")))
        self.ed_follow.setText(str(s.value("follow_text", "")))
        self.ed_voice.setText(str(s.value("voice_text", "")))
        bgd = str(s.value("bg_folder", "") or "")
        self.bg_folder = bgd if bgd and os.path.isdir(bgd) else None
        md = str(s.value("meme_folder", "") or "")
        self.meme_folder = md if md and os.path.isdir(md) else None
        for cb, folder in ((self.cb_bgv, self.bg_folder), (self.cb_memes, self.meme_folder)):
            if cb.currentData() == "folder" and not folder:
                cb.blockSignals(True)
                cb.setCurrentIndex(cb.findData("off"))
                cb.blockSignals(False)
        self._update_folder_labels()
        self.preview.safe = self.cb_safe.currentData()
        self.sl_bop.setValue(int(s.value("bop", 90)))
        self.sl_mvol.setValue(int(s.value("mvol", 45)))
        try:
            self.custom = json.loads(s.value("custom", "{}") or "{}")
        except Exception:
            self.custom = {}
        lp = s.value("logo", "")
        self._set_logo(lp if lp and os.path.isfile(lp) else None)
        mf = s.value("music_file", "")
        self.music_file = mf if mf and os.path.isfile(mf) else None
        self.cb_music.blockSignals(True)
        i = self.cb_music.findData(s.value("music", "off"))
        self.cb_music.setCurrentIndex(max(0, i))
        if self.cb_music.currentData() == "custom" and not self.music_file:
            self.cb_music.setCurrentIndex(0)
        self.cb_music.blockSignals(False)
        self._update_music_label()
        self._ddir = s.value("ddir", "") or ""
        self.ddir_label.setText(T(f"Saving downloads to: {self.download_dir()}"))
        self._reload_presets()
        geo = s.value("geometry")
        if geo is not None:
            try:
                self.restoreGeometry(geo)
            except Exception:
                pass

    def _save_settings(self):
        s = self.settings
        for key, name, _ in self.COMBOS:
            s.setValue(key, getattr(self, name).currentData())
        for key, name, _ in self.CHECKS:
            s.setValue(key, getattr(self, name).isChecked())
        s.setValue("music", self.cb_music.currentData())
        s.setValue("count", self.sp_count.value())
        s.setValue("topn", self.sp_topn.value())
        s.setValue("brand", self.ed_brand.text())
        s.setValue("top5_header", self.ed_top5.text())
        s.setValue("ending_text", self.ed_ending.text())
        s.setValue("follow_text", self.ed_follow.text())
        s.setValue("voice_text", self.ed_voice.text())
        s.setValue("bg_folder", self.bg_folder or "")
        s.setValue("meme_folder", self.meme_folder or "")
        s.setValue("bop", self.sl_bop.value())
        s.setValue("mvol", self.sl_mvol.value())
        s.setValue("custom", json.dumps(self.custom))
        s.setValue("logo", self.logo_path or "")
        s.setValue("music_file", self.music_file or "")
        s.setValue("ddir", self._ddir or "")
        s.setValue("theme", self.theme)
        s.setValue("geometry", self.saveGeometry())

    def render_settings(self) -> RenderSettings:
        hook = self.cb_hook.currentData()
        speech_on = self.cb_speech.currentData() != "off"
        mus = self.cb_music.currentData()
        if mus == "custom" and not self.music_file:
            mus = "off"
        return RenderSettings(
            layout=self.cb_layout.currentData(),
            facecam=self.manual_facecam,
            caption_style=self.cb_style.currentData(),
            caption_pos=self.cb_pos.currentData(),
            captions=self.ck_caps.isChecked() and speech_on,
            emojis=self.ck_emoji.isChecked(),
            hook=hook != "off",
            hook_full=None if hook in ("auto", "off") else hook == "full",
            zoom=self.ck_zoom.isChecked(),
            shake=self.ck_shake.isChecked(),
            sfx=self.ck_sfx.isChecked(),
            cut_silence=self.ck_cut.isChecked(),
            progress_bar=self.ck_bar.isChecked(),
            fps=60 if self.ck_60.isChecked() else 30,
            quality=self.cb_quality.currentData(),
            custom=dict(self.custom) if self.custom else None,
            logo_path=self.logo_path,
            brand_text=self.ed_brand.text().strip(),
            brand_pos=self.cb_bpos.currentData(),
            brand_opacity=self.sl_bop.value() / 100,
            music=mus,
            music_file=self.music_file,
            music_volume=self.sl_mvol.value() / 100,
            music_duck=self.ck_duck.isChecked(),
            covers=self.ck_covers.isChecked(),
            caption_sound=self.cb_wsound.currentData(),
            hook_anim=self.cb_hanim.currentData(),
            hook_style=self.cb_hstyle.currentData(),
            action_tags=self.ck_tags.isChecked(),
            flash_style=self.cb_flash.currentData(),
            fx_transitions=self.ck_fx.isChecked(),
            look=self.cb_look.currentData(),
            meme_ending=self.ck_ending.isChecked(),
            ending_text=self.ed_ending.text().strip(),
            sfx_big=self.cb_sbig.currentData(),
            sfx_riser=self.ck_riser.isChecked(),
            sfx_transition=self.cb_strans.currentData(),
            sfx_emoji=self.cb_semoji.currentData(),
            sfx_ending=self.cb_send.currentData(),
            crop_focus=self.cb_focus.currentData(),
            bg_video=self.cb_bgv.currentData() if (self.cb_bgv.currentData() != "folder" or self.bg_folder) else "off",
            bg_folder=self.bg_folder,
            memes=self.cb_memes.currentData() if (self.cb_memes.currentData() != "folder" or self.meme_folder)
            else "off",
            meme_folder=self.meme_folder,
            remove_fillers=self.ck_fill.isChecked(),
            follow_popup=self.ck_follow.isChecked(),
            follow_text=self.ed_follow.text().strip(),
            voice_hook=self.ck_voice.isChecked(),
            voice_text=self.ed_voice.text().strip(),
            voice_gender=self.cb_voice.currentData(),
        )

    def export_options(self) -> pipeline.ExportOptions:
        return pipeline.ExportOptions(shorts=self.ck_shorts.isChecked(), top5=self.ck_top5.isChecked(),
                                      top5_n=self.sp_topn.value(), top5_header=self.ed_top5.text().strip(),
                                      top5_len=self.cb_toplen.currentData(), reel=self.ck_reel.isChecked(),
                                      post_text=self.ck_post.isChecked())

    def transcriber(self):
        q = self.cb_speech.currentData()
        if q == "off":
            return None
        key = (q, self.cb_lang.currentData() or None, self.ck_translate.isChecked())
        if self.tx is None or self.tx_key != key:
            self.tx = transcribe.Transcriber(q, key[1], key[2], log=log)
            self.tx_key = key
        self.tx.fillers = self.ck_fill.isChecked()
        return self.tx

    def download_dir(self) -> str:
        return self._ddir if getattr(self, "_ddir", "") and os.path.isdir(self._ddir) else download.default_dir()

    def _check_speech(self, *_):
        if self.cb_speech.currentData() == "off":
            self.speech_badge.setText(T("🔇 Speech AI off"))
            return
        import importlib.util
        try:
            ok = importlib.util.find_spec("faster_whisper") is not None
        except Exception:
            ok = False
        self.speech_badge.setText(T("🎙 Speech AI ready" if ok else "⚠ Captions unavailable"))
        if not ok:
            self.speech_badge.setToolTip("The speech package isn't installed: moments still work, captions are off")

    # ------------------------------------------------------------------ presets
    PRESET_KEYS = ["style", "wsound", "hanim", "layout", "pos", "hook", "bpos", "hstyle", "flash", "look",
                   "sbig", "strans", "semoji", "send"]
    PRESET_CHECKS = ["fx", "tags", "ending", "riser", "zoom", "shake", "emoji", "caps", "sfx", "cut", "bar"]
    BUILTIN_PRESETS = {
        "★ Speed edit (neon)": dict(style="glow", hstyle="glow", hanim="pop", flash="color", look="film",
                                    sbig="auto", strans="whoosh", semoji="magic", send="fahh", wsound="off",
                                    fx=True, tags=True, ending=True, riser=True, zoom=True, shake=True,
                                    emoji=True, caps=True, sfx=True, cut=True, bar=False, custom={},
                                    music="auto"),
        "★ MrBeast": dict(style="beast", hstyle="outline", hanim="pop", flash="white", look="vibrant",
                          sbig="boom", strans="whoosh", semoji="pop", send="fahh", wsound="off",
                          fx=False, tags=False, ending=False, riser=False, zoom=True, shake=True,
                          emoji=True, caps=True, sfx=True, cut=True, bar=True, custom={}),
        "★ Clean": dict(style="clean", hstyle="outline", hanim="pop", flash="off", look="normal",
                        sbig="off", strans="off", semoji="off", send="off", wsound="off",
                        fx=False, tags=False, ending=False, riser=False, zoom=False, shake=False,
                        emoji=False, caps=True, sfx=False, cut=True, bar=False, custom={}),
    }

    def _presets(self) -> dict:
        try:
            return json.loads(self.settings.value("presets", "{}") or "{}")
        except Exception:
            return {}

    def _reload_presets(self, select: str | None = None):
        self.cb_preset.blockSignals(True)
        self.cb_preset.clear()
        self.cb_preset.addItem("(current settings)", "")
        for name in self.BUILTIN_PRESETS:
            self.cb_preset.addItem(name, name)
        for name in sorted(self._presets()):
            self.cb_preset.addItem(name, name)
        i = self.cb_preset.findData(select) if select else 0
        self.cb_preset.setCurrentIndex(max(0, i))
        self.cb_preset.blockSignals(False)

    def _snapshot(self) -> dict:
        d = {}
        for key, name, _ in self.COMBOS:
            if key in self.PRESET_KEYS:
                d[key] = getattr(self, name).currentData()
        for key, name, _ in self.CHECKS:
            if key in self.PRESET_CHECKS:
                d[key] = getattr(self, name).isChecked()
        d.update(custom=self.custom, music=self.cb_music.currentData(), brand=self.ed_brand.text(),
                 ending_text=self.ed_ending.text())
        return d

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Name for this style:")
        name = (name or "").strip().lstrip("★").strip()
        if not ok or not name:
            return
        p = self._presets()
        p[name] = self._snapshot()
        self.settings.setValue("presets", json.dumps(p))
        self._reload_presets(name)
        self.status.setText(T(f"Saved style preset “{name}”."))

    def _apply_preset(self, *_):
        name = self.cb_preset.currentData()
        if not name:
            return
        p = self.BUILTIN_PRESETS.get(name) or self._presets().get(name)
        if not p:
            return
        names_c = {k: n for k, n, _ in self.COMBOS}
        names_k = {k: n for k, n, _ in self.CHECKS}
        for k, v in p.items():
            if k in names_c:
                cb = getattr(self, names_c[k])
                i = cb.findData(v)
                if i >= 0:
                    cb.blockSignals(True)
                    cb.setCurrentIndex(i)
                    cb.blockSignals(False)
            elif k in names_k:
                ck = getattr(self, names_k[k])
                ck.blockSignals(True)
                ck.setChecked(bool(v))
                ck.blockSignals(False)
        m = p.get("music")
        if m and not (m == "custom" and not self.music_file):
            i = self.cb_music.findData(m)
            if i >= 0:
                self.cb_music.blockSignals(True)
                self.cb_music.setCurrentIndex(i)
                self.cb_music.blockSignals(False)
                self._update_music_label()
        if "brand" in p:
            self.ed_brand.blockSignals(True)
            self.ed_brand.setText(p["brand"])
            self.ed_brand.blockSignals(False)
        if "ending_text" in p:
            self.ed_ending.blockSignals(True)
            self.ed_ending.setText(p["ending_text"])
            self.ed_ending.blockSignals(False)
        self.custom = dict(p.get("custom") or {})
        self.status.setText(T(f"Style “{name.lstrip('★ ').strip()}” applied."))
        self._style_changed()

    # ------------------------------------------------------------------ theme & sounds
    def apply_theme(self, name: str):
        self.theme = name if name in THEMES else "dark"
        pal = THEMES[self.theme]
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(pal))
        self.timeline.set_theme(pal)
        self.btn_theme.setText(f"{THEME_ICONS[self.theme]}  {T(THEME_NAMES[self.theme])}")
        for k, act in getattr(self, "theme_actions", {}).items():
            act.setChecked(k == self.theme)
        self.pv.setStyleSheet(f"background:{pal['preview']}; border-radius:22px; color:{pal['muted']};")
        for w in getattr(self, "_shadowed", []):
            try:
                eff = QGraphicsDropShadowEffect(w)
                eff.setBlurRadius(34)
                eff.setOffset(0, 8)
                eff.setColor(QColor(*pal["shadow"]))
                w.setGraphicsEffect(eff)
            except Exception:
                pass

    def set_theme(self, name: str):
        self.apply_theme(name)
        self.settings.setValue("theme", self.theme)

    def toggle_theme(self):
        order = ["dark", "light", "vice"]
        self.set_theme(order[(order.index(self.theme) + 1) % len(order)] if self.theme in order else "dark")

    def open_sound_library(self):
        SoundLibraryDialog(self).exec()

    def _sound_changed(self):
        self.exported = {}
        self._stop_player()

    def customize_style(self):
        dlg = StyleDialog(self, self.custom, self.cb_style.currentData())
        res = dlg.exec()
        if res == 2:
            self.custom = {}
        elif res:
            self.custom = dlg.result_dict()
        else:
            return
        self._style_changed()

    # ------------------------------------------------------------------ extras
    def pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose your logo", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self._set_logo(path)
            self._style_changed()

    def _set_logo(self, path):
        self.logo_path = path
        self.logo_label.setText(f"Logo: {os.path.basename(path)}" if path else "No logo")

    def _music_changed(self, *_):
        if self.cb_music.currentData() == "custom":
            path, _ = QFileDialog.getOpenFileName(self, "Choose a music file", "",
                                                  "Audio (*.mp3 *.wav *.m4a *.aac *.ogg *.flac)")
            if path:
                self.music_file = path
            elif not self.music_file:
                self.cb_music.blockSignals(True)
                self.cb_music.setCurrentIndex(0)
                self.cb_music.blockSignals(False)
        self._update_music_label()
        self.exported = {}

    def _update_music_label(self):
        m = self.cb_music.currentData()
        if m == "custom" and self.music_file:
            self.music_label.setText(f"Music: {os.path.basename(self.music_file)}\n"
                                     "Only use music you have the rights to.")
        elif m == "auto":
            self.music_label.setText(T("Picks a built-in track for each moment: funny, sad piano, epic, phonk "
                                       "or suspense. All made by ViralCut — free to use."))
        elif m and m != "off":
            self.music_label.setText(T("Built-in loop made by ViralCut — free to use."))
        else:
            self.music_label.setText("")

    def pick_download_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Where should downloads go?", self.download_dir())
        if d:
            self._ddir = d
            self.ddir_label.setText(f"Saving downloads to: {d}")

    def load_chat(self):
        start = os.path.dirname(self.path) if self.path else ""
        path, _ = QFileDialog.getOpenFileName(self, "Load a chat replay", start,
                                              "Chat (*.json *.txt *.log);;All files (*)")
        if not path:
            return
        try:
            msgs = chat.load(path)
        except Exception as e:
            QMessageBox.warning(self, APP, f"Couldn't read that chat file:\n{e}")
            return
        if not msgs:
            QMessageBox.warning(self, APP, "No chat messages with times were found in that file.")
            return
        self.chat_path = path
        self.chat_label.setText(f"Chat: {len(msgs):,} messages ✔ — press “Find viral moments” to use it")

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        urls = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
        web = [u.toString() for u in md.urls() if not u.isLocalFile()] if md.hasUrls() else []
        if urls:
            chats = [u for u in urls if u.lower().endswith((".json", ".txt")) and "chat" in u.lower()]
            vids = [u for u in urls if os.path.splitext(u)[1].lower() in VIDEO_EXT]
            if vids:
                self.load(vids[0])
            if chats:
                try:
                    msgs = chat.load(chats[0])
                    if msgs:
                        self.chat_path = chats[0]
                        self.chat_label.setText(f"Chat: {len(msgs):,} messages ✔")
                except Exception:
                    pass
            return
        text = web[0] if web else (md.text() if md.hasText() else "")
        if download.looks_like_url(text):
            self.drop.link.setText(text.strip())
            self.download_link()

    def browse(self):
        start = self.settings.value("last_dir", os.path.expanduser("~"))
        path, _ = QFileDialog.getOpenFileName(self, "Open a video", start,
                                              "Videos (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.ts *.m4v *.wmv);;All files (*)")
        if path:
            self.load(path)

    # ------------------------------------------------------------------ flow
    def _busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _start_worker(self, w, done):
        self.worker = w
        w.progress.connect(lambda f: self.prog.setValue(int(f * 1000)))
        w.status.connect(lambda t: self.status.setText(T(t)))
        w.done.connect(done)
        w.failed.connect(self._failed)
        w.finished.connect(self._refresh_buttons)
        self.prog.setValue(0)
        w.start()
        self._refresh_buttons()

    def download_link(self):
        url = self.drop.link.text().strip()
        if not url:
            return
        if not download.looks_like_url(url):
            QMessageBox.information(self, APP, "That doesn't look like a link. Paste the full address, "
                                               "for example https://www.youtube.com/watch?v=…")
            return
        if self._busy():
            QMessageBox.information(self, APP, "Please wait for the current job to finish (or press Cancel).")
            return
        ok, why = download.available()
        if not ok:
            QMessageBox.warning(self, APP, f"Downloading isn't available: {why}")
            return
        self._stop_player()
        w = Worker(download.download, url, self.download_dir(), self.cb_quality_dl.currentData(),
                   log=log, want_chat=self.ck_chat.isChecked())
        self._start_worker(w, self._downloaded)

    def _downloaded(self, res):
        self.drop.link.setText("")
        self.status.setText(T(f"Downloaded: {os.path.basename(res['path'])}"))
        self.load(res["path"], chat_path=res.get("chat"))

    def load(self, path, chat_path=None):
        if self._busy():
            QMessageBox.information(self, APP, "Please wait for the current job to finish (or press Cancel).")
            return
        if not os.path.isfile(path):
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        try:
            info = ff.probe(path)
        except Exception as e:
            QMessageBox.warning(self, APP, f"Couldn't open this video:\n{e}")
            return
        self._stop_player()
        self.path = path
        self.an = None
        self.exported = {}
        self.manual_facecam = None
        self.cam_label.setText(T("Face cam: auto"))
        self.chat_path = chat_path or chat.sidecar(path)
        if self.chat_path:
            try:
                nmsg = len(chat.load(self.chat_path))
                self.chat_label.setText(f"Chat: {nmsg:,} messages ✔")
            except Exception:
                self.chat_path = None
        if not self.chat_path:
            self.chat_label.setText(T("Chat: none for this video (load a chat file to use it)"))
        self.out_dir = pipeline.shorts_dir(path)
        line = f"{fmt_time(info.duration)[:-2]}  •  {info.width}×{info.height}  •  {info.fps:.0f} fps"
        if not info.has_audio:
            line += "  •  no sound"
        self.drop.set_video(os.path.basename(path), line)
        self._fill_table([])
        self.timeline.set_data(None, 0, [])
        self.pv.setPixmap(QPixmap())
        self.pv.setText(T("Preview of the selected short"))
        self.status.setText(T("Video loaded. Press “Find viral moments”."))
        self._refresh_buttons()
        if self.ck_auto.isChecked():
            self.analyze()

    def analyze(self):
        if not self.path:
            self.browse()
            return
        if self._busy():
            return
        self._save_settings()
        tx = self.transcriber()
        if tx is not None:
            tx.status = lambda s: None
        w = Worker(self._run_analysis, self.path, self.sp_count.value(), self.cb_len.currentData(), tx,
                   self.chat_path, self.ck_chat.isChecked())
        self._start_worker(w, self._analyzed)

    @staticmethod
    def _run_analysis(path, n, length, tx, chat_path, use_chat, progress=None, status=None, cancel=None):
        if tx is not None:
            tx.status = status
        return analyze.Analyzer(path, n, length, tx, progress=progress, status=status, cancel=cancel,
                                log=log, chat_path=chat_path, use_chat=use_chat).run()

    def _analyzed(self, an):
        self.an = an
        self.exported = {}
        self.timeline.set_data(an.curve(), an.info.duration, an.clips, an.curve(which="chat"))
        self._fill_table(an.clips)
        notes = list(an.notes)
        if an.layout.reason:
            notes.insert(0, an.layout.reason)
        if an.chat_count:
            notes.insert(0, f"Used {an.chat_count:,} chat messages")
        self.notes.setText("  •  ".join(notes))
        if an.layout.facecam and not self.manual_facecam:
            self.cam_label.setText(T("Face cam: found automatically ✔"))
        n = len(an.clips)
        self.status.setText(T(f"Found {n} moment{'s' if n != 1 else ''}. Untick the ones you don't want, "
                            f"edit hook titles, then press EXPORT."))
        self.prog.setValue(1000)
        if n:
            self.table.selectRow(0)

    def _failed(self, msg):
        if msg:
            self.status.setText(T("Something went wrong."))
            QMessageBox.warning(self, APP, f"{msg}\n\nDetails are in:\n{os.path.join(data_dir(), 'viralcut.log')}")
        else:
            self.status.setText(T("Cancelled."))
        self.prog.setValue(0)

    def cancel(self):
        if self._busy():
            self.worker.cancel.set()
            self.status.setText(T("Cancelling…"))

    def export(self):
        if self.an is None or self._busy():
            return
        opts = self.export_options()
        if not (opts.shorts or opts.top5 or opts.reel):
            QMessageBox.information(self, APP, "Tick something to make in the Export tab.")
            return
        clips = [(i, c) for i, c in enumerate(self.an.clips) if c.enabled]
        if not clips:
            QMessageBox.information(self, APP, "Tick at least one clip to export.")
            return
        self._save_settings()
        st = self.render_settings()
        tx = self.transcriber() if st.captions else None
        w = ExportWorker(pipeline.export_all, self.an, clips, st, self.out_dir, tx, opts, log=log)
        w.kw["clip_done"] = w.clip_done.emit
        w.clip_done.connect(self._clip_exported)
        self._start_worker(w, self._exported)

    def _clip_exported(self, idx, path):
        self.exported[idx] = path
        it = self.table.item(idx, COL_NUM)
        if it is not None:
            self.table.blockSignals(True)
            it.setText(f"{idx + 1} ✔")
            self.table.blockSignals(False)

    def _exported(self, outs):
        self.prog.setValue(1000)
        vids = [o for o in outs if o.endswith(".mp4")]
        self.status.setText(T(f"Saved {len(vids)} video{'s' if len(vids) != 1 else ''} to {self.out_dir}"))
        box = QMessageBox(self)
        box.setWindowTitle(APP)
        box.setText(f"Done! {len(vids)} video{'s' if len(vids) != 1 else ''} saved"
                    + (f" (+ {len(outs) - len(vids)} cover images)" if len(outs) > len(vids) else "") + ".")
        openb = box.addButton("Open folder", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is openb:
            self.open_folder()

    def toggle_language(self):
        i18n.LANG = "en" if i18n.LANG == "km" else "km"
        self.settings.setValue("lang", i18n.LANG)
        self._apply_language()

    def _apply_language(self):
        i18n.apply(self)
        self.btn_theme.setText(f"{THEME_ICONS[self.theme]}  {T(THEME_NAMES[self.theme])}")
        self.btn_lang.setText("🌐 English" if i18n.LANG == "km" else "🌐 ខ្មែរ")

    def open_watch(self):
        if self.watch_dlg is None:
            self.watch_dlg = WatchDialog(self)
        self.watch_dlg.show()
        self.watch_dlg.raise_()

    def _watch_changed(self):
        on = self.watch_dlg is not None and self.watch_dlg.watching
        self.btn_watch.setText(T("👁 Watching…" if on else "👁 Watch folder…"))

    def open_batch(self):
        if self._busy():
            QMessageBox.information(self, APP, "Please wait for the current job to finish first.")
            return
        BatchDialog(self).exec()

    def open_folder(self):
        d = self.out_dir
        if d and not os.path.isdir(d) and self.path:
            d = os.path.dirname(self.path)
        if d and os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def play_selected(self):
        i = self._current()
        p = self.exported.get(i)
        if p and os.path.isfile(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))
        else:
            self.status.setText(T("Export this clip first, then you can open it here."))

    def _refresh_buttons(self):
        busy = self._busy()
        has = self.an is not None
        self.btn_cancel.setEnabled(busy)
        self.btn_find.setEnabled(not busy)
        self.btn_export.setEnabled(has and not busy)
        self.btn_batch.setEnabled(not busy)
        for b in (self.btn_add, self.btn_del, self.btn_dice, self.btn_all, self.btn_none, self.btn_cam,
                  self.btn_caps, self.btn_play, self.btn_stop):
            b.setEnabled(has and not busy)
        self.drop.browse.setEnabled(not busy)
        self.drop.dl.setEnabled(not busy)

    # ------------------------------------------------------------------ table
    def _fill_table(self, clips):
        self.table.blockSignals(True)
        self.table.setRowCount(len(clips))
        for r, c in enumerate(clips):
            on = QTableWidgetItem()
            on.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            on.setCheckState(Qt.CheckState.Checked if c.enabled else Qt.CheckState.Unchecked)
            self.table.setItem(r, COL_ON, on)
            num = QTableWidgetItem(f"{r + 1}" + (" ✔" if r in self.exported else ""))
            sc = QTableWidgetItem(str(c.score))
            if c.chat:
                sc.setToolTip(f"Chat hype: {int(c.chat * 100)}%")
            st = QTableWidgetItem(fmt_time(c.start))
            en = QTableWidgetItem(fmt_time(c.end))
            ln = QTableWidgetItem(f"{c.length:.0f}s")
            ti = QTableWidgetItem(c.title)
            kd = QTableWidgetItem(T(style.KIND_LABEL.get(c.kind, c.kind)) + (" 💬" if c.chat >= 0.5 else "")
                                  + (" ✏" if c.captions is not None else ""))
            for it in (num, sc, ln, kd):
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            for it in (num, sc, st, en, ln):
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            for col, it in ((COL_NUM, num), (COL_SCORE, sc), (COL_START, st), (COL_END, en),
                            (COL_LEN, ln), (COL_TITLE, ti), (COL_KIND, kd)):
                self.table.setItem(r, col, it)
        self.table.blockSignals(False)
        self.timeline.update()

    def _current(self) -> int:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return rows[0].row() if rows else -1

    def _select_row(self, i):
        self.table.selectRow(i)

    def _selection_changed(self):
        i = self._current()
        self.timeline.selected = i
        self.timeline.update()
        self._stop_player()
        self.pv_slider.blockSignals(True)
        self.pv_slider.setValue(0)
        self.pv_slider.blockSignals(False)
        self._request_preview(default_time=True)

    def _cell_double(self, row, col):
        if col in (COL_NUM, COL_SCORE, COL_LEN, COL_KIND) and row in self.exported:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.exported[row]))

    def _item_changed(self, item):
        if self.an is None:
            return
        r, col = item.row(), item.column()
        if r >= len(self.an.clips):
            return
        c = self.an.clips[r]
        if col == COL_ON:
            c.enabled = item.checkState() == Qt.CheckState.Checked
            self.timeline.update()
            return
        if col not in (COL_TITLE, COL_START, COL_END):
            return
        if col == COL_TITLE:
            c.title = item.text().strip()
        else:
            v = parse_time(item.text())
            dur = self.an.info.duration
            if v is not None:
                if col == COL_START:
                    c.start = round(min(max(0.0, v), c.end - 3), 2)
                else:
                    c.end = round(max(min(dur, v), c.start + 3), 2)
                if not (c.start <= c.peak <= c.end):
                    c.peak = (c.start + c.end) / 2
                c.hits = analyze.find_hits(self._jump(), self.an.db, c.start, c.end)
            QTimer.singleShot(0, lambda row=r: self._update_row(row))
            self.timeline.update()
        self.exported.pop(r, None)
        self._stop_player()
        self.preview_timer.start(250)

    def _update_row(self, r):
        if self.an is None or r >= len(self.an.clips) or r >= self.table.rowCount():
            return
        c = self.an.clips[r]
        self.table.blockSignals(True)
        for col, txt in ((COL_START, fmt_time(c.start)), (COL_END, fmt_time(c.end)),
                         (COL_LEN, f"{c.length:.0f}s"), (COL_NUM, f"{r + 1}")):
            it = self.table.item(r, col)
            if it is not None:
                it.setText(txt)
        self.table.blockSignals(False)

    def _jump(self):
        if not hasattr(self.an, "_jump"):
            db = self.an.db
            from scipy.ndimage import minimum_filter1d
            w = int(1.2 / analyze.HOP)
            prev = np.roll(minimum_filter1d(db, size=w, mode="nearest"), w // 2 + 1)
            prev[:w] = db[:w].min() if len(db) else 0
            self.an._jump = np.clip((db - prev - 10.0) / 10.0, 0, 2.5).astype(np.float32)
        return self.an._jump

    def _tick_all(self, on):
        if self.an is None:
            return
        for c in self.an.clips:
            c.enabled = on
        self._fill_table(self.an.clips)

    def add_clip(self):
        if self.an is None:
            return
        i = self._current()
        t = self.an.clips[i].end + 20 if i >= 0 else self.an.info.duration / 2
        self.add_clip_at(min(t, self.an.info.duration - 5))

    def add_clip_at(self, t):
        if self.an is None:
            return
        lmin, lmax, target = analyze.LENGTHS[self.cb_len.currentData()]
        dur = self.an.info.duration
        start = max(0.0, t - target * 0.5)
        end = min(dur, start + target)
        start = max(0.0, end - target)
        c = Clip(round(start, 2), round(end, 2), peak=t, score=0, kind="hype",
                 title=style.pick_hook("hype", start), manual=True)
        c.hits = analyze.find_hits(self._jump(), self.an.db, c.start, c.end)
        self.an.clips.append(c)
        self._fill_table(self.an.clips)
        self.table.selectRow(len(self.an.clips) - 1)

    def remove_clip(self):
        i = self._current()
        if self.an is None or i < 0:
            return
        del self.an.clips[i]
        self.exported = {}
        self._fill_table(self.an.clips)
        if self.an.clips:
            self.table.selectRow(min(i, len(self.an.clips) - 1))
        else:
            self.pv.setPixmap(QPixmap())

    def new_title(self):
        i = self._current()
        if self.an is None or i < 0:
            return
        c = self.an.clips[i]
        opts = style.HOOKS.get(c.kind, style.HOOKS["hype"]) + style.HOOKS["hype"]
        try:
            k = opts.index(c.title)
        except ValueError:
            k = -1
        c.title = opts[(k + 1) % len(opts)]
        self.table.blockSignals(True)
        self.table.item(i, COL_TITLE).setText(c.title)
        self.table.blockSignals(False)
        self.exported.pop(i, None)
        self._request_preview()

    def edit_captions(self):
        i = self._current()
        if self.an is None or i < 0:
            return
        c = self.an.clips[i]
        if not c.words and c.captions is None:
            tx = self.transcriber()
            if tx is None:
                QMessageBox.information(self, APP, "Turn on Speech AI in the Moments tab to get captions.")
                return
            self.status.setText(T("Listening to the words for this clip…"))
            QApplication.processEvents()
            try:
                analyze.ensure_words(c, self.an.info.path, tx)
            except Exception as e:
                QMessageBox.warning(self, APP, f"Couldn't get the words:\n{e}")
                return
        dlg = CaptionDialog(self, c, self.cb_style.currentData(), self.ck_emoji.isChecked())
        if not dlg.exec():
            return
        c.captions = None if dlg.reset else dlg.lines
        self.exported.pop(i, None)
        self._fill_table(self.an.clips)
        self.table.selectRow(i)
        self.status.setText(T("Captions reset to automatic." if dlg.reset else "Captions updated."))

    # ------------------------------------------------------------------ face cam
    def set_facecam(self):
        if self.an is None:
            return
        i = max(0, self._current())
        t = self.an.clips[i].peak if self.an.clips else self.an.info.duration / 2
        img = ff.grab_frame(self.an.info.path, t, width=1280)
        if img is None:
            QMessageBox.warning(self, APP, "Couldn't read a frame from the video.")
            return
        dlg = FacecamDialog(self, img, self.manual_facecam or self.an.layout.facecam)
        if dlg.exec():
            if dlg.reset_auto:
                self.manual_facecam = None
                self.cam_label.setText("Face cam: auto" + (" (found ✔)" if self.an.layout.facecam else " (not found)"))
            elif dlg.result_rect:
                self.manual_facecam = tuple(round(v, 4) for v in dlg.result_rect)
                self.cam_label.setText(T("Face cam: set by you ✔"))
                if self.cb_layout.currentData() in ("auto", "fit", "fill"):
                    self.cb_layout.setCurrentIndex(self.cb_layout.findData("split"))
            self.exported = {}
            self._request_preview()

    # ------------------------------------------------------------------ preview
    def _style_changed(self, *a):
        self.exported = {}
        self._stop_player()
        self.preview_timer.start(200)

    def _update_folder_labels(self):
        n = len(extras.list_files(self.bg_folder, extras.VIDEO_EXT)) if self.bg_folder else 0
        self.bg_label.setText(f"{self.bg_folder}  ({n} videos)" if self.bg_folder else
                              "Built-in works without any files. Or choose a folder of your own clips.")
        if self.meme_folder:
            ni = len(extras.list_files(self.meme_folder, extras.IMAGE_EXT))
            ns = len(extras.list_files(self.meme_folder, extras.SOUND_EXT))
            self.meme_label.setText(f"{self.meme_folder}  ({ni} images, {ns} sounds)")
        else:
            self.meme_label.setText(T("Built-in stickers work without any files."))

    def pick_bg_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with satisfying videos", self.bg_folder or "")
        if d:
            self.bg_folder = d
            self._update_folder_labels()
            if self.cb_bgv.currentData() != "folder":
                self.cb_bgv.setCurrentIndex(self.cb_bgv.findData("folder"))
            else:
                self._style_changed()
        return bool(d)

    def pick_meme_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with meme images and sounds", self.meme_folder or "")
        if d:
            self.meme_folder = d
            self._update_folder_labels()
            if self.cb_memes.currentData() != "folder":
                self.cb_memes.setCurrentIndex(self.cb_memes.findData("folder"))
            else:
                self._style_changed()
        return bool(d)

    def _bg_changed(self, *a):
        if self.cb_bgv.currentData() == "folder" and not self.bg_folder and not self.pick_bg_folder():
            self.cb_bgv.blockSignals(True)
            self.cb_bgv.setCurrentIndex(self.cb_bgv.findData("builtin"))
            self.cb_bgv.blockSignals(False)
        self._style_changed()

    def _memes_changed(self, *a):
        if self.cb_memes.currentData() == "folder" and not self.meme_folder and not self.pick_meme_folder():
            self.cb_memes.blockSignals(True)
            self.cb_memes.setCurrentIndex(self.cb_memes.findData("builtin"))
            self.cb_memes.blockSignals(False)
        self._style_changed()

    def _safe_changed(self, *a):
        self.preview.safe = self.cb_safe.currentData()
        self._stop_player()
        self.preview_timer.start(100)

    def _request_preview(self, default_time: bool = False):
        i = self._current()
        if self.an is None or i < 0 or i >= len(self.an.clips):
            return
        t = None
        if not default_time and self.preview_dur > 0 and self.pv_slider.value() > 0:
            t = self.pv_slider.value() / 1000 * self.preview_dur
        self.preview_rid += 1
        self.preview.request(self.preview_rid, self.an.info, self.an.clips[i], self.render_settings(),
                             self.an.layout, self.an.db, t)

    def _preview_ready(self, rid, qimg, t, dur):
        if rid != self.preview_rid:
            return
        self.preview_dur = dur
        pm = QPixmap.fromImage(qimg).scaled(self.pv.width(), self.pv.height(),
                                            Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
        self.pv.setPixmap(pm)
        self.pv_slider.blockSignals(True)
        self.pv_slider.setValue(int(1000 * t / max(0.01, dur)))
        self.pv_slider.blockSignals(False)
        self.pv_time.setText(f"{fmt_time(t)} / {fmt_time(dur)}")

    def _video_mode(self) -> bool:
        return self.player is not None and self.pv_stack.currentIndex() == 1

    def _slider_changed(self, v):
        if not self._video_mode():
            self.preview_timer.start(160)

    def _slider_moved(self, v):
        if self._video_mode() and self.play_duration > 0:
            self.player.setPosition(int(v / 1000 * self.play_duration))

    def _play_key(self, i, c, st):
        return repr((i, c.start, c.end, c.peak, c.title, c.captions, len(c.words), st))

    def play_preview(self):
        """Play / pause / resume the preview video (renders it first if needed)."""
        if self._video_mode():
            state = self.player.playbackState()
            if state == QMediaPlayer.PlaybackState.PlayingState:
                self.player.pause()
                return
            if self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.player.setPosition(0)
            self.player.play()
            return
        i = self._current()
        if self.an is None or i < 0 or self._busy():
            return
        if self.player is None:
            self.status.setText(T("In-app playback isn't available here; exporting and opening works."))
            return
        c = copy.deepcopy(self.an.clips[i])
        st = self.render_settings()
        key = self._play_key(i, c, st)
        if key == self.play_key and self.play_tmp and os.path.isfile(self.play_tmp):
            self._play_ready(self.play_tmp)          # same clip + settings: no need to render again
            return
        self._release_player()
        self.play_counter += 1
        self.play_tmp = os.path.join(tempfile.gettempdir(),
                                     f"viralcut_preview_{os.getpid()}_{self.play_counter}.mp4")
        self.play_key = key
        tx = self.transcriber() if st.captions else None
        self.btn_play.setText(T("⏳ Rendering…"))
        w = Worker(_quick_render, self.an.info, c, st, self.an.layout, self.an.db, self.play_tmp, tx)
        w.failed.connect(lambda *_: self.btn_play.setText(T("▶ Play preview")))
        self._start_worker(w, self._play_ready)

    def _play_ready(self, path):
        self.prog.setValue(1000)
        self.status.setText(T("Playing preview (lower quality than the export). Click the video to pause."))
        if self.player is None or not os.path.isfile(path):
            self.btn_play.setText(T("▶ Play preview"))
            return
        self.pv_stack.setCurrentIndex(1)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()
        self.btn_play.setText(T("⏸ Pause"))

    def _on_play_state(self, state):
        if not self._video_mode():
            self.btn_play.setText(T("▶ Play preview"))
        elif state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play.setText(T("⏸ Pause"))
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.btn_play.setText(T("▶ Resume"))
        else:
            self.btn_play.setText(T("↻ Replay"))

    def _on_media_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self._video_mode():
            self.btn_play.setText(T("↻ Replay"))

    def _on_duration(self, ms):
        self.play_duration = max(0, int(ms))

    def _on_position(self, ms):
        if not self._video_mode() or self.play_duration <= 0:
            return
        if not self.pv_slider.isSliderDown():
            self.pv_slider.blockSignals(True)
            self.pv_slider.setValue(int(1000 * ms / self.play_duration))
            self.pv_slider.blockSignals(False)
        self.pv_time.setText(f"{fmt_time(ms / 1000)} / {fmt_time(self.play_duration / 1000)}")

    def stop_preview(self):
        self._stop_player()
        self._request_preview()

    def _release_player(self):
        """Stop and let go of the preview file (Windows locks files that are playing)."""
        if self.player is not None:
            try:
                self.player.stop()
                self.player.setSource(QUrl())
            except Exception:
                pass

    def _stop_player(self):
        if self.player is not None:
            try:
                self.player.stop()
            except Exception:
                pass
        self.pv_stack.setCurrentIndex(0)
        self.btn_play.setText(T("▶ Play preview"))

    def _cleanup_previews(self):
        self._release_player()
        import glob as _glob
        for f in _glob.glob(os.path.join(tempfile.gettempdir(), f"viralcut_preview_{os.getpid()}_*.mp4")):
            try:
                os.remove(f)
            except OSError:
                pass

    def closeEvent(self, e):
        if self._busy():
            if QMessageBox.question(self, APP, T("A job is still running. Quit anyway?")) != \
                    QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.worker.cancel.set()
            self.worker.wait(5000)
        if self.watch_dlg is not None:
            if self.watch_dlg.worker and self.watch_dlg.worker.isRunning():
                if QMessageBox.question(self, APP, T("Watch folder is making shorts right now. Quit anyway?")) != \
                        QMessageBox.StandardButton.Yes:
                    e.ignore()
                    return
            self.watch_dlg.shutdown()
        self._stop_player()
        self._cleanup_previews()
        self._save_settings()
        self.preview.stop()
        self.preview.wait(3000)
        e.accept()


def _excepthook(t, v, tb):
    msg = "".join(traceback.format_exception(t, v, tb))
    log("crash:\n" + msg)
    try:
        QMessageBox.critical(None, APP, f"Unexpected error:\n{v}\n\nDetails saved to:\n"
                                        f"{os.path.join(data_dir(), 'viralcut.log')}")
    except Exception:
        pass


def main():
    sys.excepthook = _excepthook
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ViralCut.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setStyle("Fusion")
    if sys.platform == "darwin":
        f = QFont(".AppleSystemUIFont", 13)
    else:
        f = QFont("Segoe UI", 10)
    app.setFont(f)
    app.setStyleSheet(STYLE_SHEET)
    ico = ff.asset("icon.ico")
    if os.path.isfile(ico):
        app.setWindowIcon(QIcon(ico))
    w = Main()
    w.show()
    args = [a for a in sys.argv[1:] if os.path.isfile(a)]
    if args:
        QTimer.singleShot(300, lambda: w.load(args[0]))
    try:
        ff.tool("ffmpeg")
        ff.tool("ffprobe")
    except FileNotFoundError as e:
        QMessageBox.critical(w, APP, str(e))
    threading.Thread(target=ff.best_encoder, daemon=True).start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
