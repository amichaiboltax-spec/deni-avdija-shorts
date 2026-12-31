"""What the player really did in this game: ESPN's play-by-play turned into the 3D moves of engine/plays.js.

ESPN names every shot ("Driving Floating Jump Shot", "Turnaround Jump Shot", "Layup Shot Putback") and gives the spot
on the floor in feet (x 0-50 with the rim at 25, y from the rim). `moves()` reads them, `assign()` gives every scene of
the script a move from the game itself, so a night of floaters does not look like a night of dunks.
"""
import math
import re

FT = .3048
MAKES = {"dunk", "layup", "three", "putback"}


def _w(he: str, en: str) -> str:
    """The on-screen word in the language of the video."""
    import config
    return en if getattr(config, "LANGUAGE", "he") == "en" else he


def _secs(clock) -> float:
    try:
        parts = [float(x) for x in str(clock or "0").split(":")]
    except ValueError:
        return 0.0
    return parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0]


def _spot(p: dict) -> tuple[float, float] | None:
    """(distance from the rim in metres, angle around it), or None when ESPN gave no spot."""
    x, y = p.get("x"), p.get("y")
    if x is None or y is None or not (-5 <= x <= 55 and -10 <= y <= 94):
        return None
    dx, dy = (x - 25) * FT, max(y, 0) * FT
    return math.hypot(dx, dy), math.atan2(dx, dy)


def _clip(v: float, a: float, b: float) -> float:
    return round(max(a, min(b, v)), 2)


def _three(p: dict, low: str) -> bool:
    return "three point" in low or p.get("value") == 3   # the text does not always say it


def _shot(p: dict, text: str, kind: str, made: bool, before: list[dict]) -> tuple[str, dict]:
    """(play, options) of a shot the player took himself."""
    low, spot = f"{kind} {text}".lower(), _spot(p)
    feet = re.search(r"(\d+)-foot", low)
    dist = spot[0] if spot else int(feet[1]) * FT if feet else None
    ang = spot[1] if spot else .35
    helped = "assists)" in low
    rot = {"rot": _clip(ang, -.8, .8)} if spot and dist > .9 else {}
    recent = [q for q in before if q["period"] == p.get("period") and 0 <= q["sec"] - _secs(p.get("clock")) <= 8]
    if "putback" in low or "tip" in low or any(q["play"] == "board" for q in recent[-1:] if q["sec"] - _secs(p.get("clock")) <= 3):
        return "putback", {}
    if "dunk" in low:
        return "dunk", {**rot, **({"two": True} if "driving" not in low and "running" not in low else {})}
    if _three(p, low):
        lead = "back" if "step back" in low else "catch" if helped else "dribble"
        return "three", {"lead": lead, "dist": _clip(dist or 7.4, 6.9, 8.6), "ang": _clip(ang, -1.35, 1.35)}
    if "float" in low or "hook" in low:
        return "layup", {"fin": "float", "dist": _clip(int(feet[1]) * FT if feet else dist or 2.6, 1.5, 3.8), **rot}
    if "layup" in low or "finger roll" in low:
        if "cutting" in low or "alley" in low:
            return "layup", {"lead": "cut", "fin": "roll", **rot}
        if "running" in low or any(q["play"] == "steal" for q in recent):
            return "layup", {"lead": "break", "fin": "glass", **rot}
        return "layup", {"fin": "roll" if "finger roll" in low else "euro" if not helped else "glass", **rot}
    lead = "turn" if "turnaround" in low or "fade" in low else "back" if "step back" in low else "catch" if helped and "pullup" not in low else "dribble"
    return "three", {"lead": lead, "dist": _clip(dist or 4.6, 2.2, 6.6), "ang": _clip(ang, -1.35, 1.35)}


def moves(game: dict, name: str) -> list[dict]:
    """Every action of the player in order: {play, opt, made, period, sec, text}."""
    out = []
    for p in game.get("all_player_plays") or []:
        text, kind = " ".join((p.get("text") or "").split()), " ".join((p.get("type") or "").split())
        low, play, opt, made = text.lower(), None, {}, True
        if f"({name} assists)" in text:
            spot = _spot(p)
            if _three(p, low):
                play, opt = "assist3", {"ang": _clip(abs(spot[1]), .45, 1.35)} if spot else {}
            else:
                play, opt = "assist", {**({"soft": True} if "layup" in low else {}), "fin": "lob" if "alley" in kind.lower() or "alley" in low else "dunk" if "dunk" in low else "layup" if "layup" in low else "float"}
        elif f"({name} steals)" in text:
            play, opt = "steal", {"lane": True} if "bad pass" in low else {}
        elif text.startswith(name) and " blocks " in text:
            play = "block"
        elif "free throw" in low:
            play, made = "ft", "makes" in low
        elif text.startswith(name) and "rebound" in low:
            play = "board" if "offensive" in low else "rebound"
        elif "heave" in low:
            continue
        elif text.startswith((f"{name} makes", f"{name} misses")) or f"blocks {name}" in text:
            made = text.startswith(f"{name} makes")
            play, opt = _shot(p, text, kind, made, out)
        if play:
            out.append({"play": play, "opt": opt, "made": made, "period": p.get("period") or 0, "sec": _secs(p.get("clock")), "text": text})
    return out


def _flash(m: dict) -> float:
    """How good the move looks as the opening shot."""
    o = m["opt"]
    return {"dunk": 9, "putback": 5, "layup": 6, "three": 4}.get(m["play"], 0) + {"break": 1.5, "back": 2, "turn": 1.2}.get(o.get("lead"), 0) + {"euro": 1.5, "float": 1, "roll": .5}.get(o.get("fin"), 0)


def assign(scenes: list[dict], game: dict, name: str) -> None:
    """Replace the generic play of every scene with a move from this game; no move is shown twice while others are left."""
    ms, used = moves(game, name), []
    if not ms:
        return
    key = lambda m: (m["period"], m["sec"], m["text"])
    shape = lambda m: (m["play"], m["opt"].get("lead"), m["opt"].get("fin"))

    def take(ok, rank=lambda m: 0):
        pool = [m for m in ms if ok(m)]
        if not pool:
            return None
        # a move not shown yet first, then a kind of move not shown yet
        m = max(pool, key=lambda m: (key(m) not in {key(u) for u in used}, shape(m) not in {shape(u) for u in used}, rank(m)))
        used.append(m)
        return m

    def put(sc, m):
        if m:
            if m["play"] in ("dunk", "layup", "putback", "assist") and "rot" not in m["opt"]:   # under the rim ESPN's spot says nothing about the side
                turn = {"rot": m.setdefault("side", (0, .6, -.6)[len(used) % 3])}   # the same play comes back from the same side
            else:
                turn = {}
            keep = {k: v for k, v in (sc.get("play_opt") or {}).items() if k in ("replay",)}
            sc["play"], sc["play_opt"] = m["play"], {**m["opt"], **turn, **keep, "real": True, **({"miss": True} if m["play"] == "three" and not m["made"] else {})}

    def cuts(sc, stats):
        """A line that names several things shows each of them: points, rebounds, assists, and then one more move."""
        words, starts = sc["voiceover"].split(), [0]
        starts += [i for i in range(1, len(words)) if words[i - 1][-1] in "!?.,"]
        out = []
        for a, b in zip(starts, starts[1:] + [len(words)]):
            part, own = " ".join(words[a:b]), {"voiceover": "", "play_opt": {}}
            if re.search(r"ריבאונד|rebound|board", part, re.I):
                own.update(play="rebound", big=stats.get("rebounds"), text=_w("ריבאונדים", "rebounds"))
            elif re.search(r"אסיסט|assist", part, re.I):
                put(own, take(lambda m: m["play"] == "assist"))
                own.setdefault("play", "assist")
                own.update(big=stats.get("assists"), text=_w("אסיסטים", "assists"))
            else:
                put(own, take(lambda m: m["play"] in MAKES and m["made"], _flash))
                own.setdefault("play", "layup")
                if re.search(r"נקוד|point", part, re.I):
                    own.update(big=stats.get("points"), text=_w("נקודות", "points"))
                elif b == len(words):
                    own["text"] = sc["on_screen_text"]
            out.append({"word": a, **own})
        return out

    # the scenes that tell about one certain play come first: they own it
    for sc in scenes:
        src = sc.pop("src", None)
        hit = src and next((m for m in ms if (m["period"], m["sec"], m["text"]) == (src.get("period") or 0, _secs(src.get("clock")), " ".join(src["text"].split()))), None)
        if hit:
            used.append(hit); put(sc, hit); sc["_own"] = True
    for sc in scenes:
        if sc.pop("_own", False):
            continue
        if sc.get("visual_type") == "hook" and len(set(m.lower() for m in re.findall(r"נקוד|ריבאונד|אסיסט|point|rebound|assist", sc.get("voiceover", ""), re.I))) >= 2:
            sc["cuts"] = cuts(sc, game.get("stats") or {})
            continue
        if sc.get("play") == "arena" and "," in sc.get("voiceover", ""):   # the score, then straight into the game
            words, own = sc["voiceover"].split(), {"play_opt": {}}
            put(own, take(lambda m: m["play"] in MAKES and m["made"], _flash))
            if own.get("play"):
                sc["cuts"] = [{"word": 0, "play": "arena", "play_opt": {}},
                              {"word": max(i for i, w in enumerate(words) if w.endswith(",")) + 1, **own, "text": sc["on_screen_text"]}]
            continue
        play, opt, words = sc.get("play"), sc.get("play_opt") or {}, sc.get("voiceover", "")
        if play in ("hero", "celebrate") and (sc.get("visual_type") == "comparison" or sc.get("beat") == "payoff"):
            # the long talking lines do not stay on one dribble or one dance: their last sentences run over real baskets.
            # Sentences are counted from the end (`sent`), so a line that is worded again later still cuts in the right place.
            ends = [w[-1] for w in words.split() if w[-1] in "!?."]
            shouts = next((i for i, e in enumerate(reversed(ends)) if e != "!"), len(ends) - 1)
            own = [{"play_opt": {}} for _ in range(max(1, min(2, shouts)) if sc.get("visual_type") == "comparison" else 1)] if len(ends) > 1 else []
            for c in own:
                # these cuts are short: a finish at the rim fits whole, a long shot would leave only the net
                put(c, take(lambda m: m["play"] in MAKES - {"three"} and m["made"], _flash) or take(lambda m: m["play"] in MAKES and m["made"], _flash))
            own = [c for c in own if c.get("play")]
            if own:
                sc["cuts"] = [{"word": 0, "play": play, "play_opt": opt, "text": sc["on_screen_text"]},
                              *({"sent": k - len(own), "join": sc.get("beat") == "payoff", **c} for k, c in enumerate(own))]
            continue
        if play == "three" and opt.get("miss"):
            put(sc, take(lambda m: m["play"] == "three" and not m["made"]))
        elif play == "three" and re.search(r"שלוש|from three|from deep|downtown", words, re.I):
            put(sc, take(lambda m: m["play"] == "three" and m["made"] and m["opt"]["dist"] > 6.8))
        elif opt.get("replay") and any(m["play"] in MAKES and m["made"] for m in used):   # a replay shows something we have already seen
            put(sc, max((m for m in used if m["play"] in MAKES and m["made"]), key=_flash))
        elif play in MAKES:
            put(sc, take(lambda m: m["play"] in MAKES and m["made"], _flash))
        elif play == "steal":
            put(sc, take(lambda m: m["play"] == "steal"))
        elif play in ("assist", "assist3"):
            put(sc, take(lambda m: m["play"] in ("assist", "assist3"), lambda m: m["play"] == "assist"))
