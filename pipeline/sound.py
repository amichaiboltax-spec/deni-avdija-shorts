"""The arena: crowd, ball, rim, net, sneakers, a hype beat, and the final broadcast mix. Everything is synthesised, nothing is licensed.

mix(voice, events, scenes, seconds, out) -> stereo wav. `events` comes from the 3D engine, so every bounce and swish is heard on
the frame where it is seen; in slow motion the sounds are slowed down too.
"""
from __future__ import annotations

import functools
import re
import subprocess
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d

import config

SR = 48000
ASSETS = config.ROOT / "assets" / "sound"


# ------------------------------------------------------------------ small DSP kit
def _t(sec):
    return np.arange(int(sec * SR)) / SR


def _rng(seed):
    return np.random.default_rng(int(seed))


def band(x, lo=None, hi=None, order=2):
    if lo:
        x = signal.sosfilt(signal.butter(order, lo, "high", fs=SR, output="sos"), x)
    if hi:
        x = signal.sosfilt(signal.butter(order, hi, "low", fs=SR, output="sos"), x)
    return x


def shelf(x, f, db, high=True):
    """First-order shelf."""
    b = band(x, f, None, 1) if high else band(x, None, f, 1)
    return x + b * (10 ** (db / 20) - 1)


@functools.lru_cache(8)
def _ir(rt=1.9, seed=3):
    t = _t(rt)
    n = _rng(seed).normal(size=len(t))
    dark, bright = band(n, 120, 2200), band(n, 2200, 7000)
    ir = dark * np.exp(-6.9 * t / rt) + .5 * bright * np.exp(-6.9 * t / (rt * .45))
    ir *= np.clip(t / .018, 0, 1)
    return ir / np.sqrt((ir ** 2).sum())


def reverb(x, wet=.2, rt=1.9, seed=3):
    y = signal.fftconvolve(x, _ir(rt, seed))
    y[:len(x)] = y[:len(x)] * wet + x * (1 - wet * .5)
    y[len(x):] *= wet
    return y


def roar_noise(sec, seed=1):
    """Band noise shaped like many open mouths, with slow surges."""
    n = int(sec * SR)
    r = _rng(seed)
    w = r.normal(size=n)
    x = sum(g * signal.sosfilt(signal.butter(2, (f * .8, f * 1.25), "band", fs=SR, output="sos"), w)
            for f, g in ((480, 1), (820, .9), (1250, .7), (2400, .35)))
    k = max(4, int(sec * 5))
    lfo = np.interp(np.arange(n), np.linspace(0, n, k), r.uniform(.65, 1, k))
    return x * lfo


# ------------------------------------------------------------------ effects
def clap(seed=0):
    r = _rng(seed)
    t = _t(.07)
    f = r.uniform(900, 1900)
    return signal.sosfilt(signal.butter(2, (f * .6, f * 1.7), "band", fs=SR, output="sos"), r.normal(size=len(t))) * np.exp(-t / r.uniform(.006, .014))


def _modes(t, fs, gs, ds, r):
    return sum(g * np.sin(2 * np.pi * f * t + r.uniform(0, 6.28)) * np.exp(-t / d) for f, g, d in zip(fs, gs, ds))


def bounce(r):
    t = _t(.34)
    k = r.uniform(.95, 1.06)
    body = np.sin(2 * np.pi * (74 * k * t + 34 * .02 * (1 - np.exp(-t / .02)))) * np.exp(-t / .055)
    skin = _modes(t, [186 * k, 402 * k, 655 * k, 1010 * k], [.55, .28, .14, .07], [.045, .028, .02, .012], r)
    tick = band(r.normal(size=len(t)), 900, 5200) * np.exp(-t / .0035) * .5
    floor = band(r.normal(size=len(t)), 110, 420) * np.exp(-t / .03) * .8
    return (body * 1.1 + skin + tick + floor) * np.clip(t / .0006, 0, 1)


def step(r):
    t = _t(.12)
    return band(r.normal(size=len(t)), 70, 700) * np.exp(-t / .018) * 1.2


def squeak(r):
    d = r.uniform(.07, .15)
    t = _t(d)
    f0, f1 = r.uniform(1900, 2700), r.uniform(2500, 3600)
    f = f0 + (f1 - f0) * (t / d) ** r.uniform(.5, 1.6) + 60 * np.sin(2 * np.pi * r.uniform(45, 80) * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + .45 * np.sin(2 * ph) + .2 * np.sin(3 * ph)
    return x * np.sin(np.pi * np.clip(t / d, 0, 1)) ** .6 * (.7 + .3 * np.sin(2 * np.pi * 95 * t)) * .22


def swish(r):
    t = _t(.42)
    n = r.normal(size=len(t))
    snap = band(n, 2200, 9500) * np.exp(-((t - .035) / .022) ** 2) * 1.5
    drag = band(n, 1300, 6500) * np.clip(t / .04, 0, 1) * np.exp(-np.clip(t - .06, 0, 1) / .07) * .8
    flutter = 1 + .5 * np.sign(np.sin(2 * np.pi * 42 * t + 3 * np.exp(-t * 6)))
    return (snap + drag * flutter) * .8


def rim(r, hard=1.0):
    t = _t(.7)
    x = _modes(t, [318, 547, 902, 1388, 2130, 2950], [.7, .8, .6, .45, .25, .15], [.16, .13, .1, .07, .05, .03], r)
    return (x + band(r.normal(size=len(t)), 800, 6000) * np.exp(-t / .004) * 1.4) * np.clip(t / .0008, 0, 1) * .45 * hard


def board(r):
    t = _t(.4)
    return _modes(t, [128, 214, 345, 520], [1, .7, .5, .25], [.07, .055, .04, .03], r) * .8 + band(r.normal(size=len(t)), 500, 3500) * np.exp(-t / .004) * .7


def slam(r):
    t = _t(1.5)
    boom = np.sin(2 * np.pi * (44 * t + 60 * .035 * (1 - np.exp(-t / .035)))) * np.exp(-t / .26) * 1.5
    crack = band(r.normal(size=len(t)), 250, 6000) * np.exp(-t / .012) * 1.6
    x = boom + crack
    for k, (d, g) in enumerate(((0, 1), (.075, .55), (.14, .42), (.2, .3), (.27, .22), (.35, .14))):  # the rim shaking on its springs
        i = int(d * SR)
        c, b = rim(r), board(r)
        c[:len(b)] += b * .8
        n = min(len(c), len(x) - i)
        x[i:i + n] += c[:n] * g * 1.3
    return x


def block(r):
    t = _t(.4)
    return np.sin(2 * np.pi * (95 * t + 1.2 * (1 - np.exp(-t / .015)))) * np.exp(-t / .06) * 1.2 + band(r.normal(size=len(t)), 500, 4500) * np.exp(-t / .012) * 1.5


def slap(r, g=1.0):
    t = _t(.16)
    return (band(r.normal(size=len(t)), 300, 3200) * np.exp(-t / .009) + np.sin(2 * np.pi * 165 * t) * np.exp(-t / .03) * .7) * g


def whoosh(r, d=.42):
    t = _t(d)
    n = r.normal(size=len(t))
    u = t / d
    lo, mid, hi = band(n, 200, 900), band(n, 900, 2800), band(n, 2800, 9000)
    e = lambda c, w: np.exp(-((u - c) / w) ** 2)
    return (lo * e(.38, .2) + mid * e(.45, .16) * .9 + hi * e(.52, .12) * .7) * 1.1


def whistle(r):
    t = _t(.55)
    trill = 1 + .5 * np.sign(np.sin(2 * np.pi * 34 * t))
    x = np.sin(2 * np.pi * 2830 * t) + .8 * np.sin(2 * np.pi * 3110 * t) + band(r.normal(size=len(t)), 2000, 6000) * .3
    return x * trill * np.clip(t / .01, 0, 1) * np.clip((.55 - t) / .04, 0, 1) * .25


def buzzer(r=None):
    t = _t(1.1)
    x = sum(signal.sawtooth(2 * np.pi * f * t) for f in (233, 236.5, 311, 466))
    return band(np.tanh(x), 150, 4200) * np.clip(t / .01, 0, 1) * np.clip((1.1 - t) / .08, 0, 1) * .4


def impact(r):
    """Sub drop under the opening hit and the big cuts."""
    t = _t(1.3)
    return np.sin(2 * np.pi * (38 * t + 5 * (1 - np.exp(-t / .09)))) * np.exp(-t / .4) * 1.3 + band(r.normal(size=len(t)), 60, 1500) * np.exp(-t / .05)


FX = {  # sound, gain, share sent to the arena reverb
    "bounce": (bounce, .62, .16), "step": (step, .3, .12), "squeak": (squeak, .5, .3), "slam": (slam, .6, .42), "swish": (swish, .8, .32),
    "rim": (rim, .6, .4), "board": (board, .75, .22), "block": (block, .95, .25), "pass": (lambda r: slap(r, .8), .5, .15),
    "catch": (slap, .7, .15), "release": (lambda r: slap(r, .4), .35, .1), "whoosh": (whoosh, .42, .05), "whistle": (whistle, .5, .35), "buzzer": (buzzer, .5, .4),
}


@functools.lru_cache(8)
def _file(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).T.copy()


def _asset(name):
    return _file(ASSETS / f"{name}.ogg")


def _put(bus, x, t, g=1.0, pan=0.0):
    i = int(round(t * SR))
    if i >= bus.shape[1] or i < -len(x[0] if x.ndim > 1 else x):
        return
    if x.ndim == 1:
        a = (pan + 1) * np.pi / 4
        x = np.stack([x * np.cos(a), x * np.sin(a)]) * 1.2
    if i < 0:
        x, i = x[:, -i:], 0
    n = min(x.shape[1], bus.shape[1] - i)
    bus[:, i:i + n] += x[:, :n] * g


# ------------------------------------------------------------------ hype beat
BPM = 100  # same tempo as the "Deni! Deni!" chant
NOTE = {n: 440 * 2 ** ((i - 9) / 12) for i, n in enumerate("C Db D Eb E F Gb G Ab A Bb B".split())}


def _saw(f, sec, det=.006):
    t = _t(sec)
    return sum(signal.sawtooth(2 * np.pi * f * (1 + d) * t + p) for d, p in ((-det, 0), (0, 1.3), (det, 2.1), (det * 2.1, 4))) / 4


@functools.lru_cache(64)
def _brass(root, sec, short=True):
    """A section stab: root, fifth, octave and minor third on top."""
    t = _t(sec)
    x = sum(_saw(root * k, sec) * g for k, g in ((.5, 1), (1, 1), (1.5, .6), (2, .7), (2.378, .45)))
    cut = 900 + 3600 * np.exp(-t / .09)
    lo, hi = band(x, 90, 1100), band(x, 1100, 4200)
    e = np.clip(t / .012, 0, 1) * (np.exp(-t / .16) if short else np.clip((sec - t) / .12, 0, 1))
    return np.tanh((lo + hi * (cut - 900) / 3600 * 1.3 + hi * .35) * 1.3) * e


@functools.lru_cache(16)
def _808(f, sec=.75):
    t = _t(sec)
    ph = 2 * np.pi * (f * t + 1.6 * (1 - np.exp(-t / .03)))
    return np.tanh(np.sin(ph) * 2.2) * np.exp(-t / (sec * .45)) * np.clip((sec - t) / .02, 0, 1)


@functools.lru_cache(8)
def _drum(name, k=0):
    r = _rng(77 + k)
    if name == "kick":
        t = _t(.32)
        return np.tanh(np.sin(2 * np.pi * (48 * t + 5.2 * (1 - np.exp(-t / .022)))) * np.exp(-t / .12) * 1.8) + band(r.normal(size=len(t)), 1500, 6000) * np.exp(-t / .003) * .4
    if name == "snare":
        t = _t(.26)
        return np.sin(2 * np.pi * 196 * t) * np.exp(-t / .05) * .7 + band(r.normal(size=len(t)), 1000, 9000) * np.exp(-t / .07) * 1.1
    if name == "clap":
        x = np.zeros(int(.3 * SR))
        for d in (0, .011, .023, .03):
            c = np.sum([clap(r.integers(1e6)) for _ in range(8)], 0) / 3.4
            x[int(d * SR):int(d * SR) + len(c)] += c
        return reverb(x, .35, .6)[:int(.6 * SR)]
    if name == "hat":
        t = _t(.05 + .1 * k)
        return band(r.normal(size=len(t)), 7500, 15000) * np.exp(-t / (.014 + .04 * k)) * .7
    if name == "tom":
        t = _t(.4)
        return np.sin(2 * np.pi * ((78 + 22 * k) * t + 2 * (1 - np.exp(-t / .03)))) * np.exp(-t / .13) * 1.3 + band(r.normal(size=len(t)), 200, 1500) * np.exp(-t / .02) * .5
    raise KeyError(name)


def music(sec: float, scenes: list[dict]) -> np.ndarray:
    """Drum-line and brass track. Its density follows the energy of the scene that plays at that moment."""
    bus, S = np.zeros((2, int(sec * SR) + SR)), 60 / BPM / 4  # S = one sixteenth
    en = lambda t: next((s["energy"] for s in scenes if s["start"] <= t < s["end"]), 2)
    prog = ["D", "D", "F", "C", "D", "D", "Bb", "C"]
    last = scenes[-1]["start"] if scenes else sec
    n = 0
    while n * 16 * S < sec:
        t0, root, e = n * 16 * S, NOTE[prog[n % 8]], en(n * 16 * S + .3)
        intro = n == 0
        f8 = root / 8 if root / 8 > 38 else root / 4
        for k in (0, 6, 10) if e < 3 else (0, 3, 6, 10, 13):
            _put(bus, _drum("kick"), t0 + k * S, .85)
            if not intro or k == 0:
                _put(bus, _808(f8, .5 if k else .9), t0 + k * S, .5)
        for k in (4, 12):
            _put(bus, _drum("clap"), t0 + k * S, .75)
            _put(bus, _drum("snare"), t0 + k * S, .5)
        r = _rng(n)
        for k in range(16):  # rolling hats
            if k % 2 == 0 or (e >= 2 and r.random() < .3):
                _put(bus, _drum("hat", int(k == 14)), t0 + k * S, .2 + .1 * (k % 4 == 0), .3)
        if e >= 3:
            for k in (13.5, 14, 14.5, 15, 15.5):
                _put(bus, _drum("hat"), t0 + k * S, .2, -.3)
        # drum line answers at the end of every second bar
        if n % 2 == 1:
            for j, k in enumerate((12, 13, 14, 14.5, 15, 15.5)):
                _put(bus, _drum("tom", j % 3), t0 + k * S, .4 + .06 * j, -.4 + .16 * j)
        # brass riff
        riff = [(0, 1), (3, 1), (6, 1.189), (8, 1)] if n % 2 == 0 else [(0, 1), (3, 1), (6, 1.335), (10, 1.189)]
        if e >= 2 or intro:
            for k, m in riff:
                _put(bus, _brass(root / 2 * m, .4), t0 + k * S, .30 if e >= 3 else .2)
        if e >= 3 and n % 2 == 0:
            _put(bus, _brass(root / 2, 16 * S, False), t0, .07)
        n += 1
    i = int(max(0, sec - .85) * SR)  # button on the end: one last stab, then the room rings out
    bus[:, i:] = 0
    _put(bus, _drum("kick"), sec - .85, .9)
    _put(bus, _808(NOTE["D"] / 8 if NOTE["D"] / 8 > 38 else NOTE["D"] / 4, .9), sec - .85, .6)
    _put(bus, _brass(NOTE["D"] / 2, .8), sec - .85, .4)
    out = bus[:, :int(sec * SR)]
    return out / (np.abs(out).max() + 1e-9)


# ------------------------------------------------------------------ mixing
def _smooth(x, ms):
    """One-pole smoothing at 1 kHz control rate."""
    a = np.exp(-1 / ms)
    return signal.lfilter([1 - a], [1, -a], x)


def _env(x, ms=30):
    k = SR // 1000
    n = len(x) // k
    return _smooth(np.sqrt((x[:n * k].reshape(n, k) ** 2).mean(1)), ms)


def _ctl(g, n):
    return np.interp(np.arange(n), np.arange(len(g)) * (SR // 1000), g)


def compress(x, thr=-20, ratio=3.5, makeup=0.0, att=6):
    db = 20 * np.log10(_env(x, att) + 1e-6)
    g = -np.clip(db - thr, 0, None) * (1 - 1 / ratio)
    return x * _ctl(10 ** ((_smooth(g, 60) + makeup) / 20), len(x))


def announcer(y: np.ndarray, sr: int) -> np.ndarray:
    """Headset-microphone voice: tight, bright, pushed."""
    y = signal.resample_poly(y, SR, sr) if sr != SR else y
    y = band(y, 95, None)
    y = shelf(y, 2600, 5.0) + .22 * band(y, 110, 260)
    y = y / (np.sqrt((y[np.abs(y) > .01] ** 2).mean()) + 1e-9) * .12
    y = compress(y, -22, 2.6, 3)
    return np.tanh(y * .85) * 1.4


def _master(m: np.ndarray, out: Path, target: float = -14.0) -> None:
    """Loudness by one fixed gain, so the big moments stay big (an automatic leveller would flatten them), then a peak limiter."""
    raw = lambda x: x.T.astype(np.float32).tobytes()
    src = ["ffmpeg", "-hide_banner", "-nostats", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    for _ in range(2):
        log = subprocess.run([*src, "-af", "ebur128=framelog=quiet", "-f", "null", "-"], input=raw(m), capture_output=True, check=True).stderr.decode()
        gain = 10 ** ((target - float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])) / 20)
        m = m * gain
        env = np.abs(m).max(0)
        pk = maximum_filter1d(env, int(.006 * SR))
        g = np.minimum(1, .86 / np.maximum(pk, 1e-6))
        m = m * uniform_filter1d(minimum_filter1d(g, int(.05 * SR)), int(.05 * SR))
    subprocess.run([*src, "-v", "error", str(out)], input=raw(np.clip(m, -.89, .89)), check=True)


def mix(voice: np.ndarray, voice_sr: int, events: list[dict], scenes: list[dict], sec: float, out: Path,
        track: Path | None = None, stems: dict | None = None) -> Path:
    """scenes: [{start, end, energy}] in seconds; voice: mono track that already has the final timing."""
    n = int(sec * SR)
    v = announcer(voice, voice_sr)
    v = np.pad(v, (0, max(0, n - len(v))))[:n]
    fx, wet, crowd = np.zeros((2, n)), np.zeros(n + 2 * SR), np.zeros((2, n))
    r = _rng(11)
    lift = np.zeros(int(sec * 1000) + 1)
    ms = np.arange(len(lift)) / 1000
    for e in events:
        t, k, vol, slow = e["t"], e["type"], float(e.get("v") or 1), float(e.get("slow") or 1)
        if k == "cheer":
            _put(crowd, _asset("cheer"), t - .05, 1.35 * vol)
            lift += .5 * vol * np.exp(-np.clip(ms - t, 0, None) / 1.6) * (ms >= t)
        elif k == "groan":
            _put(crowd, _asset("groan"), t, .8 * vol)
        elif k in FX:
            f, g, w = FX[k]
            x = f(r)
            if slow < 1 and k != "whoosh":  # tape-style slow motion: longer and deeper
                q = max(.45, slow ** .6)
                x = np.interp(np.arange(0, len(x) - 1, q), np.arange(len(x)), x)
            _put(fx, x, t, g * vol, r.uniform(-.25, .25))
            i = int(t * SR)
            if 0 <= i < n:
                wet[i:i + len(x)] += x[:len(wet) - i] * g * vol * w * 3
    # the room
    for seed, ch in ((3, 0), (4, 1)):
        fx[ch] += signal.fftconvolve(wet, _ir(1.9, seed))[:n]
    _put(fx, impact(r), 0, .8)
    # anticipation: the crowd swells into every finish
    for e in events:
        if e["type"] in ("slam", "swish") and e.get("slow", 1) == 1:
            lift += .45 * np.exp(-((ms - e["t"]) / .7) ** 2) * (ms <= e["t"])
    en = np.interp(ms, [s["start"] for s in scenes], [s["energy"] for s in scenes]) if scenes else np.full(len(ms), 2.0)
    loop = lambda a: np.tile(a, (1, n // a.shape[1] + 1))[:, :n]
    murmur, chant = loop(_asset("murmur")), loop(_asset((getattr(getattr(config, "PLAYER", None), "look", None) or {}).get("chant", "chant")))
    g_chant = np.zeros(len(ms))
    for s in scenes:  # the chant is up at the opening and in the money time
        g_chant[(ms >= s["start"]) & (ms < s["end"])] = {3: .55, 2: .22, 1: .1}.get(s["energy"], .2)
    if scenes:
        g_chant[ms < scenes[0]["end"]] = .5
        g_chant[ms >= scenes[-1]["start"]] = .6
    crowd = crowd + murmur * _ctl(.14 + .06 * en + .5 * _smooth(lift, 80), n) + chant * _ctl(_smooth(g_chant, 250), n)
    beat = loop(_file(track)) * .8 if track else music(sec, scenes)
    # ducking under the voice; the big hits push through
    talk = np.clip(_env(v, 45) / .10, 0, 1)
    hit = np.zeros(len(ms))
    for e in events:
        if e["type"] in ("slam", "block", "swish"):
            hit += np.exp(-np.clip(ms - e["t"], 0, None) / .25) * (ms >= e["t"])
    # the beat drops out just before a live finish and slams back in right after it, so ball, rim and net are heard alone
    hole = np.zeros(len(ms))
    for e in events:
        if e["type"] in ("slam", "block", "swish") and e.get("slow", 1) == 1:
            hole = np.maximum(hole, (ms > e["t"] - .38) & (ms < e["t"] + .3))
    hole = np.interp(ms, ms, _smooth(hole, 18))
    duck = _smooth(talk, 90)
    duck = np.interp(np.arange(len(ms)), np.arange(len(duck)), duck)
    mus = 10 ** (config.MUSIC_VOLUME_DB / 20)
    bed = beat * mus * _ctl((1 - .5 * duck - .25 * np.clip(hit, 0, 1) * (1 - duck)) * (1 - .92 * hole), n) * 1.6
    cr = crowd * _ctl(1 - .4 * duck, n) * .55
    slapback = np.zeros(n)
    d = int(.085 * SR)
    slapback[d:] = band(v, 300, 3500)[:-d] * .07
    room = signal.fftconvolve(band(v, 300, 4000), _ir(1.4, 5))[:n] * .035
    vv = v + slapback + room
    if stems is not None:
        stems.update(voice=vv, music=bed, crowd=cr, fx=fx * .8)
    m = np.stack([vv, vv]) + bed + cr + fx * .8 * _ctl(1 - .1 * duck, n)
    pk = _smooth(np.abs(m).max(0)[:n // 48 * 48].reshape(-1, 48).max(1), 25) * 1.15
    m = m * _ctl(1 / np.maximum(1, pk / .95), n)  # gentle bus limiter
    m = np.tanh(m * .8)
    f = int(.75 * SR)
    m[:, -f:] *= np.linspace(1, 0, f) ** 1.5
    out = Path(out)
    _master(m, out)
    return out
