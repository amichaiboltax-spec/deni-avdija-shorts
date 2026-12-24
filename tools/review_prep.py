"""Prepare a built Short for the blind review: frames, contact sheets and a facts card.

    python tools/review_prep.py <dir with short.mp4, short.json, research.json> [out_dir]

Writes into out_dir (default <dir>/review):
  sheet_NN.jpg   contact sheets, 4 frames per second, 12 per sheet, time stamped
  moment_*.jpg   8 frames per second around each scene start, for motion and hands at release
  facts.md       the real box score and plays of the game (what the video must match)
  script.md      what the voice says and what the screen shows, per scene
Nothing here says how the video was made or what earlier reviews found: the critic judges only what it sees.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def main() -> int:
    src = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else src / "review"
    out.mkdir(parents=True, exist_ok=True)
    video = src / "short.mp4"
    short = json.loads((src / "short.json").read_text(encoding="utf-8"))
    research = json.loads((src / "research.json").read_text(encoding="utf-8"))
    game = research.get("game", {})
    total = duration(video)

    # contact sheets: 4 fps, 4x3 tiles, each tile stamped with its time
    stamp = "drawtext=text='%{pts\\:hms}':x=w-tw-10:y=h-th-10:fontsize=28:fontcolor=yellow:box=1:boxcolor=black@0.6"
    ff("-i", str(video), "-vf", f"fps=4,scale=360:-1,{stamp},tile=4x3", str(out / "sheet_%02d.jpg"))

    # dense frames around every scene start (the moves and the releases live there)
    for sc in short.get("scenes", []):
        t0 = max(0.0, float(sc.get("start", 0)))
        t1 = min(total, float(sc.get("end", t0 + 3)))
        if t1 <= t0:
            continue
        ff("-ss", f"{t0:.2f}", "-t", f"{min(t1 - t0, 4.0):.2f}", "-i", str(video),
           "-vf", f"fps=8,scale=270:-1,{stamp},tile=8x4", "-frames:v", "1", str(out / f"moment_{sc.get('id', t0)}.jpg"))

    keys = ["name", "final_score", "result", "overtime", "date_utc"]
    lines = ["# What really happened in the game", ""]
    lines += [f"- {k}: {game.get(k)}" for k in keys if game.get(k) is not None]
    for t in (game.get("team"), game.get("opponent")):
        if t:
            lines.append(f"- {t.get('name')}: {t.get('score')} points, by quarter {t.get('quarters')}, record {t.get('record')}")
    stats = {k: v for k, v in (game.get("stats") or {}).items() if k != "raw"}
    if stats:
        lines += ["", f"## {game.get('player', 'Player')}'s stat line", "```", json.dumps(stats, ensure_ascii=False, indent=1), "```"]
    plays = research.get("plays") or game.get("highlight_plays") or []
    if plays:
        lines += ["", "## The player's plays (ESPN play-by-play)"]
        for p in plays[:80]:
            if isinstance(p, dict):
                lines.append(f"- Q{p.get('period')} {p.get('clock')} | {p.get('type')} | {p.get('text')} | court x={p.get('x')} y={p.get('y')}")
            else:
                lines.append(f"- {p}")
    (out / "facts.md").write_text("\n".join(lines), encoding="utf-8")

    s = [f"# Script ({total:.1f} s)", "", f"Title: {short.get('title')}", ""]
    for sc in short.get("scenes", []):
        s.append(f"- {sc.get('start')}-{sc.get('end')} s | voice: {sc.get('voiceover')} | screen: {sc.get('on_screen_text')}")
    (out / "script.md").write_text("\n".join(s), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
