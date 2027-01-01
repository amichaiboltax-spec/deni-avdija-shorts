"""Short JSON -> vertical video (1080x1920) + thumbnail.

1. tts.py speaks the script like a play-by-play announcer and returns the time of every word.
2. engine/ (three.js, runs in headless Chromium) plays a 3D basketball action for every scene. The finish lands on the word that
   calls it ("slams it!"), and the time that is left becomes a slow-motion replay from another angle.
3. sound.py puts crowd, ball, rim and beat under it, using the exact times of the bounces and finishes in the picture.
"""
from __future__ import annotations

import base64
import functools
import http.server
import json
import multiprocessing
import os
import re
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import config
from pipeline import length, sound, tts

W, H, FPS = config.WIDTH, config.HEIGHT, config.FPS
ENGINE = config.ROOT / "engine"
GAP, OUTRO = 0.0, length.OUTRO   # seconds of air between lines, and after the last one (length.fit gives its own)

EN = getattr(config, "LANGUAGE", "en") == "en"
# the word on which the finish has to land, per play
CUES_HE = {
    "dunk": r"טביע|דאנק|הטב", "layup": r"בפנים|פנימה|סל|ליי", "three": r"שלשה|שלוש|בפנים", "assist3": r"שלשה|בפנים", "assist": r"אסיסט",
    "putback": r"פנימה|בפנים", "rebound": r"שלו|ריבאונד", "block": r"^לא$|^לא היום|עצר", "steal": r"חטיפ|חוטף|גונב", "ft": r"מושלם|בפנים",
}
INFER_HE = [("assist3", r"מוסר.*(שלש|שלוש)"), ("block", r"חסימ|חוסם"), ("steal", r"חטיפ|חוטף"), ("dunk", r"הטבע|טביע|דאנק"), ("putback", r"ריבאונד בהתקפה"),
         ("rebound", r"ריבאונד"), ("assist", r"אסיסט|מוסר|מסיר"), ("ft", r"עונשין|מהקו"), ("three", r"שלשה|שלשות|מהשלוש"),
         ("cross", r"איבוד|דריבל|כדרור"), ("layup", r"נקודות|קולע|סל|חודר")]
CUES_EN = {
    "dunk": r"slam|dunk|jam|throws? it down|flush|hammer", "layup": r"^(in|good)[!.]|bucket|scores?\b|finish|drops?\b", "three": r"^threes?\b|downtown|bang|splash|^(in|good)[!.]",
    "assist3": r"^threes?\b|downtown|bang|splash|^good[!.]", "assist": r"assist|dimes?\b|slam|dunk|jam|finish", "putback": r"put-?back|^in[!.]|slam|dunk", "rebound": r"rebound|boards?\b|glass",
    "block": r"block|reject|denied|swat|^no[!,.]", "steal": r"steal|picks?\b|strip|swipe", "ft": r"perfect|^(good|in)[!.]|line",
}
INFER_EN = [("assist3", r"(finds?|dish|kick|feed|pass|assist).*\bthrees?\b"), ("block", r"\bblock|reject|swat"), ("steal", r"\bsteal|swipe"), ("dunk", r"\bslam|\bdunk|\bjams?\b"), ("putback", r"put-?back|offensive rebound"),
            ("rebound", r"\brebound|\bboards?\b"), ("assist", r"\bassist|\bdimes?\b|\bdish|\bfinds\b"), ("ft", r"free throw|at the line"), ("three", r"\bthrees?\b|three-point|downtown"),
            ("cross", r"turnover|dribbl|crossover"), ("layup", r"\bpoints?\b|\bscores?\b|bucket|lay|\bdrives?\b")]
CUES, INFER = (CUES_EN, INFER_EN) if EN else (CUES_HE, INFER_HE)
PASSES = r"(?i)^(finds?|dish|kick|feeds?|pass|dimes?\b|drops? it)" if EN else r"מוסר|מסיר"
LINE = 17 if EN else 15   # letters in one caption: "Deni fucking Avdija" stays together
# the same play never looks the same twice: other hand, other side of the rim
VARIANTS = {"dunk": [{}, {"two": True, "rot": 0.85}, {"rot": -0.8}], "layup": [{}, {"rot": -0.7}, {"rot": 0.6}], "assist": [{"rot": 0.6}, {"rot": -0.5}], "putback": [{}, {"rot": 0.6}]}
KIND_PLAY = {"scoreboard": "arena", "cta": "celebrate", "comparison": "hero", "hook": "dunk"}


def ensure_font() -> Path:
    if not config.FONT_PATH.exists():
        config.FONT_PATH.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(config.FONT_URL, config.FONT_PATH)
    return config.FONT_PATH


# ------------------------------------------------------------------ colours
def _rgb(h: str) -> np.ndarray:
    h = h.strip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255


def _hex(c) -> str:
    return "#" + "".join(f"{int(round(float(np.clip(x, 0, 1)) * 255)):02x}" for x in c)


def _lum(c) -> float:
    return float(np.dot(np.where(c > .04, ((c + .055) / 1.055) ** 2.4, c / 12.92), [.2126, .7152, .0722]))


def theme(game: dict | None) -> dict:
    """Two kits in the teams' colours (no logos). Falls back to red against navy."""
    g = game or {}
    pick = lambda t, k, d: _rgb(v) if re.fullmatch(r"#?[0-9a-fA-F]{6}", v := str((g.get(t) or {}).get(k) or "")) else _rgb(d)
    a, a2 = pick("team", "color", "c8102e"), pick("team", "alternate_color", "101014")
    b, b2 = pick("opponent", "color", "1d3f8f"), pick("opponent", "alternate_color", "ffffff")
    far = lambda x, y: float(np.abs(x - y).sum())
    if _lum(a) < .02 and _lum(a2) > .05:
        a = _rgb("2a2d35")       # a near-black kit would disappear in the dark arena: charcoal
    if _lum(b) < .012 and far(b2, a) > .7:
        b, b2 = b2, b
    if far(a, b) < .7:
        b, b2 = (b2, b) if far(a, b2) >= .7 else (_rgb("f2f2f2"), b)
    ink = lambda c: "#101014" if _lum(c) > .42 else "#ffffff"
    trim = lambda c, t: t if far(c, t) > .6 else (_rgb("101014") if _lum(c) > .1 else _rgb("ffffff"))
    away = (g.get("team") or {}).get("home_away") == "away"
    home = b if away and _lum(b) > .03 and _lum(b) < .5 else a   # an away game is played in the other team's colours
    crowd = home * .72
    city = lambda t: re.sub(r"\s+\S+$", "", (g.get(t) or {}).get("name") or "").upper()
    who, jersey = config.PLAYER_NAME.upper() if EN else config.PLAYER_NAME_HE, config.PLAYER_JERSEY
    label, model = f"{who} #{jersey}" if EN else f"{who}, מספר {jersey}", (getattr(getattr(config, "PLAYER", None), "look", None) or {}).get("model", "hero")
    host, words = city("opponent" if away else "team").replace(" TRAIL", ""), {}
    if home is b and host:
        words = dict(ribbon=[host, label, host, "LIVE"], floorText=host, centre=host[:1])
    return dict(jersey=_hex(a), trim=_hex(trim(a, a2)), ink=ink(a), who=who, label=label, model=model, number=jersey, name=config.PLAYER_NAME.split()[-1].upper(), word="",
                rival=_hex(b), rivalTrim=_hex(trim(b, b2)), rivalInk=ink(b), paint=_hex(home * .85), home=_hex(home), **words,
                crowd1=",".join(f"{x:.3f}" for x in crowd ** 2.0), rimA="#ffb27a")


# ------------------------------------------------------------------ timeline
def infer_play(sc: dict) -> str:
    if sc.get("visual_type") in ("scoreboard", "cta"):
        return KIND_PLAY[sc["visual_type"]]
    text = f'{sc.get("voiceover", "")} {sc.get("on_screen_text", "")}'
    return next((p for p, rx in INFER if re.search(rx, text, re.I)), KIND_PLAY.get(sc.get("visual_type"), "hero"))


def caption_chunks(words: list, dur: float) -> list[dict]:
    """1-3 words at a time, never across a punctuation mark."""
    out, cur = [], []
    for i, (a, b, t) in enumerate(words):
        cur.append({"t": t.strip(".,;:\"") or t, "a": round(a, 3), "b": round(b, 3)})
        size = sum(len(w["t"]) for w in cur)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if nxt is None or t[-1:] in ".,!?…:;" or len(cur) == 3 or size + len(nxt[2].strip(".,;:!?")) > LINE:
            end = min(nxt[0], b + .5) if nxt else min(dur, b + .5)
            out.append({"a": cur[0]["a"], "b": round(max(end, b), 3), "words": cur})
            cur = []
    return out


def cue_time(play: str, words: list, hook: bool = False) -> float | None:
    if hook:  # the video opens on a finish, not on a run-up
        return next((a for a, _, t in words if t.endswith("!")), None)
    rx = CUES.get(play)
    hits = [a for a, _, t in words if rx and re.search(rx, t, re.I)]
    if EN and play in ("three", "assist3"):   # "from downtown, bang, three!" goes in on the bang, "from three? Three of four!" on the last word
        called = [a for a, _, t in words if re.search(r"bang|splash", t, re.I)] or [a for a, _, t in words if t.endswith("!") and re.search(rx, t, re.I)]
        hits = called or ([] if any(t.endswith("!") for _, _, t in words) else hits)
    if EN and play == "assist":   # "Wolf with the assist, and it's good!": the basket is the last word, so there is time to see the pass
        hits = [a for a, _, t in words if re.search(r"^(in|good|bucket|slam|dunk|jam)[!.]", t, re.I)] or hits
    if hits:
        return hits[0]
    shouted = [a for a, _, t in words if t.endswith("!")]
    return shouted[-1] if shouted else None


def cut_scene(base: dict, cuts: list[dict], words: list, used: dict) -> list[dict]:
    """One line of narration over several plays, each on the words that belong to it (`word` = index of its first word)."""
    starts = [0] + [i for i in range(1, len(words)) if words[i - 1][2][-1:] in "!?."]
    for c in cuts:
        if "word" not in c:   # counted in sentences from the end; `join`: a short question goes with its answer
            k = max(len(starts) + c["sent"], 0)
            if c.get("join") and k > 1 and words[starts[k] - 1][2][-1:] == "?":
                k -= 1
            c["word"] = starts[k]
    at, keep = [0], [cuts[0]]
    for c in cuts[1:]:
        f = int(round((words[c["word"]][0] - .06) * FPS)) if c["word"] < len(words) else base["frames"]
        least = (.72 if "sent" in c and c["play"] != "three" else .85) * FPS   # shorter than that is a flash, not a shot; a finish at the rim needs the least
        if f - at[-1] >= least and base["frames"] - f >= least:
            at.append(f)
            keep.append(c)
    out = []
    for k, (c, f) in enumerate(zip(keep, at)):
        end = at[k + 1] if k + 1 < len(at) else base["frames"]
        opt = {q: v for q, v in c["play_opt"].items() if q != "real"}
        own = [(a - f / FPS, b - f / FPS, t) for a, b, t in words if f / FPS - .07 <= a < end / FPS - .07]
        n = used[c["play"]] = used.get(c["play"], -1) + 1
        if c["play"] == "arena":
            opt["len"] = round((end - f) / FPS, 2)
        out.append({**base, "i": base["i"] + k, "bugIn": base["bugIn"] and k == 0, "frames": end - f, "play": c["play"], "opt": opt, "camera": n,
                    "cut": True, "text": c.get("text", ""), "big": str(c.get("big") or ""), "cue": cue_time(c["play"], own, True), "cuePass": None,
                    "caps": caption_chunks(own, (end - f) / FPS)})
    return out


def build_timeline(short: dict, takes: list[dict], gaps: list[float] | None = None) -> tuple[dict, np.ndarray]:
    """Engine config + the narration on the frame grid."""
    scenes, used, voice, f0, end = [], {}, [], 0, 0.0
    gaps = gaps or [GAP] * (len(takes) - 1) + [OUTRO]
    for i, (sc, take) in enumerate(zip(short["scenes"], takes)):
        end += len(take["y"]) / tts.SR + gaps[i]
        frames = max(int(round(end * FPS)) - f0, 6)   # on the running total, so the rounding does not add up
        play = sc.get("play") or infer_play(sc)
        n = used[play] = used.get(play, -1) + 1
        opt = dict(sc.get("play_opt") or {})
        if not opt.pop("real", False):   # a move taken from the game keeps its own shape
            opt = {**(v[n % len(v)] if (v := VARIANTS.get(play)) else {}), **opt}
        first = len(scenes)
        scenes.append(dict(i=first, bugIn=i == 1, frames=frames, play=play, opt=opt,
                           camera=n, bug=sc.get("bug"), kind=sc.get("visual_type", "moment"), energy=int(sc.get("energy") or 2),
                           text=sc.get("on_screen_text", ""), big=str(sc.get("big_number") or ""), cue=cue_time(play, take["words"], i == 0),
                           cuePass=next((a for a, _, t in take["words"] if re.search(PASSES, t)), None) if play == "assist3" else None,
                           caps=caption_chunks(take["words"], frames / FPS)))
        if sc.get("cuts"):
            scenes[first:] = cut_scene(scenes[first], sc["cuts"], take["words"], used)
        need = int(round((f0 + frames) / FPS * tts.SR)) - int(round(f0 / FPS * tts.SR))
        voice.append(np.pad(take["y"], (0, max(0, need - len(take["y"]))))[:need])
        sc["start"], sc["end"] = round(f0 / FPS, 2), round((f0 + frames) / FPS, 2)
        f0 += frames
    g = short.get("game") or {}
    th = theme(g)
    side = lambda t, col: dict(abbr=t.get("abbr") or "", score=str(t.get("score", "")), color=col)
    game = dict(a=side(g["team"], th["jersey"]), b=side(g["opponent"], th["rival"])) if g.get("team") and g.get("opponent") else {}
    return dict(lang="en" if EN else "he", fps=FPS, scale=float(os.getenv("RENDER_SCALE", "0.8")), theme=th, game=game, scenes=scenes), np.concatenate(voice)


# ------------------------------------------------------------------ the 3D engine
class _Files(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        return str(config.FONT_PATH) if path.startswith("/font.ttf") else super().translate_path(path)

    def log_message(self, *a):
        pass


def _serve() -> int:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Files, directory=str(ENGINE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_port


class Stage:
    """One browser page with the engine loaded."""

    def __init__(self, cfg: dict):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        local = os.getenv("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None)
        self.browser = self._pw.chromium.launch(executable_path=local, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        self.page = self.browser.new_page()
        self.page.set_default_timeout(180_000)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:500]))
        self.page.goto(f"http://127.0.0.1:{_serve()}/index.html")
        self.page.wait_for_function("window.ready")
        self.info = self.page.evaluate("c => init(c)", cfg)

    def jpeg(self, call: str, *args) -> bytes:
        return base64.b64decode(self.page.evaluate(f"a => {call}(...a)", list(args)).split(",", 1)[1])

    def close(self):
        self.browser.close()
        self._pw.stop()


def _encode(cfg: dict, a: int, b: int, path: str, counter=None) -> str:
    st = Stage(cfg)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "mjpeg", "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv",
                            "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-threads", "2",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", path], stdin=subprocess.PIPE)
    for i in range(a, b):
        enc.stdin.write(st.jpeg("frame", i))
    enc.stdin.close()
    st.close()
    if enc.wait():
        raise RuntimeError("ffmpeg could not encode the frames")
    return path


def draw_video(cfg: dict, out: Path) -> Path:
    """All frames, split between a few browsers."""
    total = sum(s["frames"] for s in cfg["scenes"])
    n = int(os.getenv("RENDER_WORKERS", "0")) or max(1, min(4, (os.cpu_count() or 2)))
    size = -(-total // (n * 3))
    jobs = [(a, min(a + size, total)) for a in range(0, total, size)]
    parts = [str(out / f"part_{k:02d}.mp4") for k in range(len(jobs))]
    t = time.time()
    with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn")) as pool:
        for k, f in enumerate([pool.submit(_encode, cfg, a, b, p) for (a, b), p in zip(jobs, parts)]):
            f.result()
            print(f"  frames {jobs[k][1]}/{total}  {time.time() - t:.0f}s", flush=True)
    lst = out / "parts.txt"
    lst.write_text("".join(f"file '{Path(p).name}'\n" for p in parts))
    silent = out / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent)], check=True)
    for p in [*map(Path, parts), lst]:
        p.unlink()
    return silent


# ------------------------------------------------------------------ main entry
def render(short: dict, out_dir: Path, music: Path | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_font()
    takes, voice_name = tts.narrate(short["scenes"])
    print(f"  voice: {voice_name}")
    gaps = None
    if short.get("game"):
        short["scenes"], takes, gaps = length.fit(short["scenes"], takes, tts.SR, tts._tempo)
    cfg, voice = build_timeline(short, takes, gaps)
    (out_dir / "timeline.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")

    st = Stage(cfg)
    events, total = st.info["events"], st.info["total"] / FPS
    thumb = out_dir / "thumbnail.jpg"
    thumb.write_bytes(st.jpeg("thumb", short.get("thumbnail_text") or short["scenes"][0].get("on_screen_text", "")))
    if st.errors:
        raise RuntimeError(f"engine: {st.errors[0]}")
    st.close()

    marks, t = [], 0
    for c in cfg["scenes"]:
        marks.append(dict(start=t / FPS, end=(t + c["frames"]) / FPS, energy=c["energy"], kind=c["kind"]))
        t += c["frames"]
    music = music or next(iter(sorted(config.MUSIC_DIR.glob("*.mp3"))), None)
    wav = sound.mix(voice, tts.SR, events, marks, total, out_dir / "audio.wav", track=music)
    silent = draw_video(cfg, out_dir)
    video = out_dir / "short.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    silent.unlink()
    wav.unlink()
    return {"video": str(video), "thumbnail": str(thumb), "duration": round(total, 2), "voice": voice_name}
