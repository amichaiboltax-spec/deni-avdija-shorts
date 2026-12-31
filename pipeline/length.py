"""Every Short is exactly TOTAL seconds long: a standing rule of the channel owner.

1. The template writer offers more lines than fit. Lines with a weight ("w") are optional, and `choose()` keeps the
   best set for the time, by the expected reading time of each line.
2. The real voice is never exactly as long as expected. `fit()` closes the rest: it drops an optional line if the voice
   is far too long, changes the tempo a little, and leaves a breath between the lines.
"""
from __future__ import annotations

import itertools
import re

import config

TOTAL = 45.0        # seconds, the finished video
OUTRO = 1.3         # of them: air after the last word
EN = getattr(config, "LANGUAGE", "en") == "en"
# how much more than fits is written and spoken. In Hebrew the Gemini voice reads 15 to 25% faster than the backup voice, in English about the same
SPARE = 1.12 if EN else 1.3
SLOWEST, BREATH = .94, .35   # how far the voice may be slowed down, and the longest pause added after a line


def estimate(line: str, energy: int = 2) -> float:
    """Seconds the voice needs for a line (fitted to 55 spoken lines, off by about 0.1 s per line)."""
    t = line.strip()
    if EN:   # fitted to 33 spoken lines, off by about 0.17 s per line
        return (.384 + .056 * len(re.sub(r"[^\w]", "", t)) - .023 * len(t.split()) + .559 * len(re.findall(r"[!?.]+(?=\s)", t))
                + .377 * len(re.findall(r"[,:](?=\s)", t)) - (.018 if energy == 3 else 0))
    return (.746 + .050 * len(re.sub(r"[^\w]", "", t)) + .073 * len(t.split()) + .60 * len(re.findall(r"[!?.]+(?=\s)", t))
            + .408 * len(re.findall(r"[,:](?=\s)", t)) - (.177 if energy == 3 else 0))


def _sets(scenes: list[dict]):
    """All the ways to leave out optional lines; lines with the same "grp" stay or go together."""
    keys = list(dict.fromkeys(s.get("grp") or id(s) for s in scenes if s.get("w")))
    for r in range(len(keys) + 1):
        for out in itertools.combinations(keys, r):
            yield [s for s in scenes if not s.get("w") or (s.get("grp") or id(s)) not in out]


def choose(scenes: list[dict]) -> list[dict]:
    """The most valuable set of lines that fills the time for a fast reader; fit() drops what the real voice has no time for."""
    room = (TOTAL - OUTRO) * SPARE
    need = {id(s): estimate(s["voiceover"], s["energy"]) for s in scenes}
    return max(_sets(scenes), key=lambda S: sum(s.get("w", 0) for s in S) - 8 * max(0.0, abs(sum(need[id(s)] for s in S) - room) - .8))


def spoken_time(scenes: list[dict]) -> float:
    return sum(estimate(s["voiceover"], s["energy"]) for s in scenes)


def fit(scenes: list[dict], takes: list[dict], sr: int, tempo) -> tuple[list[dict], list[dict], list[float]]:
    """-> the scenes, their takes and the air after each of them, together exactly TOTAL seconds."""
    room = TOTAL - OUTRO
    size = {id(s): len(t["y"]) / sr for s, t in zip(scenes, takes)}
    take = {id(s): t for s, t in zip(scenes, takes)}
    total = lambda S: sum(size[id(s)] for s in S)
    if total(scenes) > room * 1.08:
        scenes = max(_sets(scenes), key=lambda S: sum(s.get("w", 0) for s in S) - 8 * max(0.0, abs(total(S) - room * 1.01) - room * .03))
    takes = [take[id(s)] for s in scenes]
    k = max(SLOWEST, total(scenes) / room)
    if abs(k - 1) > .004:
        takes = [{"y": tempo(t["y"], k), "words": [(a / k, b / k, w) for a, b, w in t["words"]]} for t in takes]
    left = TOTAL - sum(len(t["y"]) for t in takes) / sr
    breath = min(BREATH, max(0.0, left - OUTRO) / max(1, len(takes) - 1))
    gaps = [breath] * (len(takes) - 1)
    return scenes, takes, gaps + [left - sum(gaps)]
