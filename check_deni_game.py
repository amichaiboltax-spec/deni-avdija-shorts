#!/usr/bin/env python3
"""Daily entry point: did Deni Avdija play in the last 24 hours? If yes, make and upload a Short.

    python check_deni_game.py                 # normal daily run
    python check_deni_game.py --check-only    # just report whether he played
    python check_deni_game.py --no-upload     # build everything, skip YouTube
    python check_deni_game.py --force         # re-run even if this game was already processed
    python check_deni_game.py --game-id 401810xxx
    python check_deni_game.py --from-json path/to/short.json   # render+upload an existing script

Exit code 0 = done or no game, 1 = error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import traceback
from pathlib import Path

import config
from pipeline import espn


def load_state() -> dict:
    if config.STATE_FILE.exists():
        return json.loads(config.STATE_FILE.read_text())
    return {"processed": {}}


def save_state(state: dict) -> None:
    config.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--game-id")
    ap.add_argument("--lookback", type=int, default=config.LOOKBACK_HOURS)
    ap.add_argument("--from-json", type=Path)
    a = ap.parse_args()
    upload = not a.no_upload

    from pipeline import run  # heavy imports only when needed
    if a.from_json:
        print(json.dumps(run.run_from_json(a.from_json, upload), ensure_ascii=False, indent=2))
        return 0

    game = (espn.get_game(a.game_id, config.PLAYER_NAME) if a.game_id
            else espn.find_recent_game(config.PLAYER_NAME, a.lookback))
    if not game:
        print(f"{config.PLAYER_NAME} did not play in the last {a.lookback} hours. Nothing to do.")
        return 0
    s = game["stats"]
    print(f"Found: {game['name']} | {game['final_score']} ({game['result']}) | "
          f"{s['points']} pts, {s['rebounds']} reb, {s['assists']} ast in {s['minutes']} min")
    if a.check_only:
        return 0

    state = load_state()
    if game["event_id"] in state["processed"] and not a.force:
        print("Already processed this game. Use --force to redo.")
        return 0
    try:
        result = run.run_for_game(game, upload=upload)
    except Exception:
        traceback.print_exc()
        return 1
    if upload:
        state["processed"][game["event_id"]] = {
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "youtube_id": result.get("youtube_id"), "score": game["final_score"]}
        save_state(state)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
