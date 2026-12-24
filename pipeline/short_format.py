"""Load / normalise a Short JSON (ours or produced elsewhere) and export it as Markdown."""
from __future__ import annotations

import json
import re
from pathlib import Path

import config

ALIASES = {
    "voiceover": ("voiceover", "vo_slice", "narration", "vo", "voice_over", "text", "script", "line"),
    "on_screen_text": ("on_screen_text", "text_on_screen", "overlay", "overlay_text", "caption", "screen_text"),
    "visual_type": ("visual_type", "type", "kind"),
    "visual": ("visual", "visual_description", "image", "shot"),
    "image_path": ("image_path", "image_file", "background"),
}
DEFAULTS = {"on_screen_text": "", "visual_type": "moment", "visual": "", "big_number": "",
            "camera": "push_in", "face": "deadpan", "image_prompt": "", "sfx": "", "beat": ""}


def _pick(d: dict, key: str):
    for k in ALIASES.get(key, (key,)):
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    return [p for p in parts if p.strip()]


BEAT_TO_VISUAL = {"hook": "hook", "context": "scoreboard", "mockery": "quote", "plant": "stat", "rival": "stat",
                  "turn": "moment", "crisis": "moment", "reveal": "comparison", "payoff": "moment", "cta": "cta"}


def _infer_visual(sc: dict, i: int, n: int, beats: dict) -> str:
    beat = str(sc.get("beat") or beats.get(sc.get("segment"), "")).lower()
    for key, vt in BEAT_TO_VISUAL.items():
        if key in beat:
            return vt
    if i == 0:
        return "hook"
    if i == n - 1:
        return "cta"
    return ("moment", "stat", "moment", "quote", "comparison")[i % 5]


def normalize(short: dict, base_dir: Path | None = None) -> dict:
    s = dict(short)
    yt = s.get("youtube") or {}
    for k in ("title", "title_options", "description", "tags", "hashtags"):
        if not s.get(k) and yt.get(k):
            s[k] = yt[k]
    if not s.get("script") and (s.get("tts") or {}).get("full_text"):
        s["script"] = {"full_text": s["tts"]["full_text"]}
    beats = {seg.get("id"): seg.get("beat", "") for seg in s.get("segments") or [] if isinstance(seg, dict)}
    script = s.get("script")
    if isinstance(script, str):
        script = {"full_text": script}
    script = script or {}
    raw_scenes = s.get("scenes") or s.get("shots") or s.get("storyboard") or []
    scenes = []
    for i, sc in enumerate(raw_scenes, 1):
        if isinstance(sc, str):
            sc = {"voiceover": sc}
        vo = _pick(sc, "voiceover")
        if not vo:
            continue
        n = {**DEFAULTS, **{k: v for k, v in sc.items() if v not in (None,)}}
        n["id"] = sc.get("id", i)
        if not _pick(sc, "visual_type"):
            n["visual_type"] = _infer_visual(sc, i - 1, len(raw_scenes), beats)
        if not n.get("big_number"):
            m = re.search(r"\d+(?:[/.-]\d+)?", str(_pick(sc, "on_screen_text") or ""))
            n["big_number"] = m.group(0) if m and n["visual_type"] in ("hook", "stat") else ""
        n["voiceover"] = str(vo).strip()
        for key in ("on_screen_text", "visual"):
            n[key] = _pick(sc, key) or DEFAULTS.get(key, "")
        n["on_screen_text"] = re.sub(r"\s+/\s+", " ", str(n["on_screen_text"])).strip()
        n["visual_type"] = _pick(sc, "visual_type") or n["visual_type"]
        if n["visual_type"] not in BEAT_TO_VISUAL.values():
            n["visual_type"] = "moment"
        if n.get("camera") not in ("push_in", "pull_out", "pan_left", "pan_right", "static"):
            cam = str(n.get("camera", "")).lower()
            n["camera"] = "pull_out" if "out" in cam else "pan_right" if "pan" in cam or "track" in cam else "push_in"
        img = _pick(sc, "image_path")
        if img and base_dir and (base_dir / img).exists():
            n["image_path"] = str((base_dir / img).resolve())
        elif img and Path(str(img)).exists():
            n["image_path"] = str(Path(img).resolve())
        else:
            n.pop("image_path", None)
        scenes.append(n)
    if not scenes and script.get("full_text"):
        kinds = ["hook"] + ["moment", "stat", "quote", "comparison"] * 10
        scenes = [{**DEFAULTS, "id": i + 1, "voiceover": t, "visual_type": kinds[i]}
                  for i, t in enumerate(_split_sentences(script["full_text"]))]
        if scenes:
            scenes[-1]["visual_type"] = "cta"
    if not scenes:
        raise ValueError("Short JSON has no scenes and no script text")
    full = " ".join(sc["voiceover"] for sc in scenes)
    s["script"] = {**script, "full_text": script.get("full_text") or full,
                   "word_count": len(full.split())}
    s["scenes"] = scenes
    tags = s.get("tags") or []
    s["tags"] = [t.strip() for t in (tags.split(",") if isinstance(tags, str) else tags) if t.strip()]
    hashtags = s.get("hashtags") or []
    s["hashtags"] = [h if h.startswith("#") else f"#{h}"
                     for h in (hashtags.split() if isinstance(hashtags, str) else hashtags)]
    s["title"] = (s.get("title") or s.get("youtube_title") or f"{config.PLAYER_NAME_HE} אמש #Shorts").strip()
    if "#shorts" not in s["title"].lower() and len(s["title"]) < 92:
        s["title"] += " #Shorts"
    s["title"] = s["title"][:100]
    s["description"] = s.get("description") or s.get("youtube_description") or ""
    s.setdefault("thumbnail_text", s["scenes"][0].get("on_screen_text", ""))
    s.setdefault("schema_version", "1.0")
    return s


def load(path: Path) -> dict:
    return normalize(json.loads(Path(path).read_text(encoding="utf-8")), Path(path).parent)


def to_markdown(s: dict) -> str:
    g = s.get("game") or {}
    st = g.get("stats") or {}
    out = [f"# {s['title']}", ""]
    if g:
        out += [f"**משחק:** {g.get('final_score')} ({g.get('result')}) · {g.get('date_utc')}",
                f"**סטטיסטיקה:** {st.get('points')} נק' · {st.get('rebounds')} ריב' · {st.get('assists')} אס' · "
                f"{st.get('steals')} חט' · {st.get('blocks')} חס' · {st.get('turnovers')} איב' · "
                f"שדה {st.get('fg')} · שלוש {st.get('three')} · עונשין {st.get('ft')} · +/- {st.get('plus_minus')} · "
                f"{st.get('minutes')} דק'", ""]
    if s.get("title_options"):
        out += ["## כותרות חלופיות", *[f"- {t}" for t in s["title_options"]], ""]
    if s.get("reversal"):
        out += [f"**ההיפוך:** {s['reversal']}", ""]
    out += ["## תסריט", "", s["script"]["full_text"], "", f"_{s['script']['word_count']} מילים_", "",
            "## סצנות", "", "| # | זמן | קריינות | טקסט על המסך | ויזואל | מצלמה |", "|---|---|---|---|---|---|"]
    for sc in s["scenes"]:
        t = f"{sc.get('start', '')}-{sc.get('end', '')}"
        out.append(f"| {sc['id']} | {t} | {sc['voiceover']} | {sc['on_screen_text']} | "
                   f"{sc['visual_type']}: {sc['visual']} | {sc.get('camera', '')} |")
    out += ["", "## תיאור ליוטיוב", "", s["description"], "", "## האשטאגים", " ".join(s["hashtags"]),
            "", "## Tags", ", ".join(s["tags"]), ""]
    return "\n".join(out)
