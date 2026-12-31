"""Offline tool: build the arena crowd (murmur, chant, cheer, groan) from many layered neural voices.

    python3 tools/build_crowd.py assets/sound [chant chant_wolf murmur cheer groan]
Every sound is made here, so there is nothing to license. Run again only to change the crowd.
"""
from __future__ import annotations

import asyncio
import pickle
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import librosa
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import sound, tts  # noqa: E402

SR = sound.SR
CACHE = Path(tempfile.gettempdir()) / "crowd_clips.pkl"
R = np.random.default_rng(8)
VOICES = ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AndrewMultilingualNeural", "en-US-AvaMultilingualNeural",
          "en-US-BrianMultilingualNeural", "en-US-EmmaMultilingualNeural"]
CHANTS = {"chant": "Denny!", "chant_wolf": "Wolf!"}   # one per player; pipeline/players.py names the file in look["chant"]
YELL = ["Yes!", "Wow!", "Let's go!", "Yeah!", "Oh my god!", "Ohhh!", "Woooo!"]
SIGH, TALK = ["Oh!", "No!", "Aww...", "Ohhh..."], ["Did you see that move? What a player, there is nothing like it", "Get me something to drink, the game is about to start",
                                                  "Come on, come on, one more bucket and we are there", "What's the score now? How much time is left?"]


def say(job):
    text, voice = job
    for k in range(5):
        try:
            audio, _ = asyncio.run(tts._edge(text, voice, "+10%", "+15Hz"))
            y, _ = librosa.effects.trim(tts.decode(audio, SR), top_db=30)
            return text, y / (np.abs(y).max() + 1e-6)
        except Exception as e:  # the free service limits bursts
            err = e
            time.sleep(1 + 2 * k)
    print("skip", voice, str(err)[:80])


def stretch_to(y, k):
    """k times longer, same pitch."""
    while k > 1.9:
        y, k = tts._tempo(y, 1 / 1.9), k / 1.9
    return tts._tempo(y, 1 / k)


def pitched(y, st):
    k = 2 ** (st / 12)
    return np.interp(np.arange(0, len(y) - 1, k), np.arange(len(y)), y)


def put(buf, x, t, g):
    i = int(t * SR)
    if i < 0:
        x, i = x[-i:], 0
    n = min(len(x), len(buf) - i)
    if n > 0:
        buf[i:i + n] += x[:n] * g


def far(rng=R):
    return 10 ** (-rng.uniform(0, 15) / 20)


def crowd(clips, sec, n, when, stretch=(1, 1), st=(-3.5, 4)):
    """n people, each with an own distance, pitch, side and timing."""
    stereo = np.zeros((2, int(sec * SR)), np.float32)
    keys = list(clips)
    pool = {}
    for _ in range(n):
        k = keys[R.integers(len(keys))]
        c = clips[k][R.integers(len(clips[k]))]
        s = round(R.uniform(*stretch) * 2) / 2
        key = (k, id(c), s)
        if key not in pool:
            pool[key] = stretch_to(c, s) if s != 1 else c
        x = pitched(pool[key], R.uniform(*st))
        f = min(len(x) // 3, int(.04 * SR))
        x[:f] *= np.linspace(0, 1, f)
        x[-f:] *= np.linspace(1, 0, f)
        g, p = far(), R.uniform(0.1, 0.9)
        for t in when():
            put(stereo[0], x, t, g * np.cos(p * np.pi / 2))
            put(stereo[1], x, t, g * np.sin(p * np.pi / 2))
    return stereo


def save(path, x, bed=0.0, env=None):
    n = x.shape[1]
    x = np.stack([sound.reverb(sound.band(c, 180, 6500), wet=.75) for c in x])[:, :n]
    x /= np.sqrt((x ** 2).mean()) + 1e-9
    if bed:  # the thousands of people you cannot tell apart
        nz = np.stack([sound.roar_noise(n / SR, 21 + i) for i in range(2)])
        nz /= np.sqrt((nz ** 2).mean())
        x = x + nz * bed * (env if env is not None else 1)
    x = np.tanh(x / np.percentile(np.abs(x), 99.5) * .9) * .85
    raw = x.T.astype(np.float32).tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "libvorbis", "-q:a", "5", str(path)], input=raw, check=True)
    print(path.name, round(n / SR, 1), "s")


def loop(x, fade=1.5):
    """Cross-fade the end into the start so the clip can repeat."""
    n = int(fade * SR)
    r = np.sqrt(np.linspace(0, 1, n))
    x[:, :n] = x[:, :n] * r + x[:, -n:] * r[::-1]
    return x[:, :-n]


def main(out: Path, only: list[str]):
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(t, v) for t in [*CHANTS.values()] + YELL + SIGH + TALK for v in VOICES]
    if CACHE.exists():
        got = pickle.loads(CACHE.read_bytes())
    else:
        with ThreadPoolExecutor(3) as p:
            got = [g for g in p.map(say, dict.fromkeys(jobs)) if g]
        CACHE.write_bytes(pickle.dumps(got))
    sel = lambda names: {t: [y for k, y in got if k == t] for t in names}
    for name in [c for c in CHANTS if c in only]:
        # 100 bpm chant: DE-ni ... DE-ni ... (clap clap)
        beat = .6
        chant = crowd(sel([CHANTS[name]]), 12 * beat * 2 + 1.5, 150, lambda: [k * beat * 2 + abs(R.normal(0, .035)) for k in range(13)], (1, 1.4))
        for k in range(13):
            for d in (.5, .75):
                for _ in range(60):
                    t, g, p = (k + d) * beat * 2 + R.normal(0, .014), far() * .55, R.uniform(.1, .9)
                    c = sound.clap(R.integers(1e9))
                    put(chant[0], c, t, g * np.cos(p * 1.57)); put(chant[1], c, t, g * np.sin(p * 1.57))
        save(out / f"{name}.ogg", loop(chant, 1.5), .25)
    if "murmur" in only:
        save(out / "murmur.ogg", loop(crowd(sel(TALK), 16, 170, lambda: [R.uniform(-3, 15)], (1, 1)), 2), .55)
    n = int(5 * SR); t = np.arange(n) / SR
    if "cheer" in only:
        env = np.clip(t / .18, 0, 1) * np.exp(-np.clip(t - 1.3, 0, 9) / 1.25)
        ch = crowd(sel(YELL), 5, 420, lambda: [abs(R.normal(0, .16)) + (R.exponential(.8) if R.random() < .45 else 0)], (1.4, 3.2), (-2, 6)) * env
        for _ in range(900):
            c, tt, g, p = sound.clap(R.integers(1e9)), .4 + R.gamma(2, .8), far() * .4, R.uniform(.1, .9)
            put(ch[0], c, tt, g * np.cos(p * 1.57)); put(ch[1], c, tt, g * np.sin(p * 1.57))
        save(out / "cheer.ogg", ch, .55, env)
    if "groan" in only:
        env2 = np.clip(t / .15, 0, 1) * np.exp(-np.clip(t - .7, 0, 9) / .6)
        save(out / "groan.ogg", (crowd(sel(SIGH), 5, 260, lambda: [abs(R.normal(.05, .12))], (1.6, 3), (-6, 0)) * env2)[:, :int(3.5 * SR)], .3, env2[:int(3.5 * SR)])


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "assets/sound"), sys.argv[2:] or [*CHANTS, "murmur", "cheer", "groan"])
