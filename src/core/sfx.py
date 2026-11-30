"""Synthesised edit sound effects - every sound is generated in code, no sample files needed."""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

SR = 48000
_rng = np.random.default_rng(7)
_cache: dict = {}


def _norm(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return (x * (peak / m)).astype(np.float32) if m > 0 else x.astype(np.float32)


def whoosh(d: float = 0.55) -> np.ndarray:
    n = int(SR * d)
    noise = _rng.standard_normal(n).astype(np.float32)
    out = np.zeros(n, np.float32)
    block = 256
    zi = None
    for i in range(0, n, block):
        p = i / n
        fc = 300 + 5200 * np.sin(np.pi * p) ** 2           # sweep up then down
        b, a = butter(2, [max(60, fc * 0.55) / (SR / 2), min(0.95, fc * 1.6 / (SR / 2))], "band")
        if zi is None or len(zi) != max(len(a), len(b)) - 1:
            zi = np.zeros(max(len(a), len(b)) - 1)
        y, zi = lfilter(b, a, noise[i:i + block], zi=zi)
        out[i:i + block] = y
    t = np.linspace(0, 1, n)
    env = np.sin(np.pi * t) ** 1.6 * (1 - 0.3 * t)
    return _norm(out * env, 0.8)


def pop(d: float = 0.11) -> np.ndarray:
    n = int(SR * d)
    t = np.arange(n) / SR
    f = 380 + 1100 * np.exp(-t / 0.018)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-t / 0.03)
    click = np.zeros(n)
    click[:60] = _rng.standard_normal(60) * np.linspace(1, 0, 60) * 0.5
    return _norm(x + click, 0.85)


def boom(d: float = 1.1) -> np.ndarray:
    n = int(SR * d)
    t = np.arange(n) / SR
    f = 40 + 90 * np.exp(-t / 0.08)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t / 0.32) * np.minimum(1, t / 0.004)
    sos = butter(4, 900 / (SR / 2), "low", output="sos")
    hit = sosfilt(sos, _rng.standard_normal(n)) * np.exp(-t / 0.035) * 0.9
    x = np.tanh(2.2 * (body + hit))
    return _norm(x, 0.95)


def ding(d: float = 1.0) -> np.ndarray:
    n = int(SR * d)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 1568 * t) + 0.45 * np.sin(2 * np.pi * 3136 * t)
         + 0.18 * np.sin(2 * np.pi * 4704 * t)) * np.exp(-t / 0.28) * np.minimum(1, t / 0.002)
    return _norm(x, 0.7)


def key(seed: int = 0) -> np.ndarray:
    """Mechanical keyboard key: press click + softer release click."""
    r = np.random.default_rng(100 + seed)
    n = int(SR * 0.11)
    out = np.zeros(n)
    for t0, g, lo, hi in ((0.0, 1.0, 1800, 7000), (0.045 + 0.01 * r.random(), 0.45, 1200, 5000)):
        i = int(t0 * SR)
        m = int(0.03 * SR)
        tt = np.arange(m) / SR
        b, a = butter(2, [lo / (SR / 2), hi / (SR / 2)], "band")
        click = lfilter(b, a, r.standard_normal(m)) * np.exp(-tt / 0.004)
        thump = np.sin(2 * np.pi * (180 + 120 * r.random()) * tt) * np.exp(-tt / 0.012) * 0.5
        out[i:i + m] += g * (click + thump)
    return _norm(out, 0.8)


def click() -> np.ndarray:
    """Short UI 'pop click' / tap."""
    n = int(SR * 0.05)
    t = np.arange(n) / SR
    f = 900 + 700 * np.exp(-t / 0.006)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.012)
    x[:40] += _rng.standard_normal(40) * np.linspace(0.6, 0, 40)
    return _norm(x, 0.8)


def cling() -> np.ndarray:
    """Bright glassy 'cling'."""
    n = int(SR * 0.45)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 2637 * t) + 0.55 * np.sin(2 * np.pi * 3951 * t) * np.exp(-t / 0.08)
         + 0.3 * np.sin(2 * np.pi * 5274 * t) * np.exp(-t / 0.05)) * np.exp(-t / 0.16)
    x *= np.minimum(1, t / 0.001)
    return _norm(x, 0.7)


def _bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo / (SR / 2), min(hi, SR / 2 - 200) / (SR / 2)], "band", output="sos"), x)


def _reverb(x, seconds=1.2, damp=3500, mix=0.35, seed=5):
    """Cheap reverb: convolve with decaying filtered noise."""
    r = np.random.default_rng(seed)
    n = int(SR * seconds)
    ir = r.standard_normal(n) * np.exp(-np.arange(n) / (SR * seconds / 5))
    ir = sosfilt(butter(2, damp / (SR / 2), "low", output="sos"), ir)
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
    from scipy.signal import fftconvolve
    wet = fftconvolve(x, ir)
    wet = np.pad(wet, (0, max(0, len(x) + n - len(wet))))[: len(x) + n]
    dry = np.concatenate([x, np.zeros(n)])
    return dry * (1 - mix) + wet * mix * 3


def magic() -> np.ndarray:
    """Magic reveal: rising sparkly chime arpeggio + shimmer."""
    n = int(SR * 1.6)
    t = np.arange(n) / SR
    out = np.zeros(n)
    notes = [1046.5, 1318.5, 1568.0, 2093.0, 2637.0, 3136.0]   # C6 E6 G6 C7 E7 G7
    for k, f in enumerate(notes):
        i = int(k * 0.045 * SR)
        tt = t[: n - i]
        tone = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2.01 * tt)) * np.exp(-tt / 0.55)
        out[i:] += tone * np.minimum(1, tt / 0.003) * (0.9 - 0.08 * k)
    shimmer = _bp(_rng.standard_normal(n), 5000, 14000) * np.exp(-t / 0.35) * (0.5 + 0.5 * np.sin(2 * np.pi * 22 * t))
    out += 0.25 * shimmer
    sw = _bp(_rng.standard_normal(n), 1500, 7000) * np.exp(-((t - 0.05) / 0.06) ** 2) * 0.3
    return _norm(_reverb(out + sw, 1.0, 6000, 0.3)[: int(SR * 2.2)], 0.8)


def riser(d: float = 1.6) -> np.ndarray:
    """Metallic riser: rising, brightening noise + inharmonic sweep, cut at the end (hit on the beat)."""
    n = int(SR * d)
    t = np.arange(n) / SR
    p = t / d
    noise = _rng.standard_normal(n)
    out = np.zeros(n)
    block = 512
    zi = None
    for i in range(0, n, block):
        fc = 300 * (20 ** (i / n))
        b, a = butter(2, [fc * 0.6 / (SR / 2), min(0.95, fc * 1.8 / (SR / 2))], "band")
        if zi is None:
            zi = np.zeros(4)
        y, zi = lfilter(b, a, noise[i:i + block], zi=zi)
        out[i:i + block] = y
    f = 180 * (8 ** p)
    ph = 2 * np.pi * np.cumsum(f) / SR
    metal = np.sin(ph) * np.sin(ph * 1.414) + 0.6 * np.sin(ph * 2.31) * np.sin(ph * 3.07)
    trem = 1 + 0.25 * np.sin(2 * np.pi * (4 + 18 * p) * t)
    x = (0.8 * out / (np.abs(out).max() + 1e-9) + 0.22 * metal) * (p ** 2.2) * trem
    x[-120:] *= np.linspace(1, 0, 120)
    return _norm(x, 0.85)


def camera() -> np.ndarray:
    """Camera shutter: two mechanical clicks."""
    n = int(SR * 0.3)
    out = np.zeros(n)
    for t0, g in ((0.0, 1.0), (0.085, 0.7)):
        i = int(t0 * SR)
        m = int(0.05 * SR)
        tt = np.arange(m) / SR
        clk = _bp(_rng.standard_normal(m), 2000, 9000) * np.exp(-tt / 0.005)
        thunk = np.sin(2 * np.pi * 140 * tt) * np.exp(-tt / 0.018) * 0.6
        out[i:i + m] += g * (clk + thunk)
    return _norm(_reverb(out, 0.25, 7000, 0.15)[: int(SR * 0.45)], 0.85)


def explosion(d: float = 2.6) -> np.ndarray:
    n = int(SR * d)
    t = np.arange(n) / SR
    crack = _rng.standard_normal(n) * np.exp(-t / 0.04)
    body = np.zeros(n)
    noise = _rng.standard_normal(n)
    block = 1024
    zi = np.zeros(2)
    for i in range(0, n, block):
        fc = 300 + 3200 * np.exp(-i / SR / 0.35)
        b, a = butter(2, fc / (SR / 2), "low")
        y, zi = lfilter(b, a, noise[i:i + block], zi=zi)
        body[i:i + block] = y
    body *= np.exp(-t / 0.7) * np.minimum(1, t / 0.01)
    f = 30 + 50 * np.exp(-t / 0.1)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.55)
    crackle = np.zeros(n)
    idx = _rng.integers(int(0.05 * SR), int(1.6 * SR), 140)
    crackle[idx] = _rng.standard_normal(140) * np.exp(-idx / SR / 0.6)
    crackle = _bp(crackle, 800, 6000)
    x = np.tanh(1.8 * (0.6 * crack + 1.4 * body / (np.abs(body).max() + 1e-9) + 0.9 * sub + 2.5 * crackle))
    return _norm(x, 0.95)


def vineboom() -> np.ndarray:
    """Deep 'bwoom' with a room tail (vine-boom style)."""
    n = int(SR * 1.0)
    t = np.arange(n) / SR
    f = 52 + 30 * np.exp(-t / 0.05)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)) * np.exp(-t / 0.42) * np.minimum(1, t / 0.006)
    x = np.tanh(2.0 * x)
    return _norm(_reverb(x, 1.4, 1800, 0.4)[: int(SR * 2.0)], 0.95)


def fahh() -> np.ndarray:
    """Synthesised 'FAHHH' voice: /f/ hiss into an 'ah' vowel (formant synthesis)."""
    d = 1.5
    n = int(SR * d)
    t = np.arange(n) / SR
    f0 = 170 + 30 * np.exp(-t / 0.25) - 20 * (t / d)
    f0 = f0 * (1 + 0.006 * np.sin(2 * np.pi * 5.5 * t))
    ph = np.cumsum(f0) / SR
    glottal = 2 * (ph % 1.0) - 1
    glottal = lfilter([1, -0.97], [1], glottal)          # brighter source
    glottal += 0.08 * _rng.standard_normal(n)            # breathiness
    vowel = np.zeros(n)
    for fc, bw, g in ((780, 110, 1.0), (1180, 130, 0.65), (2550, 200, 0.3), (3400, 260, 0.15)):
        vowel += g * _bp(glottal, fc - bw, fc + bw, 2)
    fric_n = int(0.16 * SR)
    hiss = _bp(_rng.standard_normal(n), 2500, 9000) * 0.5
    env_f = np.zeros(n)
    env_f[:fric_n] = np.linspace(0.3, 1, fric_n)
    env_f[fric_n:fric_n + 1200] = np.linspace(1, 0, 1200)
    env_v = np.clip((t - 0.12) / 0.06, 0, 1) * np.clip((d - t) / 0.45, 0, 1)
    x = hiss * env_f + vowel / (np.abs(vowel).max() + 1e-9) * env_v
    return _norm(_reverb(x, 0.5, 5000, 0.12)[:n + int(0.3 * SR)], 0.85)


def typing() -> np.ndarray:
    """A short burst of keyboard typing (for previews)."""
    n = int(SR * 1.2)
    out = np.zeros(n)
    t = 0.0
    k = 0
    while t < 1.05:
        s = key(k % 5)
        i = int(t * SR)
        m = min(len(s), n - i)
        out[i:i + m] += s[:m] * (0.7 + 0.3 * ((k * 7) % 3) / 2)
        t += 0.07 + 0.05 * ((k * 13) % 5) / 4
        k += 1
    return _norm(out, 0.8)


# ---------------------------------------------------------------- 1.4: viral meme sounds
def _voice(f0, formants, n, breath=0.02, bright=None):
    """Additive voice: harmonics of f0 weighted by a formant envelope (clean, like a real voice)."""
    ph = 2 * np.pi * np.cumsum(f0) / SR
    out = np.zeros(n)
    fmean = float(np.mean(f0))
    for k in range(1, int(5200 / max(60.0, fmean)) + 1):
        fk = k * f0
        amp = np.zeros(n)
        for fc, bw, g in formants:
            amp += g / (1 + ((fk - fc) / (bw * 1.6)) ** 2)
        amp *= 1.0 / (1 + (fk / 3000.0) ** 2) + 0.15 / k
        out += amp * np.sin(k * ph)
    if breath:
        out += breath * np.abs(out).max() * _bp(_rng.standard_normal(n), 600, 6000)
    return out / (np.abs(out).max() + 1e-9)


def huh() -> np.ndarray:
    """'HUH?' - breathy h into a short vowel with a rising, questioning pitch."""
    d = 0.5
    n = int(SR * d)
    t = np.arange(n) / SR
    v0 = 0.07
    f0 = 122 + 58 * np.clip((t - v0) / 0.3, 0, 1) ** 1.4
    vowel = _voice(f0, ((640, 90, 1.0), (1190, 120, 0.7), (2390, 180, 0.28), (3300, 250, 0.12)), n, 0.03)
    env_v = np.clip((t - v0) / 0.03, 0, 1) * np.clip((0.4 - t) / 0.08, 0, 1)
    hiss = _bp(_rng.standard_normal(n), 900, 4000) * np.clip(1 - np.abs(t - 0.045) / 0.045, 0, 1) * 0.35
    return _norm(_reverb(vowel * env_v + hiss, 0.35, 5000, 0.1)[:n + int(0.15 * SR)], 0.85)


def bruh() -> np.ndarray:
    """'BRUH' - b burst, rolled r into a low, falling, unimpressed vowel."""
    d = 0.62
    n = int(SR * d)
    t = np.arange(n) / SR
    f0 = 152 - 34 * np.clip(t / 0.5, 0, 1) + 3 * np.sin(2 * np.pi * 7 * t)
    # r -> uh: third formant rises out of the r dip
    ramp = np.clip((t - 0.03) / 0.09, 0, 1)
    a = _voice(f0, ((480, 90, 1.0), (1150, 120, 0.6), (1650, 150, 0.45)), n, 0.02)
    b = _voice(f0, ((660, 90, 1.0), (1160, 120, 0.65), (2450, 180, 0.25), (3400, 250, 0.1)), n, 0.02)
    voice = a * (1 - ramp) + b * ramp
    env = np.clip(t / 0.012, 0, 1) * np.clip((0.55 - t) / 0.12, 0, 1)
    burst = _bp(_rng.standard_normal(n), 100, 1500) * np.exp(-t / 0.008) * 0.6
    return _norm(_reverb(voice * env + burst, 0.3, 4500, 0.08)[:n + int(0.12 * SR)], 0.85)


def punch() -> np.ndarray:
    """Cartoon / movie punch: swish, pitch-dropping smack and a sub thump."""
    n = int(SR * 0.65)
    t = np.arange(n) / SR
    swish = _bp(_rng.standard_normal(n), 1800, 7000) * np.exp(-t / 0.03) * 0.7
    f = 60 + 950 * np.exp(-t / 0.035)
    smack = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.09)
    sub = np.sin(2 * np.pi * 44 * t) * np.minimum(1, t / 0.01) * np.exp(-t / 0.22)
    crack = _bp(_rng.standard_normal(n), 700, 5500) * np.minimum(1, t / 0.01) * np.exp(-t / 0.12) * 0.55
    x = np.tanh(2.6 * (0.9 * smack + 1.0 * sub + swish + crack))
    return _norm(x, 0.95)


def cash() -> np.ndarray:
    """Cash register 'ka-CHING': drawer clunk, bell, coin jingle."""
    n = int(SR * 1.3)
    t = np.arange(n) / SR
    out = np.zeros(n)
    r = np.random.default_rng(21)
    for t0, g in ((0.0, 1.0), (0.05, 0.7), (0.11, 0.5)):           # mechanical clicks
        i = int(t0 * SR)
        m = int(0.03 * SR)
        out[i:i + m] += _bp(r.standard_normal(m), 1500, 9000) * np.exp(-np.arange(m) / (0.006 * SR)) * g
    i0 = int(0.17 * SR)                                            # the bell
    tb = np.arange(n - i0) / SR
    bell = np.zeros(n - i0)
    for f, g, dcy in ((2100, 1.0, 0.55), (4520, 0.45, 0.35), (4804, 0.55, 0.4), (5230, 0.35, 0.3),
                      (5490, 0.3, 0.28), (6870, 0.15, 0.2)):
        bell += g * np.sin(2 * np.pi * f * tb + r.random() * 6) * np.exp(-tb / dcy)
    out[i0:] += bell * 0.6 * np.minimum(1, tb / 0.002)[: n - i0]
    for k in range(9):                                             # coins
        i = int((0.2 + 0.05 * k + 0.02 * r.random()) * SR)
        m = int(0.12 * SR)
        if i + m >= n:
            break
        tc = np.arange(m) / SR
        f = 5200 + 2600 * r.random()
        out[i:i + m] += np.sin(2 * np.pi * f * tc) * np.exp(-tc / 0.03) * (0.25 - 0.02 * k)
    slide = _bp(r.standard_normal(n), 800, 5000) * np.clip(1 - np.abs(t - 0.75) / 0.12, 0, 1) * 0.2
    slide += _bp(r.standard_normal(n), 300, 9000) * np.clip(t / 0.02, 0, 1) * np.exp(-t / 0.35) * 0.12
    return _norm(out + slide, 0.85)


def _brass(f, d, gain=1.0):
    n = int(SR * d)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for det in (-0.004, 0.0, 0.005):
        ph = np.cumsum(f * (1 + det) * (1 + 0.004 * np.sin(2 * np.pi * 5 * t))) / SR
        x += 2 * (ph % 1.0) - 1
    ph5 = np.cumsum(f * 1.5 * np.ones(n)) / SR
    x += 0.5 * (2 * (ph5 % 1.0) - 1)
    ph8 = np.cumsum(f * 2 * np.ones(n)) / SR
    x += 0.6 * (2 * (ph8 % 1.0) - 1)
    # brassy: filter opens on the attack
    y = np.zeros(n)
    block = 512
    zi = None
    for i in range(0, n, block):
        fc = 1300 + 4200 * np.exp(-(i / SR) / 0.18)
        sos = butter(2, fc / (SR / 2), "low", output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2))
        y[i:i + block], zi = sosfilt(sos, x[i:i + block], zi=zi)
    env = np.minimum(1, t / 0.015) * np.clip((d - t) / 0.06, 0, 1)
    return np.tanh(1.4 * y * env) * gain


def shock() -> np.ndarray:
    """Dramatic 'dun dun DUNNN' brass stabs with timpani."""
    notes = ((0.0, 98.0, 0.36), (0.42, 92.5, 0.36), (0.86, 77.8, 1.15))
    n = int(SR * 2.6)
    out = np.zeros(n)
    for t0, f, d in notes:
        s = _brass(f, d)
        i = int(t0 * SR)
        out[i:i + len(s)] += s
        m = int(0.6 * SR)                                         # timpani
        tm = np.arange(m) / SR
        timp = np.sin(2 * np.pi * np.cumsum(f * (1 + 0.25 * np.exp(-tm / 0.03))) / SR) * np.exp(-tm / 0.25)
        out[i:i + m] += 0.7 * timp[: max(0, min(m, n - i))]
    return _norm(_reverb(out, 0.9, 3500, 0.12)[:n], 0.9)


def rizz() -> np.ndarray:
    """'Rizz': quick downward swoop into a deep 808 hum with a soft A-minor shimmer."""
    n = int(SR * 1.9)
    t = np.arange(n) / SR
    f = 55.2 + 1900 * np.exp(-t / 0.075)
    ph = 2 * np.pi * np.cumsum(f) / SR
    sub = (np.sin(ph) + 0.35 * np.sin(2 * ph) * np.exp(-t / 0.15)) * np.minimum(1, t / 0.005) * np.exp(-t / 0.55)
    sub = np.tanh(1.8 * sub)
    pad = np.zeros(n)
    for fr, g in ((440.0, 0.5), (523.3, 0.6), (659.3, 0.55), (1046.5, 0.25), (1568.0, 0.2)):
        pad += g * np.sin(2 * np.pi * fr * t * (1 + 0.003 * np.sin(2 * np.pi * 4.5 * t)))
    pad *= np.clip((t - 0.1) / 0.25, 0, 1) * np.exp(-t / 0.7) * 0.12
    return _norm(_reverb(sub + pad, 0.8, 1500, 0.07)[:n], 0.95)


def core() -> np.ndarray:
    """'Core' BRAAM: a held, distorted 45 Hz bass buzz that cuts off hard."""
    d = 0.68
    n = int(SR * d)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for f, g in ((45.0, 1.0), (45.3, 0.8), (67.5, 0.45), (90.0, 0.5)):
        ph = np.cumsum(np.full(n, f)) / SR
        x += g * (2 * (ph % 1.0) - 1)
    x = np.tanh(3.0 * x)
    x = sosfilt(butter(4, 1800 / (SR / 2), "low", output="sos"), x)
    env = np.minimum(1, t / 0.006) * np.clip((d - t) / 0.012, 0, 1)
    return _norm(x * env, 0.95)


def ding_hi() -> np.ndarray:
    """Bright single 'ding' (notification bell)."""
    n = int(SR * 1.1)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 2642 * t) + 0.12 * np.sin(2 * np.pi * 2668 * t)
         + 0.1 * np.sin(2 * np.pi * 6871 * t) * np.exp(-t / 0.08))
    x *= np.exp(-t / 0.3) * np.minimum(1, t / 0.0015)
    return _norm(x, 0.6)


def subscribe() -> np.ndarray:
    """Sub hit + rising three-note chime (E - B - D#) for follow / subscribe moments."""
    n = int(SR * 1.5)
    t = np.arange(n) / SR
    f = 50 + 120 * np.exp(-t / 0.05)
    hit = np.tanh(2 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.25)) * 0.8
    out = hit.copy()
    for t0, fr in ((0.32, 659.3), (0.44, 987.8), (0.56, 1244.5)):
        i = int(t0 * SR)
        tn = np.arange(n - i) / SR
        tone = (np.sin(2 * np.pi * fr * tn) + 0.3 * np.sin(2 * np.pi * fr * 2 * tn)
                + 0.12 * np.sin(2 * np.pi * fr * 3 * tn)) * np.exp(-tn / 0.35) * np.minimum(1, tn / 0.003)
        out[i:] += 0.35 * tone
    return _norm(_reverb(out, 0.8, 6000, 0.15)[:n], 0.85)


SOUNDS = {"whoosh": whoosh, "pop": pop, "boom": boom, "ding": ding, "click": click, "cling": cling,
          "magic": magic, "riser": riser, "camera": camera, "explosion": explosion,
          "vineboom": vineboom, "fahh": fahh, "typing": typing,
          "huh": huh, "bruh": bruh, "punch": punch, "cash": cash, "shock": shock, "rizz": rizz,
          "core": core, "ding_hi": ding_hi, "subscribe": subscribe}

# names shown in the app
LABELS = {"boom": "Boom", "explosion": "Explosion", "vineboom": "Vine boom", "fahh": "Fahh (voice)",
          "whoosh": "Whoosh", "camera": "Camera shutter", "magic": "Magic reveal", "riser": "Metallic riser",
          "pop": "Pop", "click": "Pop click", "cling": "Cling", "ding": "Ding", "typing": "Keyboard typing",
          "huh": "Huh? (voice)", "bruh": "Bruh (voice)", "punch": "Punch", "cash": "Cash register",
          "shock": "Shock (dun dun dunnn)", "rizz": "Rizz", "core": "Core (bass braam)",
          "ding_hi": "Ding (bright)", "subscribe": "Subscribe chime"}
NEW_14 = ("huh", "bruh", "punch", "cash", "shock", "rizz", "core", "ding_hi", "subscribe")
for _i in range(5):
    SOUNDS[f"key{_i}"] = (lambda i=_i: key(i))
SOUNDS["key"] = SOUNDS["key0"]


def get(name: str) -> np.ndarray:
    if name not in _cache:
        _cache[name] = SOUNDS[name]()
    return _cache[name]


def mix(audio: np.ndarray, events, volume: float = 1.0) -> np.ndarray:
    """audio: (n, 2) float32 at 48 kHz. events: [(time, name, gain)]."""
    if not events:
        return audio
    out = audio.copy()
    n = len(out)
    for t, name, gain in events:
        s = (name if isinstance(name, np.ndarray) else get(name)) * (gain * volume)
        i = int(t * SR)
        if i >= n or i + len(s) <= 0:
            continue
        a = max(0, i)
        s = s[a - i:]
        b = min(n, a + len(s))
        out[a:b] += s[: b - a, None]
    peak = float(np.max(np.abs(out))) if n else 0.0
    if peak > 0.99:
        out *= 0.99 / peak
    return out


def write_wav(name: str, path: str) -> str:
    """Save one sound as a 16-bit WAV (for the sound library preview)."""
    import wave
    a = get(name)
    pcm = (np.clip(a, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path
