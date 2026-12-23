"""Step 1: turn the box score into a verified fact sheet + post-game reactions from the web."""
from __future__ import annotations

import json

import config
from pipeline import gemini_client

RESEARCH_PROMPT = """You are a sports researcher for a Hebrew YouTube Shorts channel about {player}.
Below is the official ESPN data for his game. Use web search to add ONLY verified, sourced facts:

1. Post-game quotes (from {player}, his coach, teammates, opponents) - exact wording + who said it + source URL.
2. How US media and Israeli media (ynet / Sport5 / ONE / Walla / Haaretz etc.) framed the game.
3. Season context: team record, streaks, his season averages vs. this game, any career-high or milestone.
4. 3-4 standout moments (dunks, clutch threes, key assists, defensive plays, runs) with quarter and clock if known.
5. "The story of the game": the one turn/drama that makes this performance viral.

Rules: never invent a quote. If you cannot find something, say "not found". Keep numbers exactly as in the box score.
Return a JSON object (no prose around it) with keys:
quotes[{{speaker, quote, source_url}}], media_angles[{{outlet, angle, source_url}}], season_context (string),
key_moments[{{description, period, clock}}], story_of_the_game (string), viral_angle (string), sources[string].

ESPN DATA:
{game_json}
"""


def _compact_game(game: dict) -> dict:
    g = dict(game)
    g.pop("all_player_plays", None)
    g["stats"] = {k: v for k, v in g["stats"].items() if k != "raw"}
    return g


def _parse(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        return {"raw_notes": text}


def research(game: dict) -> dict:
    """ESPN facts + (if an LLM key is set) quotes and media reactions found on the web."""
    facts = {"game": _compact_game(game), "web": None}
    if not config.USE_WEB_RESEARCH:
        return facts
    prompt = RESEARCH_PROMPT.format(player=config.PLAYER_NAME,
                                    game_json=json.dumps(_compact_game(game), ensure_ascii=False, indent=1))
    provider = config.llm_provider()
    try:
        if provider == "claude":
            from pipeline import claude_client
            resp = claude_client.create(
                max_tokens=16000,
                thinking={"type": "adaptive"},
                output_config={"effort": config.CLAUDE_EFFORT},
                tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 8}],
                messages=[{"role": "user", "content": prompt}],
            )
            facts["web"] = _parse(claude_client.text_of(resp))
        elif provider == "gemini" and gemini_client.GROUNDING:
            facts["web"] = _parse(gemini_client.grounded_research(prompt))
    except Exception as e:  # research is a bonus; never block the video on it
        print(f"  web research skipped: {e}")
    facts["provider"] = provider
    return facts
