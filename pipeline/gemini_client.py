"""Free LLM path: Google Gemini API free tier (key from aistudio.google.com, no credit card).

- Research: the ESPN box score + the official ESPN/AP game recap (quotes included) are passed in.
  Optional Google Search grounding (GEMINI_GROUNDING=true) needs a paid tier.
- Script:   newest free Gemini Flash model with a JSON schema, falling back to lighter models.
Note: on the free tier Google may use prompts/outputs to improve its products. Nothing private is sent,
only public game data.
"""
from __future__ import annotations

import json
import os
import time

from google import genai
from google.genai import types

# Tried in order; the free tier is often busy (503) on the newest model, so we fall back.
SCRIPT_MODELS = os.getenv("GEMINI_MODELS", "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-3.5-flash-lite").split(",")
# Google Search grounding is NOT included in the free tier for new keys (Dec 2026), so it is off by default.
GROUNDING = os.getenv("GEMINI_GROUNDING", "false").lower() == "true"

_client = None


def available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def client() -> genai.Client:
    global _client
    if _client is None:
        # without a limit a lost connection holds the whole build for hours
        _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"),
                               http_options=types.HttpOptions(timeout=180_000))
    return _client


def _call(model: str, contents: str, config: types.GenerateContentConfig, tries: int = 2) -> str:
    last = None
    for i in range(tries):
        try:
            resp = client().models.generate_content(model=model, contents=contents, config=config)
            if resp.text:
                return resp.text
            last = RuntimeError(f"empty response ({resp.candidates[0].finish_reason if resp.candidates else 'no candidates'})")
        except Exception as e:  # 429 / 503 on the free tier: back off and retry
            last = e
        if "404" in str(last) or "RESOURCE_EXHAUSTED" in str(last):
            break
        time.sleep(15 * (i + 1))
    raise RuntimeError(f"Gemini {model} failed: {last}")


def _first_working(contents: str, cfg: types.GenerateContentConfig) -> str:
    errors = []
    for m in SCRIPT_MODELS:
        try:
            return _call(m.strip(), contents, cfg)
        except RuntimeError as e:
            errors.append(str(e)[:200])
    raise RuntimeError(" | ".join(errors))


def grounded_research(prompt: str) -> str:
    cfg = types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.2)
    return _first_working(prompt, cfg)


def structured(system: str, prompt: str, schema: dict) -> dict:
    cfg = types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                      response_json_schema=schema, temperature=0.8)
    return json.loads(_first_working(prompt, cfg))
