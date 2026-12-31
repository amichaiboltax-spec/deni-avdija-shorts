"""Step 2: write the Short (script, scenes, metadata) in the viral-explainer-shorts style."""
from __future__ import annotations

import json

import config
from pipeline import gemini_client, spoken_name, template_writer, template_writer_en

VISUAL_TYPES = ["hook", "scoreboard", "stat", "moment", "quote", "comparison", "cta"]
# what the 3D player does in the scene (engine/plays.js)
PLAYS = ["dunk", "layup", "three", "ft", "assist", "assist3", "rebound", "putback", "block", "steal", "cross", "hero", "celebrate", "arena"]

# This JSON is the contract between the writer, the renderer and the uploader.
# Hand-written or externally produced JSON with the same keys can be fed straight to
# `check_deni_game.py --from-json` (see docs/short_schema.md).
SHORT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "title_options", "reversal", "description", "hashtags", "tags",
                 "thumbnail_text", "script", "scenes"],
    "properties": {
        "title": {"type": "string"},
        "title_options": {"type": "array", "items": {"type": "string"}},
        "reversal": {"type": "string"},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "thumbnail_text": {"type": "string"},
        "script": {
            "type": "object", "additionalProperties": False,
            "required": ["full_text", "word_count"],
            "properties": {"full_text": {"type": "string"}, "word_count": {"type": "integer"}},
        },
        "scenes": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["id", "start", "end", "beat", "voiceover", "on_screen_text", "visual_type",
                             "visual", "big_number", "camera", "face", "image_prompt", "sfx", "play", "energy"],
                "properties": {
                    "id": {"type": "integer"},
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "beat": {"type": "string"},
                    "voiceover": {"type": "string"},
                    "on_screen_text": {"type": "string"},
                    "visual_type": {"type": "string", "enum": VISUAL_TYPES},
                    "visual": {"type": "string"},
                    "big_number": {"type": "string"},
                    "camera": {"type": "string", "enum": ["push_in", "pull_out", "pan_left", "pan_right", "static"]},
                    "face": {"type": "string", "enum": ["deadpan", "shock", "smile", "angry", "smirk"]},
                    "image_prompt": {"type": "string"},
                    "sfx": {"type": "string"},
                    "play": {"type": "string", "enum": PLAYS},
                    "energy": {"type": "integer", "enum": [1, 2, 3]},
                },
            },
        },
    },
}

SYSTEM = f"""You write viral Hebrew YouTube Shorts about {config.PLAYER_NAME} ({config.PLAYER_NAME_HE}), the Israeli NBA player. After the first mention call him {config.PLAYER.nick_he}.
Style: the "viral explainer Short" formula, adapted to a game recap.

FORMULA: one strange/surprising thing happened, people doubted it, it got bigger, one everyday comparison explains it, the last line lands the punch.
- HOOK (0-3 s): one sentence, no greeting/intro/title card. Strange act + exact number + danger/stakes. The first frame already shows the action.
- Context with the turn phrase "תבינו," early (2-7 s), and again to open the reveal (30-50 s).
- A REVERSAL of who was right (the doubters, the rival, the critics) - this matters more than anything else.
- Give the doubt/mockery to an authority (a coach, a pundit, the opponent's star) ONLY if the research supports it; otherwise frame it as "everyone thought".
- One exact number that matters. Plant a detail early and pay it off at the end.
- One household comparison that explains the mechanism (e.g. "זה כמו...").
- Link beats with consequence words (אבל, אז, עד ש, באותו רגע), never "ואז" chains.
- A small joke every 8-10 seconds (a face, a sign, a caption).
- LENGTH: the video is exactly 45 seconds = 95-110 Hebrew words, 9-12 sentences mixing long lines and short jabs.
- VOICE: a fired-up play-by-play announcer. Short bursts, a question and its answer, "..." before a finish and "!" on it.
- Natural spoken Hebrew, TTS-friendly: write numbers as words when they are spoken ("שלושים ושתיים נקודות"), no abbreviations, no English inside the voice-over except names that TTS reads well.
- ENDING: the punch line, then ONE short call to action of at most 6 words (e.g. "תעשו מנוי, מחר יש עוד משחק."). The CTA is the last scene, max 2.5 s.

SCENES: a new scene every 2-4 seconds (so ~11-15 scenes). For each scene give:
voiceover (the exact narration slice; all voiceovers concatenated = full_text), on_screen_text (1-5 words of Hebrew, a fact or a joke sign),
visual_type (one of {VISUAL_TYPES}), visual (what is drawn, in Hebrew), big_number (a stat to show huge, e.g. "32", "7/9", or ""),
camera, face and image_prompt (not used by the 3D engine, keep them short),
play (what the 3D player does; it must match the narration: dunk only if the line is about a dunk or a scoring total), energy (1 calm, 2 charged, 3 shouted),
sfx (sound effect cue). start/end are planned seconds.

FACTS: use ONLY facts from the research JSON. Never invent quotes, numbers, or moments. If a quote is in the research, you may paraphrase it in Hebrew and name the speaker.

METADATA:
- title: Hebrew, 4-8 words, names the mystery not the answer, no emoji, ends with " #Shorts" (counted outside the 4-8 words). Max 100 characters.
- title_options: 3 alternatives. reversal: one line describing the reversal.
- description: Hebrew, 2-4 short lines (hook + key stats line + "המקור: ESPN"), then the hashtags line.
- hashtags: 5-8 including {' '.join(config.PLAYER.hashtags)} #NBA #Shorts. tags: 15-25 SEO tags in Hebrew and English (total under 450 characters).
- thumbnail_text: 2-4 Hebrew words.
"""


def validate(short: dict) -> list[str]:
    """Quality gate: anything that fails here falls back to the template writer."""
    problems = []
    scenes = short.get("scenes") or []
    words = sum(len(str(sc.get("voiceover", "")).split()) for sc in scenes)
    if len(scenes) < 8:
        problems.append(f"only {len(scenes)} scenes")
    if not 90 <= words <= 210:
        problems.append(f"{words} words (want 110-170)")
    if any(not str(sc.get("voiceover", "")).strip() for sc in scenes):
        problems.append("empty voice-over")
    if not short.get("title"):
        problems.append("no title")
    hebrew = sum("\u0590" <= ch <= "\u05ff" for sc in scenes for ch in sc.get("voiceover", ""))
    if hebrew < words * 2:
        problems.append("voice-over is not Hebrew")
    return problems


def _llm(facts: dict, provider: str) -> dict:
    prompt = ("Research JSON for the latest game:\n" + json.dumps(facts, ensure_ascii=False, indent=1)
              + "\n\nWrite the Short. Return only the JSON object.")
    if provider == "gemini":
        return gemini_client.structured(SYSTEM, prompt, SHORT_SCHEMA)
    from pipeline import claude_client
    resp = claude_client.create(
        max_tokens=16000,
        thinking={"type": "adaptive"},
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SHORT_SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return json.loads(claude_client.text_of(resp))


def write_short(facts: dict) -> dict:
    # after any polish, so a rewrite can never drop the owner's way of naming the player
    return spoken_name.apply(_write_short(facts))


def _write_short(facts: dict) -> dict:
    if config.LANGUAGE == "en":
        # English: the fact-locked template only. The Gemini polish and the Claude prompt are Hebrew-only for now.
        return template_writer_en.write_short(facts)
    provider = config.llm_provider()
    short = None
    if provider == "gemini":
        # free path: accurate template script, then a fact-locked style polish by Gemini
        base = template_writer.write_short(facts)
        try:
            from pipeline import polish
            return polish.polish(base)
        except Exception as e:
            print(f"  gemini polish skipped: {e}")
            return base
    if provider == "claude":
        for attempt in range(2):
            try:
                cand = _llm(facts, provider)
                problems = validate(cand)
                if not problems:
                    short = cand
                    short["writer"] = provider
                    break
                print(f"  {provider} script rejected: {problems}")
            except Exception as e:
                print(f"  {provider} script failed: {e}")
    if short is None:
        print("  using the free template writer")
        return template_writer.write_short(facts)
    short["schema_version"] = "1.0"
    short["game"] = facts.get("game")
    return short
