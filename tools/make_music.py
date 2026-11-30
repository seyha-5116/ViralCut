"""Generates ViralCut's built-in, royalty-free background loops (all synthesised).

python tools/make_music.py [ffmpeg] [names...]  ->  assets/music/<name>.m4a
"""
import os
import subprocess
import sys

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
rng = np.random.default_rng(11)


def note(n):  # MIDI -> Hz
    return 440.0 * 2 ** ((n - 69) / 12)


def env_exp(n, tau):
    return np.exp(-np.arange(n) / (tau * SR))


def adsr(n, a=0.01, d=0.1, s=0.7, r=0.2):
    e = np.ones(n) * s
    na, nd, nr = int(a * SR), int(d * SR), int(r * SR)
    na = min(na, n)
    e[:na] = np.linspace(0, 1, na)
    if na + nd < n:
        e[na:na + nd] = np.linspace(1, s, nd)
    if nr < n:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def lp(x, fc, order=2):
    return sosfilt(butter(order, min(fc, SR / 2 - 100) / (SR / 2), "low", output="sos"), x)


def hp(x, fc, order=2):
    return sosfilt(butter(order, fc / (SR / 2), "high", output="sos"), x)


def bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo / (SR / 2), hi / (SR / 2)], "band", output="sos"), x)


def saw(f, n, phase=0.0):
    t = np.arange(n) / SR
    return 2 * ((f * t + phase) % 1.0) - 1


# ---------------------------------------------------------------- instruments
def kick(dur=0.45, f0=150, f1=45, tau=0.28):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.035)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, tau)
    x[:200] += rng.standard_normal(200) * np.linspace(0.4, 0, 200)
    return np.tanh(1.6 * x)


def snare(dur=0.25, tone=190, tau=0.12, bright=1.0):
    n = int(dur * SR)
    noise = bp(rng.standard_normal(n), 1200, 7500) * env_exp(n, tau) * bright
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * tone * t) * env_exp(n, 0.05)
    return 0.8 * noise + 0.6 * body


def clap(dur=0.3):
    n = int(dur * SR)
    out = np.zeros(n)
    for k, off in enumerate((0, 0.011, 0.023)):
        i = int(off * SR)
        m = n - i
        out[i:] += bp(rng.standard_normal(m), 900, 5000) * env_exp(m, 0.012 if k < 2 else 0.11)
    return out


def hat(dur=0.06, tau=0.018):
    n = int(dur * SR)
    return hp(rng.standard_normal(n), 7000, 4) * env_exp(n, tau)


def bass808(f, dur, glide_from=None):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ff = np.full(n, f)
    if glide_from:
        ff = f + (glide_from - f) * np.exp(-t / 0.06)
    x = np.sin(2 * np.pi * np.cumsum(ff) / SR) * adsr(n, 0.005, 0.1, 0.85, min(0.15, dur / 3))
    return np.tanh(2.2 * x) * 0.8


def pad(freqs, dur, cutoff=1800):
    n = int(dur * SR)
    x = np.zeros(n)
    for f in freqs:
        for det in (-0.12, 0.0, 0.11):
            x += saw(f * 2 ** (det / 12), n, rng.random())
    x = lp(x / (len(freqs) * 3), cutoff, 2)
    return x * adsr(n, 0.25, 0.3, 0.8, 0.4)


def pluck(f, dur=0.4, bright=4000):
    n = int(dur * SR)
    x = saw(f, n) + 0.5 * saw(f * 2.005, n)
    # filter envelope approximated by mixing a bright and a dark version
    e = env_exp(n, 0.06)
    x = lp(x, bright) * e + lp(x, 900) * (1 - e) * 0.5
    return x * env_exp(n, 0.22) * 0.6


def keys(freqs, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for f in freqs:
        x += np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t) * env_exp(n, 0.3)
    trem = 1 + 0.18 * np.sin(2 * np.pi * 4.5 * t)
    return x / len(freqs) * adsr(n, 0.008, 0.6, 0.55, 0.3) * trem * 0.7


def place(buf, x, t, gain=1.0, pan=0.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    m = min(len(x), len(buf) - i)
    l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    buf[i:i + m, 0] += x[:m] * gain * l * 1.41
    buf[i:i + m, 1] += x[:m] * gain * r * 1.41


def finish(buf, loop_n):
    """Fold the tail that rang past the loop point back to the start -> seamless loop."""
    out = buf[:loop_n].copy()
    tail = buf[loop_n:]
    out[: len(tail)] += tail[: loop_n]
    out -= out.mean(axis=0)
    peak = np.abs(out).max()
    return (out / peak * 0.89).astype(np.float32)


# ---------------------------------------------------------------- tracks
def hype():
    bpm = 140
    beat = 60 / bpm
    bars = 16
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 3 * SR, 2))
    prog = [(53, [65, 68, 72]), (49, [61, 65, 68]), (56, [63, 68, 72]), (51, [63, 67, 70])]  # Fm Db Ab Eb
    melody = [72, 75, 77, 75, 72, 70, 68, 70]
    for bar in range(bars):
        t0 = bar * 4 * beat
        root, chord = prog[bar % 4]
        place(buf, pad([note(n) for n in chord], 4 * beat, 1500), t0, 0.32)
        # 808 pattern
        for b, d in ((0, 1.5), (1.75, 0.75), (2.5, 1.5)):
            place(buf, bass808(note(root - 12), d * beat, note(root) if b == 1.75 else None), t0 + b * beat, 0.55)
        for b in (0, 1.75, 2.5):
            place(buf, kick(), t0 + b * beat, 0.9)
        place(buf, clap(), t0 + 2 * beat, 0.55)
        place(buf, snare(bright=0.6), t0 + 2 * beat, 0.35)
        for k in range(8):
            roll = (bar % 4 == 3 and k >= 6)
            steps = 3 if roll else 1
            for s in range(steps):
                place(buf, hat(), t0 + (k + s / steps) * beat / 2, 0.22 if s == 0 else 0.15, 0.3)
        if bar >= 4:
            for k in range(8):
                if (k + bar) % 3 != 2:
                    place(buf, pluck(note(melody[(k + bar * 2) % len(melody)])), t0 + k * beat / 2, 0.22, -0.35)
    return finish(buf, loop)


def chill():
    bpm = 82
    beat = 60 / bpm
    bars = 8
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 3 * SR, 2))
    prog = [[60, 64, 67, 71], [57, 60, 64, 67], [62, 65, 69, 72], [55, 59, 62, 65]]  # Cmaj7 Am7 Dm7 G7
    roots = [36, 33, 38, 31]
    swing = 0.12 * beat
    for bar in range(bars):
        t0 = bar * 4 * beat
        ch = prog[bar % 4]
        place(buf, keys([note(n) for n in ch], 2 * beat), t0, 0.55, -0.15)
        place(buf, keys([note(n) for n in ch[1:]], 1.5 * beat), t0 + 2.5 * beat, 0.4, 0.15)
        place(buf, lp(bass808(note(roots[bar % 4]), 1.8 * beat), 400), t0, 0.5)
        place(buf, lp(bass808(note(roots[bar % 4] + 7), 0.9 * beat), 400), t0 + 2.5 * beat, 0.4)
        for b in (0, 2.5):
            place(buf, lp(kick(0.4, 110, 48, 0.2), 2500), t0 + b * beat, 0.7)
        for b in (1, 3):
            place(buf, lp(snare(0.3, 180, 0.1, 0.7), 4500), t0 + b * beat, 0.42)
        for k in range(8):
            place(buf, lp(hat(0.05, 0.015), 9000), t0 + k * beat / 2 + (swing if k % 2 else 0),
                  0.12 if k % 2 else 0.16, 0.25)
    crackle = np.zeros(len(buf))
    idx = rng.integers(0, len(buf), size=int(len(buf) / SR * 9))
    crackle[idx] = rng.standard_normal(len(idx)) * 0.6
    crackle = bp(crackle, 1500, 9000) + bp(rng.standard_normal(len(buf)), 200, 3000) * 0.004
    buf[:, 0] += crackle
    buf[:, 1] += crackle
    buf[:, 0] = lp(buf[:, 0], 6000)
    buf[:, 1] = lp(buf[:, 1], 6000)
    return finish(buf, loop)


def suspense():
    bpm = 100
    beat = 60 / bpm
    bars = 8
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 4 * SR, 2))
    t = np.arange(loop) / SR
    drone = (np.sin(2 * np.pi * note(38) * t) + 0.5 * np.sin(2 * np.pi * note(45) * t)
             + 0.3 * saw(note(50), loop)) * 0.25
    drone = lp(drone, 700) * (0.8 + 0.2 * np.sin(2 * np.pi * t / (4 * beat)))
    buf[:loop, 0] += drone
    buf[:loop, 1] += drone
    roots = [38, 38, 34, 37]  # D D Bb C#
    for bar in range(bars):
        t0 = bar * 4 * beat
        r = roots[bar % 4]
        for k in range(8):
            place(buf, lp(saw(note(r), int(beat / 2 * SR * 0.8)) * adsr(int(beat / 2 * SR * 0.8), 0.003, 0.05, 0.6, 0.03), 900),
                  t0 + k * beat / 2, 0.28)
        for k in range(4):
            place(buf, hat(0.03, 0.006), t0 + k * beat, 0.25, 0.5)
            place(buf, hat(0.03, 0.006), t0 + (k + 0.5) * beat, 0.12, -0.5)
        if bar % 4 == 0:
            place(buf, kick(1.6, 90, 32, 0.9), t0, 0.9)
        if bar % 2 == 1:
            place(buf, pad([note(74), note(75)], 4 * beat, 2500), t0, 0.12, 0.2)
    return finish(buf, loop)


def reverb(x, seconds=1.6, damp=4000, mix=0.25, seed=3):
    from scipy.signal import fftconvolve
    r = np.random.default_rng(seed)
    n = int(SR * seconds)
    ir = r.standard_normal(n) * np.exp(-np.arange(n) / (SR * seconds / 5))
    ir = lp(ir, damp)
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
    wet = fftconvolve(x, ir)[: len(x)]
    return x * (1 - mix) + wet * mix * 2.5


def stereo_reverb(buf, **kw):
    out = buf.copy()
    out[:, 0] = reverb(buf[:, 0], seed=3, **kw)
    out[:, 1] = reverb(buf[:, 1], seed=4, **kw)
    return out


def square(f, n, duty=0.5):
    t = np.arange(n) / SR
    return np.where((f * t) % 1.0 < duty, 1.0, -1.0)


def cowbell(f, dur=0.22):
    """Pitched 808-style cowbell (the phonk lead)."""
    n = int(dur * SR)
    x = square(f, n) + 0.8 * square(f * 1.48, n)
    x = bp(x, 450, 4500) * env_exp(n, 0.09)
    return np.tanh(2.0 * x) * 0.6


def woodblock(dur=0.08, f=1100):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) * env_exp(n, 0.012) + bp(rng.standard_normal(n), 800, 3000) * env_exp(n, 0.004) * 0.3)


def tom(dur=0.6, f0=95, f1=55):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.08)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 0.28)
    x += lp(rng.standard_normal(n), 1500) * env_exp(n, 0.03) * 0.5
    return np.tanh(1.5 * x)


def piano(f, dur=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for k, (a, tau) in enumerate(((1.0, 1.4), (0.5, 0.9), (0.28, 0.6), (0.14, 0.4), (0.07, 0.3)), start=1):
        fk = f * k * (1 + 0.0004 * k * k)          # slight inharmonicity
        x += a * np.sin(2 * np.pi * fk * t) * np.exp(-t / tau)
    x *= np.minimum(1, t / 0.004)
    return x * 0.35


def kazoo(f, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    vib = 1 + 0.012 * np.sin(2 * np.pi * 5.5 * t)
    x = 2 * ((np.cumsum(f * vib) / SR) % 1.0) - 1
    x = bp(x, 700, 1500) * 0.7 + bp(x, 2200, 3200) * 0.3
    return np.tanh(2.5 * x) * adsr(n, 0.02, 0.05, 0.8, min(0.06, dur / 3)) * 0.5


def phonk():
    bpm = 130
    beat = 60 / bpm
    bars = 16
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 3 * SR, 2))
    roots = [42, 38, 40, 37]                         # F#  D  E  C#
    chords = [[66, 69, 73], [62, 66, 69], [64, 68, 71], [61, 64, 68]]
    mel = [78, 81, 78, 76, 78, 81, 83, 81, 78, 76, 74, 76, 73, 74, 76, 78]
    rhythm = [0, 0.75, 1.5, 2.0, 2.5, 3.0, 3.25, 3.5]
    for bar in range(bars):
        t0 = bar * 4 * beat
        i = bar % 4
        place(buf, pad([note(n - 12) for n in chords[i]], 4 * beat, 900), t0, 0.22)
        # sliding distorted 808
        place(buf, bass808(note(roots[i]), 2.5 * beat, note(roots[i] + 12)), t0, 0.62)
        place(buf, bass808(note(roots[i] + (7 if bar % 2 else 5)), 1.4 * beat), t0 + 2.75 * beat, 0.5)
        for b in (0, 2.75):
            place(buf, kick(0.5, 160, 42, 0.32), t0 + b * beat, 0.95)
        for b in (1, 3):
            place(buf, clap(0.3), t0 + b * beat, 0.5)
            place(buf, snare(0.25, 200, 0.1, 0.6), t0 + b * beat, 0.22)
        for k in range(8):
            roll = bar % 4 == 3 and k >= 6
            for sstep in range(3 if roll else 1):
                place(buf, hat(0.04, 0.012), t0 + (k + sstep / 3) * beat / 2, 0.13, 0.25)
        if bar >= 2:
            for j, b in enumerate(rhythm):
                place(buf, cowbell(note(mel[(j + bar * 3) % len(mel)])), t0 + b * beat, 0.38, -0.2 + 0.4 * (j % 2))
    buf = np.tanh(buf * 0.9)
    return finish(stereo_reverb(buf, seconds=1.0, damp=4500, mix=0.12), loop)


def funny():
    bpm = 122
    beat = 60 / bpm
    bars = 16
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 3 * SR, 2))
    prog = [(48, [60, 64, 67]), (53, [60, 65, 69]), (55, [59, 62, 67]), (48, [60, 64, 67])]  # C F G C
    melody = [72, 74, 76, 72, 76, 77, 79, None, 79, 81, 79, 77, 76, 72, 74, None]
    for bar in range(bars):
        t0 = bar * 4 * beat
        root, ch = prog[bar % 4]
        for b, off in ((0, 0), (1, 7), (2, 0), (3, 7)):           # oom-pah tuba
            tuba = lp(square(note(root - 12 + off), int(0.32 * beat * SR * 2), 0.4), 500) * adsr(int(0.32 * beat * SR * 2), 0.01, 0.08, 0.6, 0.05)
            place(buf, tuba * 0.6, t0 + b * beat, 0.7)
        for b in (0.5, 1.5, 2.5, 3.5):                            # pizzicato chords on the offbeats
            for nn in ch:
                place(buf, pluck(note(nn), 0.18, 3000), t0 + b * beat, 0.28, 0.2)
            place(buf, woodblock(), t0 + b * beat, 0.35, -0.4)
        place(buf, clap(0.2), t0 + 3 * beat, 0.25)
        if bar >= 2:
            for k in range(8):
                nn = melody[(k + 8 * (bar % 2))]
                if nn is not None:
                    place(buf, kazoo(note(nn), beat / 2 * 0.85), t0 + k * beat / 2, 0.42, -0.1)
        if bar % 4 == 3:                                          # silly slide-whistle style fill
            n = int(beat * SR)
            tt = np.arange(n) / SR
            f = 600 + 900 * (tt / tt[-1])
            place(buf, np.sin(2 * np.pi * np.cumsum(f) / SR) * adsr(n, 0.02, 0.1, 0.7, 0.1) * 0.25, t0 + 3 * beat, 0.6)
    return finish(stereo_reverb(buf, seconds=0.8, damp=6000, mix=0.12), loop)


def epic():
    bpm = 92
    beat = 60 / bpm
    bars = 12
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 4 * SR, 2))
    roots = [38, 34, 36, 33]                         # D  Bb  C  A
    arps = [[50, 53, 57, 62], [46, 50, 53, 58], [48, 52, 55, 60], [45, 49, 52, 57]]
    for bar in range(bars):
        t0 = bar * 4 * beat
        i = bar % 4
        n = int(4 * beat * SR)
        drone = lp(saw(note(roots[i] - 12), n) + saw(note(roots[i]), n) * 0.5, 300) * adsr(n, 0.3, 0.2, 0.9, 0.4)
        place(buf, drone, t0, 0.35)
        for k in range(16):                           # string ostinato (16ths)
            nn = arps[i][k % 4] + (12 if k % 8 >= 4 else 0)
            m = int(beat / 4 * SR * 0.9)
            st = sum(saw(note(nn) * 2 ** (d / 1200), m, rng.random()) for d in (-8, 0, 7))
            st = lp(st / 3, 3200) * adsr(m, 0.004, 0.05, 0.5, 0.02)
            place(buf, st, t0 + k * beat / 4, 0.16, 0.3 if k % 2 else -0.3)
        if bar % 2 == 0:                              # brass stab
            m = int(1.2 * beat * SR)
            br = sum(saw(note(nn), m) for nn in arps[i][:3])
            e = env_exp(m, 0.15)
            br = (lp(br, 3500) * e + lp(br, 700) * (1 - e)) * adsr(m, 0.02, 0.2, 0.6, 0.3)
            place(buf, br / 3, t0, 0.4)
        for b, g in ((0, 1.0), (1.5, 0.6), (2, 0.8), (2.75, 0.6), (3, 1.0), (3.5, 0.5)):
            place(buf, tom(), t0 + b * beat, 0.75 * g)
        if bar >= 4:
            place(buf, snare(0.5, 180, 0.2, 1.0), t0 + 2 * beat, 0.45)
    return finish(stereo_reverb(buf, seconds=2.2, damp=3500, mix=0.3), loop)


def sad():
    bpm = 70
    beat = 60 / bpm
    bars = 8
    loop = int(bars * 4 * beat * SR)
    buf = np.zeros((loop + 4 * SR, 2))
    prog = [(45, [57, 60, 64, 69]), (41, [57, 60, 65, 69]), (48, [55, 60, 64, 67]), (43, [55, 59, 62, 67])]  # Am F C G
    tune = [76, 74, 72, 71, 72, 74, 76, 79]
    for bar in range(bars):
        t0 = bar * 4 * beat
        root, ch = prog[bar % 4]
        place(buf, piano(note(root - 12), 3.5), t0, 0.7, -0.2)
        place(buf, piano(note(root), 3.0), t0, 0.5, -0.2)
        for k in range(8):
            place(buf, piano(note(ch[k % 4]), 1.6), t0 + k * beat / 2, 0.32, 0.15)
        if bar >= 2:
            place(buf, piano(note(tune[bar % len(tune)]), 2.5), t0 + 0.02, 0.45, 0.3)
            place(buf, piano(note(tune[(bar + 3) % len(tune)]), 2.0), t0 + 2 * beat, 0.35, 0.3)
        place(buf, pad([note(n) for n in ch[:3]], 4 * beat, 1100), t0, 0.16)
    return finish(stereo_reverb(buf, seconds=2.6, damp=3000, mix=0.35), loop)


def save(name, audio, out_dir, ffmpeg="ffmpeg"):
    raw = os.path.join(out_dir, name + ".f32")
    audio.tofile(raw)
    out = os.path.join(out_dir, name + ".m4a")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", raw,
                    "-c:a", "aac", "-b:a", "160k", out], check=True)
    os.remove(raw)
    return out


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "assets", "music")
    os.makedirs(out_dir, exist_ok=True)
    only = sys.argv[2:] if len(sys.argv) > 2 else None
    for name, fn in (("hype", hype), ("chill", chill), ("suspense", suspense), ("phonk", phonk),
                     ("funny", funny), ("epic", epic), ("sad", sad)):
        if only and name not in only:
            continue
        a = fn()
        print(name, f"{len(a) / SR:.1f}s", save(name, a, out_dir, sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"))
