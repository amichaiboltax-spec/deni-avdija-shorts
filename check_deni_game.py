#!/usr/bin/env python3
"""Daily entry point: did the player play since yesterday? If yes, make and upload a Short.

    python check_deni_game.py                 # normal daily run, Deni Avdija
    python check_deni_game.py --player wolf   # the same for Danny Wolf (profiles: pipeline/players.py)
    python check_deni_game.py --check-only    # just report whether there is a game that still needs a video
    python check_deni_game.py --no-upload     # build everything, skip YouTube
    python check_deni_game.py --force         # re-run even if this game was already processed
    python check_deni_game.py --game-id 401810xxx
    python check_deni_game.py --upload-built output/<dir>      # upload a video that --no-upload built, exactly as it is
    python check_deni_game.py --from-json path/to/short.json   # render+upload an existing script

Exit code 0 = done or no game, 1 = error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import traceback
from pathlib import Path

_pre = argparse.ArgumentParser(add_help=False)
_pre.add_argument("--player", default=os.getenv("PLAYER") or "avdija")
os.environ["PLAYER"] = _pre.parse_known_args()[0].player   # config reads the profile when it is imported

import config
from pipeline import espn

sys.stdout.reconfigure(line_buffering=True)   # the log shows at once how far a build got


def load_state() -> dict:
    if config.STATE_FILE.exists():
        return json.loads(config.STATE_FILE.read_text())
    return {"processed": {}}


def save_state(state: dict) -> None:
    config.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2))


def upload_built(out: Path, force: bool) -> int:
    """Upload the finished video in an output folder, after it was reviewed, and mark its game as done."""
    import upload_youtube
    from pipeline.template_writer import hashtags_for
    game = json.loads((out / "research.json").read_text(encoding="utf-8"))["game"]
    if str(game["player_id"]) != config.PLAYER.espn_id:
        sys.exit(f"{out} is not a video of {config.PLAYER_NAME}")
    state = load_state()
    if (state["processed"].get(game["event_id"]) or {}).get("youtube_id") and not force:
        sys.exit(f"Game {game['event_id']} is already on YouTube, use --force to upload again")
    short = json.loads((out / "short.json").read_text(encoding="utf-8"))
    short["hashtags"] = hashtags_for(game["team"]["name"])   # the current list, also for a video built before it changed
    video, thumb = (out / Path(short["render"][k]).name for k in ("video", "thumbnail"))
    mark_done(state, game, upload_youtube.upload(video, short, thumbnail=thumb))
    return 0


def mark_done(state: dict, game: dict, youtube_id: str | None) -> None:
    state["processed"][game["event_id"]] = {
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "youtube_id": youtube_id, "score": game["final_score"]}
    save_state(state)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--player", help="profile key from pipeline/players.py")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--game-id")
    ap.add_argument("--lookback", type=int, default=config.LOOKBACK_HOURS)
    ap.add_argument("--from-json", type=Path)
    ap.add_argument("--upload-built", type=Path)
    a = ap.parse_args()
    upload = not a.no_upload

    if a.upload_built:
        return upload_built(a.upload_built, a.force)
    if not a.check_only:
        from pipeline import run  # heavy imports only when needed
    if a.from_json:
        print(json.dumps(run.run_from_json(a.from_json, upload), ensure_ascii=False, indent=2))
        return 0

    games = [espn.get_game(a.game_id, config.PLAYER)] if a.game_id else espn.find_recent_games(config.PLAYER, a.lookback)
    state = load_state()
    pending = []
    for game in games:
        s = game["stats"]
        waiting = game["event_id"] in os.getenv("WAITING_GAMES", "").split(",") and not a.force
        done = game["event_id"] in state["processed"] and not a.force
        print(f"{config.PLAYER_NAME}: {game['name']} | {game['final_score']} ({game['result']}) | {s['points']} pts, {s['rebounds']} reb, "
              f"{s['assists']} ast in {s['minutes']} min" + (" | already handled, use --force to redo" if done else " | built, waiting for its review" if waiting else ""))
        if not done and not waiting:
            pending.append(game)
    if a.force:
        pending = pending[-1:]   # only the newest one, not everything of the last days
    if not games:
        print(f"{config.PLAYER_NAME} did not play in the last {a.lookback} hours. Nothing to do.")
    if a.check_only:
        if os.getenv("GITHUB_OUTPUT"):   # lets the workflow skip the heavy installs on a day without a game
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"pending={'true' if pending else 'false'}\n")
        return 0

    failed = False
    for game in pending:
        try:
            result = run.run_for_game(game, upload=upload)
        except (Exception, SystemExit):   # one bad game must not stop the next one
            traceback.print_exc()
            failed = True
            continue
        if upload:   # saved after every game, so a later failure never uploads this one twice
            mark_done(state, game, result.get("youtube_id"))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
