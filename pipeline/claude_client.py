"""Thin wrapper around the Anthropic SDK (credentials: ANTHROPIC_API_KEY)."""
from __future__ import annotations

import anthropic

import config

_client: anthropic.Anthropic | None = None
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def create(**kwargs):
    """messages.create with refusal fallbacks enabled and pause_turn handled."""
    messages = list(kwargs.pop("messages"))
    for _ in range(6):
        resp = client().beta.messages.create(
            model=config.CLAUDE_MODEL,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            messages=messages,
            **kwargs,
        )
        if resp.stop_reason != "pause_turn":  # long server-tool turn -> send it back to continue
            break
        messages = messages + [{"role": "assistant", "content": resp.content}]
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {resp.stop_details}")
    return resp


def text_of(resp) -> str:
    return "".join(b.text for b in resp.content if b.type == "text").strip()
