"""Free 'polish' pass: Gemini rewrites the template script for rhythm and punch, never for facts.

Each rewritten scene must keep exactly the numbers and names of the original scene, otherwise the
original line is kept. In a test, letting the free model write from scratch produced a made-up
play, so it is never allowed to add facts here.
"""
from __future__ import annotations

import json
import re

import config
from pipeline import gemini_client, template_writer
from pipeline.players import PLAYERS

NUM_WORDS = set(w for lst in (template_writer.F_UNITS, template_writer.M_UNITS, template_writer.F_TEENS,
                              template_writer.M_TEENS, template_writer.TENS) for x in lst for w in x.split() if w)
NUM_WORDS |= {"מאה", "שתי", "שני", "אפס", "פלוס", "מינוס", "עשרה", "עשר"}

ACTION = re.compile("טביע|שלשה|חטיפ|חוטף|חסימ|חוסם|מוסר|ריבאונד|פנימה|בפנים|אסיסט|מושלם|עונשין|להארכה")  # the picture is timed to these words

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "scenes": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "voiceover": {"type": "string"},
                           "on_screen_text": {"type": "string"}},
            "required": ["id", "voiceover", "on_screen_text"]}},
    },
    "required": ["title", "scenes"],
}

SYSTEM = f"""אתה עורך תסריטים של סרטוני Shorts ויראליים בעברית על {config.PLAYER_NAME_HE}.
תקבל תסריט שכל העובדות בו נכונות, בסגנון של שדרן כדורסל בשידור חי. תפקידך רק לחדד ניסוח: עברית מדוברת,
משפטים קצרצרים, קצב, מתח לפני הסיומת וצעקה עליה. חוקים נוקשים:
- אסור להוסיף, להסיר או לשנות שום עובדה, מספר, שם, רבע או מהלך. כל מספר נשאר בדיוק כפי שהוא, במילים.
- אותו מספר סצנות, אותו id, אותו סדר. כל סצנה באורך דומה (עד 25% יותר מילים).
- לשמור על סימני הקריאה, השאלה ושלוש הנקודות, ועל מילות המהלך (מטביע, שלשה, חוטף, חוסם, מוסר, ריבאונד, פנימה, בפנים), כי התמונה מסונכרנת אליהן.
- לקרוא לשחקן בדיוק כמו בשורה המקורית ({config.PLAYER_NAME_HE} או {config.PLAYER.nick_he}), בלי כינויים אחרים.
- לשמור על "תבינו:" איפה שהוא מופיע, ועל משפט הסיום והקריאה לפעולה.
- התאמת מין ומספר בעברית (שתים עשרה נקודות, שנים עשר ריבאונדים).
- on_screen_text: עד 5 מילים, ספרות מותרות, אותם מספרים בלבד.
- כותרת: 4 עד 8 מילים, בלי אימוג'י, מציגה את התעלומה ולא את התשובה."""


def _facts(text: str) -> tuple[set, set]:
    words = re.findall(r"[\u0590-\u05ffA-Za-z0-9'\"+-]+", text)
    nums = {w.lstrip("ו") for w in words if w.lstrip("ו") in NUM_WORDS} | set(re.findall(r"\d+", text))
    latin = {w for w in words if re.fullmatch(r"[A-Za-z]{2,}", w)}
    return nums, latin


def _names(text: str) -> set[str]:
    """Which covered players are named: two of them are called Danny, so a swapped name is a wrong fact."""
    return {w for p in PLAYERS.values() for w in p.name_he.split() if w in text}


def polish(short: dict) -> dict:
    src = [{"id": s["id"], "voiceover": s["voiceover"], "on_screen_text": s["on_screen_text"]}
           for s in short["scenes"]]
    out = gemini_client.structured(SYSTEM, json.dumps({"title": short["title"], "scenes": src},
                                                      ensure_ascii=False, indent=1), SCHEMA)
    by_id = {s.get("id"): s for s in out.get("scenes", [])}
    kept = 0
    for s in short["scenes"]:
        new = by_id.get(s["id"])
        if not new:
            continue
        vo, txt = new.get("voiceover", "").strip(), new.get("on_screen_text", "").strip()
        ok = (vo and _facts(vo) == _facts(s["voiceover"]) and _names(vo) == _names(s["voiceover"])
              and set(re.findall(r"\d+", txt)) <= set(re.findall(r"\d+", s["on_screen_text"] + s["voiceover"]))
              and vo.count("!") >= min(1, s["voiceover"].count("!"))
              and set(ACTION.findall(s["voiceover"])) <= set(ACTION.findall(vo))
              and 0.6 <= len(vo.split()) / max(len(s["voiceover"].split()), 1) <= 1.3
              and sum("\u0590" <= c <= "\u05ff" for c in vo) > len(vo) * 0.5)
        if ok:
            s["voiceover"], s["on_screen_text"] = vo, txt or s["on_screen_text"]
            kept += 1
    title = (out.get("title") or "").replace("#Shorts", "").strip()
    if 3 <= len(title.split()) <= 9 and not re.search(r"\d", title) and _names(title) == _names(short["title"]):
        short["title_options"] = [title] + short.get("title_options", [])
        short["title"] = title + " #Shorts"
    short["script"]["full_text"] = " ".join(s["voiceover"] for s in short["scenes"])
    short["writer"] = f"template+gemini-polish ({kept}/{len(short['scenes'])} scenes rewritten)"
    return short
