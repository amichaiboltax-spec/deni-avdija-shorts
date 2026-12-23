"""Central configuration. Every value can be overridden with an environment variable."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# --- Player -----------------------------------------------------------------
PLAYER_NAME = os.getenv("PLAYER_NAME", "Deni Avdija")
PLAYER_NAME_HE = os.getenv("PLAYER_NAME_HE", "דני אבדיה")
PLAYER_JERSEY = os.getenv("PLAYER_JERSEY", "8")
LOOKBACK_HOURS = int(os.getenv("LOOKBACK_HOURS", "24"))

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

# --- Voice-over (edge-tts, free, Hebrew neural voices) -----------------------
TTS_VOICE = os.getenv("TTS_VOICE", "he-IL-AvriNeural")  # or he-IL-HilaNeural
TTS_RATE = os.getenv("TTS_RATE", "+15%")

# --- Video ------------------------------------------------------------------
WIDTH, HEIGHT, FPS = 1080, 1920, 30
FONT_PATH = Path(os.getenv("FONT_PATH", str(ROOT / "assets" / "fonts" / "Heebo.ttf")))
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/heebo/Heebo%5Bwght%5D.ttf"
MUSIC_DIR = ROOT / "assets" / "music"  # drop royalty-free .mp3 files here (optional)
MUSIC_VOLUME_DB = float(os.getenv("MUSIC_VOLUME_DB", "-24"))

# --- YouTube ----------------------------------------------------------------
CLIENT_SECRETS_FILE = Path(os.getenv("YOUTUBE_CLIENT_SECRETS", str(ROOT / "client_secrets.json")))
TOKEN_FILE = Path(os.getenv("YOUTUBE_TOKEN_FILE", str(ROOT / "token.json")))
YOUTUBE_PRIVACY = os.getenv("YOUTUBE_PRIVACY", "private")  # private | unlisted | public
YOUTUBE_CATEGORY_ID = os.getenv("YOUTUBE_CATEGORY_ID", "17")  # 17 = Sports

# --- Paths ------------------------------------------------------------------
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", str(ROOT / "output")))
STATE_FILE = ROOT / "state" / "processed_games.json"
