"""Central configuration. Every value can be overridden with an environment variable."""
from __future__ import annotations

import os
from pathlib import Path

from pipeline import players

ROOT = Path(__file__).resolve().parent

# --- Player -----------------------------------------------------------------
PLAYER = players.get(os.getenv("PLAYER") or "avdija")   # profile from pipeline/players.py
PLAYER_NAME, PLAYER_NAME_HE, PLAYER_JERSEY = PLAYER.name, PLAYER.name_he, PLAYER.jersey
# language of the videos: narration, captions, title, description (owner's decision 2026-12-31: English)
LANGUAGE = os.getenv("LANGUAGE", "en").strip().lower()
# three days back, so a failed or late morning run is made up for on the next one.
# Games that already have a video are skipped with the state file.
LOOKBACK_HOURS = int(os.getenv("LOOKBACK_HOURS", "72"))

# --- Writer: "gemini" (free tier), "claude" (paid), "template" (free, offline) or "auto" --------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto")


def llm_provider() -> str:
    """auto = Gemini free tier if GEMINI_API_KEY is set, else Claude if ANTHROPIC_API_KEY, else templates."""
    if LLM_PROVIDER != "auto":
        return LLM_PROVIDER
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "claude"
    return "template"


# --- Claude (optional, paid) -------------------------------------------------
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "medium")
USE_WEB_RESEARCH = os.getenv("USE_WEB_RESEARCH", "true").lower() == "true"

# --- Voice-over (free) --------------------------------------------------------
# auto = Gemini TTS (free tier) when GEMINI_API_KEY is set, otherwise edge-tts (no key)
TTS_ENGINE = os.getenv("TTS_ENGINE", "auto")
GEMINI_VOICE = os.getenv("GEMINI_VOICE", "Fenrir")  # excitable male voice
GEMINI_TTS_MODELS = os.getenv("GEMINI_TTS_MODELS",
                              "gemini-3.1-flash-tts-preview,gemini-3.8-flash-tts,gemini-3.8-flash-lite-tts").split(",")
# multilingual neural voice: speaks Hebrew with a much wider pitch range than he-IL-AvriNeural
TTS_VOICE = os.getenv("TTS_VOICE", "en-US-BrianMultilingualNeural")

# --- Video ------------------------------------------------------------------
WIDTH, HEIGHT, FPS = 1080, 1920, 30
FONT_PATH = Path(os.getenv("FONT_PATH", str(ROOT / "assets" / "fonts" / "Heebo.ttf")))
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/heebo/Heebo%5Bwght%5D.ttf"
MUSIC_DIR = ROOT / "assets" / "music"  # drop royalty-free .mp3 files here (optional)
MUSIC_VOLUME_DB = float(os.getenv("MUSIC_VOLUME_DB", "-12.5"))

# --- YouTube ----------------------------------------------------------------
CLIENT_SECRETS_FILE = Path(os.getenv("YOUTUBE_CLIENT_SECRETS", str(ROOT / "client_secrets.json")))
TOKEN_FILE = Path(os.getenv("YOUTUBE_TOKEN_FILE", str(ROOT / "token.json")))
YOUTUBE_PRIVACY = os.getenv("YOUTUBE_PRIVACY", "public")  # private | unlisted | public
YOUTUBE_CATEGORY_ID = os.getenv("YOUTUBE_CATEGORY_ID", "17")  # 17 = Sports

# --- Paths ------------------------------------------------------------------
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", str(ROOT / "output")))
STATE_FILE = ROOT / "state" / PLAYER.state_file
