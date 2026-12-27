"""Full pipeline: research -> script (viral-explainer-shorts) -> video assets -> YouTube upload."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import config
from pipeline import render, research, script_writer, short_format


def _save(out: Path, name: str, data) -> Path:
    p = out / name
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) if not isinstance(data, str) else data,
                 encoding="utf-8")
    return p


def produce(short: dict, out: Path, upload: bool) -> dict:
    short = short_format.normalize(short, out)
    result = render.render(short, out)
    short["render"] = result
    _save(out, "short.json", short)          # timings updated to the real voice-over
    _save(out, "short.md", short_format.to_markdown(short))
    if upload:
        import upload_youtube
        result["youtube_id"] = upload_youtube.upload(Path(result["video"]), short,
                                                     thumbnail=Path(result["thumbnail"]))
        _save(out, "short.json", {**short, "render": result})
    return result


def run_for_game(game: dict, upload: bool = True) -> dict:
    day = (game.get("date_utc") or dt.date.today().isoformat())[:10]
    out = config.OUTPUT_DIR / f"{day}_{config.PLAYER.key}_{game['event_id']}"
    out.mkdir(parents=True, exist_ok=True)
    print(f"[1/4] research -> {out}")
    facts = research.research(game)
    _save(out, "research.json", {**facts, "plays": game.get("all_player_plays", [])})   # all his plays, for the review
    print("[2/4] writing the script")
    # the writer needs every play of the game: the 3D moves are taken from them (research.json keeps the short version)
    short = script_writer.write_short({**facts, "game": {**facts["game"], "all_player_plays": game.get("all_player_plays") or []}})
    short["game"] = facts["game"]
    _save(out, "short.json", short)
    print("[3/4] rendering video assets" + (" + [4/4] uploading" if upload else ""))
    return {"out_dir": str(out), **produce(short, out, upload)}


def run_from_json(path: Path, upload: bool = True) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = config.OUTPUT_DIR / f"manual_{Path(path).stem}_{dt.datetime.now():%Y%m%d_%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    # images referenced relatively stay resolvable
    short = short_format.normalize(data, Path(path).parent)
    return {"out_dir": str(out), **produce(short, out, upload)}
