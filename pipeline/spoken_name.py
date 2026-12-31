"""Every time the narration names the player, say his profile's spoken_name (owner's request: "דני פאקינג אבדיה", in English "Deni fucking Avdija").

Only the voice and what is on screen change; title, description, hashtags and tags keep his plain name.
Applying it twice changes nothing.
"""
from __future__ import annotations

import re

import config

_HEB = "\u05d0-\u05ea"


def _pattern(say: str) -> re.Pattern:
    first, rest = say.split(maxsplit=1)
    last = rest.split()[-1]
    # his first name as a word of its own (Hebrew prefixes like ו/ל/ש/כש allowed), with or without his last name,
    # and not already followed by the rest of the spoken name
    return re.compile(rf"(?<![{_HEB}])([ובלמשהכ]{{0,2}}){first}(?: {re.escape(last)})?(?![{_HEB}])(?! {re.escape(rest)})")


def _pattern_en(say: str) -> re.Pattern:
    first, rest = say.split(maxsplit=1)
    last = rest.split()[-1]
    # "Deni" or "Deni Avdija" (also "Deni's"), not already followed by the rest of the spoken name
    return re.compile(rf"(?<![\w-])(){first}(?: {re.escape(last)})?(?![\w-])(?! {re.escape(rest)})")


def _say() -> str:
    if getattr(config, "LANGUAGE", "he") == "en":
        return config.PLAYER.spoken_name_en
    return config.PLAYER.spoken_name


def text(t, say: str | None = None):
    say = _say() if say is None else say
    if not say or not isinstance(t, str):
        return t
    pat = _pattern(say) if re.search(f"[{_HEB}]", say) else _pattern_en(say)
    return pat.sub(lambda m: m.group(1) + say, t)


def scenes(items: list[dict]) -> list[dict]:
    for sc in items:
        for k in ("voiceover", "on_screen_text"):
            if k in sc:
                sc[k] = text(sc[k])
    return items


def apply(short: dict) -> dict:
    scenes(short.get("scenes", []))
    sc = short.get("script")
    if isinstance(sc, dict) and sc.get("full_text"):
        sc["full_text"] = text(sc["full_text"])
        sc["word_count"] = len(sc["full_text"].split())
    return short
