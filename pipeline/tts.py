"""Sports-announcer voice-over with word timings. Free.

1. Gemini TTS (free tier, needs GEMINI_API_KEY): one acted take of the whole script in the style of a live
   basketball commentator. It returns no timings, so every word is located by aligning the take (DTW on
   spectral features) with a plain edge-tts reading of the same text, whose word times are known.
2. edge-tts (no key): expressive neural voice, faster and higher on the shouted lines.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import edge_tts
import numpy as np

import config

SR = 24000
PACE = 1.0  # longest take allowed, relative to a plain reading of the same text
ENERGY = {1: ("+8%", "+0Hz"), 2: ("+16%", "+6Hz"), 3: ("+24%", "+22Hz")}
# Keep it to one short line in this form: longer notes or [tags] get read aloud.
STYLE = "Say like an excited sports commentator, very fast: "

# plain word -> the word with vowel signs, for names a voice would read wrong. Captions keep the plain word.
EN = getattr(config, "LANGUAGE", "en") == "en"
# the owner's rule: "Deni" with an e as in "ten", never "Danny" or "Deeny". One word stays one word, so the word times still fit.
SAY = {"Deni": "Denny", "Avdija": "Avdeeya"} if EN else getattr(getattr(config, "PLAYER", None), "say", None) or {"דני": "דֶנִי"}


def spoken(text: str) -> str:
    if EN:
        for word, said in SAY.items():
            text = re.sub(rf"\b{word}\b", said, text)
        return text
    for word, said in SAY.items():   # also after the prefixes that Hebrew glues to a name: ודני, שדני, כשדני
        text = re.sub(rf"(?<![\w\u0591-\u05c7])([ושלבמכה]{{0,3}}){word}(?![\w\u0591-\u05c7])", rf"\g<1>{said}", text)
    return text


# ------------------------------------------------------------------ edge-tts
async def _edge(text: str, voice: str, rate: str, pitch: str) -> tuple[bytes, list]:
    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    audio, words = b"", []
    async for ch in com.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            st = ch["offset"] / 1e7
            words.append((st, st + ch["duration"] / 1e7, ch["text"]))
    return audio, words


def decode(data: bytes, sr: int = SR) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                       input=data, capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def _match(tokens: list[str], words: list) -> list[tuple[float, float]]:
    """Times for the script's own tokens. The service may split or merge words, so match by letters."""
    letters = lambda t: len(re.sub(r"[^\w]", "", t)) or 1
    tot_a, tot_b = sum(map(letters, tokens)), sum(letters(w[2]) for w in words)
    xs, ts, n = [0.0], [words[0][0]], 0
    for a, b, t in words:  # piecewise-linear letters -> time
        xs += [n / tot_b + 1e-9, (n + letters(t)) / tot_b]
        ts += [a, b]
        n += letters(t)
    out, n = [], 0
    for t in tokens:
        a = np.interp(n / tot_a + 2e-3, xs, ts)
        n += letters(t)
        out.append((float(a), float(np.interp(n / tot_a - 2e-3, xs, ts))))
    return out


def edge_line(text: str, energy: int, voice: str) -> tuple[np.ndarray, list]:
    rate, pitch = ENERGY.get(energy, ENERGY[2])
    last = None
    for k in range(5):
        try:
            audio, words = asyncio.run(asyncio.wait_for(_edge(text, voice, rate, pitch), 60))
            y = decode(audio)
            toks = text.split()
            if not words:
                step = len(y) / SR / len(toks)
                return y, [(i * step, (i + 1) * step) for i in range(len(toks))]
            return y, _match(toks, words)
        except Exception as e:  # network hiccups, burst limits
            last = e
            time.sleep(1 + 2 * k)
    raise RuntimeError(f"TTS failed: {last}")


# ------------------------------------------------------------------ Gemini
def gemini_take(lines: list[tuple[str, int]]) -> np.ndarray:
    import requests
    text = STYLE + " ".join(t for t, _ in lines)
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": config.GEMINI_VOICE}}}}}
    key, errors = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"), []
    for model in config.GEMINI_TTS_MODELS:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model.strip()}:generateContent",
                              json=body, headers={"x-goog-api-key": key}, timeout=240)
            if not r.ok:
                raise RuntimeError(f"HTTP {r.status_code} {r.json().get('error', {}).get('message', '')[:120]}")
            blob = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
            data = base64.b64decode(blob["data"])
            if data[:4] == b"RIFF":
                return decode(data)
            m = re.search(r"rate=(\d+)", blob.get("mimeType", ""))
            y = np.frombuffer(data[:len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
            sr = int(m.group(1)) if m else SR
            return y if sr == SR else np.interp(np.arange(0, len(y), sr / SR), np.arange(len(y)), y).astype(np.float32)
        except Exception as e:
            errors.append(f"{model}: {str(e)[:160]}")
    raise RuntimeError(" | ".join(errors))


def _features(y: np.ndarray, hop: int) -> np.ndarray:
    import librosa
    norm = lambda x: (x - x.mean(1, keepdims=True)) / (x.std(1, keepdims=True) + 1e-6)
    m = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=14, hop_length=hop, n_fft=1024, fmin=100, fmax=7000)[1:]
    e = librosa.power_to_db(librosa.feature.rms(y=y, hop_length=hop, frame_length=1024) ** 2 + 1e-7)
    return np.vstack([norm(m), norm(librosa.feature.delta(m, width=5)), 1.5 * norm(e), 1.5 * norm(librosa.feature.delta(e, width=5))])


def _voiced_spans(y: np.ndarray, top_db: float = 34) -> list[tuple[int, int]]:
    import librosa
    return [tuple(map(int, s)) for s in librosa.effects.split(y, top_db=top_db, frame_length=1024, hop_length=256)]


def _tight(y: np.ndarray, keep: float = 0.10) -> np.ndarray:
    """Remove dead air between phrases before the alignment."""
    out, pad = [], int(keep * SR / 2)
    for a, b in _voiced_spans(y):
        out.append(y[max(0, a - pad):b + pad])
    return np.concatenate(out) if out else y


def _tempo(y: np.ndarray, k: float) -> np.ndarray:
    """Speed up without changing the pitch."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", f"atempo={k:.4f}",
                        "-f", "f32le", "-"], input=y.astype(np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def align(take: np.ndarray, ref: np.ndarray, ref_words: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Word times inside the take. Anything before or after the script (the model sometimes reads its instruction) is skipped."""
    import librosa
    hop = 480  # 20 ms
    A, Bf = _features(ref, hop), _features(take, hop)
    # librosa swaps the roles when the reference is the longer one, so make sure it never is
    Bf = np.pad(Bf, ((0, 0), (0, max(0, A.shape[1] + 50 - Bf.shape[1]))), constant_values=-6.0)
    _, path = librosa.sequence.dtw(A, Bf, metric="euclidean", subseq=True,
                                   step_sizes_sigma=np.array([[1, 1], [1, 2], [2, 1], [1, 3], [3, 1]]),
                                   weights_mul=np.array([1, 1.15, 2.1, 1.35, 3.3]))  # cost per unit of script
    path = path[::-1] * hop / SR
    f = lambda t: float(np.interp(t, path[:, 0], path[:, 1]))
    return [[(f(a), f(b)) for a, b in ws] for ws in ref_words]


def split_lines(take: np.ndarray, ref: np.ndarray, words: list) -> tuple[list[float], list]:
    """Where every line starts in the take. Lines end at a pause, so all the pauses are candidates and the best combination wins
    (how well each stretch sounds like its line, a sensible length, and a real breath at the border). Then words inside each line."""
    import librosa
    hop, fps = 480, SR // 480
    steps, cost = np.array([[1, 1], [1, 2], [2, 1], [1, 3], [3, 1]]), np.array([1, 1.15, 2.1, 1.35, 3.3])
    R, T = _features(ref, hop), _features(take, hop)
    db = librosa.power_to_db(librosa.feature.rms(y=take, frame_length=960, hop_length=hop)[0] ** 2 + 1e-9)
    # candidates: every dip in the level; a real pause counts as a deeper breath
    from scipy.signal import find_peaks
    top = np.percentile(db, 90)
    dips, _ = find_peaks(-db, prominence=5, distance=3)
    quiet = db < top - 17
    borders, breath = [0], [0.5]
    for i in dips:
        a = b = int(i)
        while a > 0 and quiet[a - 1]:
            a -= 1
        while b < len(db) - 1 and quiet[b + 1]:
            b += 1
        mid = (a + b) // 2 if quiet[i] else int(i)
        if 5 < mid - borders[-1] and mid < T.shape[1] - 5:
            borders.append(mid)
            breath.append((b - a) / fps if quiet[i] else 0.0)
    borders.append(T.shape[1])
    breath.append(0.5)
    edges = [int((w[0][0] - 0.04) * fps) for w in words] + [R.shape[1]]
    edges[0] = 0
    speed = T.shape[1] / R.shape[1]
    n, m = len(words), len(borders)
    best, back = np.full((n + 1, m), np.inf), np.zeros((n + 1, m), int)
    best[0, 0] = 0
    for k in range(n):
        X = R[:, edges[k]:edges[k + 1]]
        for i in range(m):
            if not np.isfinite(best[k, i]):
                continue
            want = X.shape[1] * speed
            js = [j for j in range(i + 1, m) if 0.5 < (borders[j] - borders[i]) / want < 2.0]
            if not js or abs(borders[i] - edges[k] * speed) > 0.2 * T.shape[1]:
                continue
            try:  # one pass gives the cost of ending at any of the candidates
                D = librosa.sequence.dtw(X, T[:, borders[i]:borders[js[-1]]], metric="euclidean", step_sizes_sigma=steps, weights_mul=cost, backtrack=False)
            except librosa.ParameterError:
                continue
            for j in js:
                r = (borders[j] - borders[i]) / want
                c = best[k, i] + D[-1, borders[j] - borders[i] - 1] + X.shape[1] * 8 * np.log(r) ** 2 - 60 * min(breath[j], 0.5)
                if c < best[k + 1, j]:
                    best[k + 1, j], back[k + 1, j] = c, i
    if not np.isfinite(best[n, m - 1]):
        raise RuntimeError("the take does not match the script")
    path = [m - 1]
    for k in range(n, 0, -1):
        path.append(back[k, path[-1]])
    path = [borders[i] for i in path[::-1]]
    al = []
    for k, ws in enumerate(words):
        X, Y = R[:, edges[k]:edges[k + 1]], T[:, path[k]:path[k + 1]]
        _, wp = librosa.sequence.dtw(X, Y, metric="euclidean", step_sizes_sigma=steps, weights_mul=cost)
        wp = wp[::-1]
        f = lambda t: float(np.interp(t * fps - edges[k], wp[:, 0], wp[:, 1]) + path[k]) / fps
        al.append([(f(a), f(b)) for a, b in ws])
    return [p / fps for p in path], al


# ------------------------------------------------------------------ the whole narration
def narrate(scenes: list[dict]) -> tuple[list[dict], str]:
    """-> per scene {"y": samples, "words": [(start, end, text)]} and the name of the voice that was used."""
    out, voice = _narrate([{**s, "voiceover": spoken(s["voiceover"])} for s in scenes])
    for o, s in zip(out, scenes):   # the captions show the plain spelling
        o["words"] = [(a, b, t) for (a, b, _), t in zip(o["words"], s["voiceover"].split())]
    return out, voice


def _narrate(scenes: list[dict]) -> tuple[list[dict], str]:
    lines = [(s["voiceover"], int(s.get("energy") or 2)) for s in scenes]
    use_gemini = config.TTS_ENGINE in ("auto", "gemini") and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    if use_gemini:
        try:
            return _narrate_gemini(lines), f"gemini/{config.GEMINI_VOICE}"
        except Exception as e:
            print(f"  gemini voice skipped: {str(e)[:300]}")
    out = []
    with ThreadPoolExecutor(3) as pool:
        takes = list(pool.map(lambda l: edge_line(l[0], l[1], config.TTS_VOICE), lines))
    for (t, _), (y, w) in zip(lines, takes):
        out.append(_cut(y, w, t))
    return out, f"edge/{config.TTS_VOICE}"


def _cut(y: np.ndarray, words: list[tuple[float, float]], text: str, lead: float = 0.05, tail: float = 0.12) -> dict:
    a = max(0.0, words[0][0] - lead)
    b = min(len(y) / SR, words[-1][1] + tail)
    seg = y[int(a * SR):int(b * SR)].copy()
    n = min(len(seg) // 2, int(0.012 * SR))
    seg[:n] *= np.linspace(0, 1, n)
    seg[-n:] *= np.linspace(1, 0, n)
    return {"y": seg, "words": [(max(0.0, s - a), e - a, t) for (s, e), t in zip(words, text.split())]}


def _narrate_gemini(lines: list[tuple[str, int]]) -> list[dict]:
    take = _tight(gemini_take(lines))
    ref, words, t0 = [], [], 0.0
    with ThreadPoolExecutor(3) as pool:
        plain = list(pool.map(lambda l: edge_line(l[0], 2, config.TTS_VOICE), lines))
    for y, w in plain:
        a, b = max(0.0, w[0][0] - 0.04), min(len(y) / SR, w[-1][1] + 0.06)
        ref.append(y[int(a * SR):int(b * SR)])
        words.append([(t0 + s - a, t0 + e - a) for s, e in w])
        t0 += b - a
    ref = np.concatenate(ref)
    al = align(take, ref, words)
    a, b = max(0.0, al[0][0][0] - 0.12), min(len(take) / SR, al[-1][-1][1] + 0.3)
    take = take[int(a * SR):int(b * SR)]
    ratio = len(take) / len(ref)
    if not 0.55 < ratio < 1.5:
        raise RuntimeError(f"take length is off (x{ratio:.2f}), probably skipped or added text")
    if ratio > PACE:  # an over-dramatic, slow take: bring it to the pace of a play-by-play
        take = _tempo(take, min(1.35, ratio / PACE))
    cuts, al = split_lines(take, ref, words)
    out = []
    for i, (text, _) in enumerate(lines):
        a, b = cuts[i], cuts[i + 1]
        if b - a < 0.35:
            raise RuntimeError(f"line {i + 1} was lost in the take ({b - a:.2f}s)")
        seg = take[int(a * SR):int(b * SR)].copy()
        # stay seamless: the take runs on across the scenes, only real dead air at the borders is shortened
        sp = _voiced_spans(seg)
        s0, s1 = max(0, sp[0][0] - int(.14 * SR)), min(len(seg), sp[-1][1] + int(.16 * SR))
        seg, a = seg[s0:s1], a + s0 / SR
        n = int(0.004 * SR)
        seg[:n] *= np.linspace(0, 1, n)
        seg[-n:] *= np.linspace(1, 0, n)
        d = len(seg) / SR
        ws, prev = [], sp[0][0] / SR - s0 / SR
        for (s, e), t in zip(al[i], text.split()):
            s = float(np.clip(s - a, prev, d - 0.05))
            e = float(np.clip(e - a, s + 0.05, d))
            ws.append((s, e, t))
            prev = s + 0.04
        out.append({"y": seg, "words": ws})
    return out
