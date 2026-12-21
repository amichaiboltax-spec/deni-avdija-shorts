"""Hebrew neural voice-over with word timings (edge-tts, no API key)."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import edge_tts

import config


async def _synth(text: str, out: Path) -> list[tuple[float, float, str]]:
    com = edge_tts.Communicate(text, config.TTS_VOICE, rate=config.TTS_RATE, boundary="WordBoundary")
    words = []
    with open(out, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7
                words.append((st, st + ch["duration"] / 1e7, ch["text"]))
    return words


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def synthesize(text: str, out: Path, retries: int = 3) -> dict:
    last = None
    for _ in range(retries):
        try:
            words = asyncio.run(_synth(text, out))
            dur = duration(out)
            if not words:  # spread words evenly if the service returned no boundaries
                toks = text.split()
                step = dur / max(len(toks), 1)
                words = [(i * step, (i + 1) * step, w) for i, w in enumerate(toks)]
            # keep the original punctuation from the script for captions
            toks = text.split()
            if len(toks) == len(words):
                words = [(a, b, t) for (a, b, _), t in zip(words, toks)]
            return {"path": str(out), "duration": dur, "words": words}
        except Exception as e:  # network hiccups
            last = e
    raise RuntimeError(f"TTS failed: {last}")
