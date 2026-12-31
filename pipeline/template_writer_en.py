"""Free script writer, English: builds the Short from ESPN data with rules and templates.

Same structure as the Hebrew writer (pipeline/template_writer.py): a hook with the exact numbers in the first
seconds, short shouted lines, the real clutch plays in order with clock and score, one household comparison,
a punch line and a short call to action. Every scene names the 3D play that is shown (`play`) and how loud the
announcer is (`energy` 1-3).

Voice rules (the renderer and the captions depend on them): numbers are written as words, scores as
"one thirty-two to one eighteen", no digits, dashes or slashes in the voice-over; every line about a play holds
its cue word (see CUE words in pipeline/render.py) so the finish lands on it. On-screen text keeps digits.
"""
from __future__ import annotations

import datetime as dt
import re
import zlib

import config
from pipeline import spoken_name, length, plays
from pipeline.template_writer import _angle, _plus_minus, _is_three, _feet, _secs, _overtime_tie, _filter_news, clutch_plays as _clutch_raw

TEAMS_EN = {
    "ATL": "Atlanta", "BOS": "Boston", "BKN": "Brooklyn", "CHA": "Charlotte", "CHI": "Chicago",
    "CLE": "Cleveland", "DAL": "Dallas", "DEN": "Denver", "DET": "Detroit", "GS": "Golden State",
    "HOU": "Houston", "IND": "Indiana", "LAC": "the Clippers", "LAL": "the Lakers", "MEM": "Memphis",
    "MIA": "Miami", "MIL": "Milwaukee", "MIN": "Minnesota", "NO": "New Orleans", "NY": "the Knicks",
    "OKC": "OKC", "ORL": "Orlando", "PHI": "Philly", "PHX": "Phoenix", "POR": "Portland",
    "SAC": "Sacramento", "SA": "San Antonio", "TOR": "Toronto", "UTAH": "Utah", "WSH": "Washington",
}
ME, NICK = config.PLAYER_NAME, config.PLAYER.nick_en   # full name for the first mention, short name after it

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
QUARTERS = {1: "In the first quarter", 2: "In the second quarter", 3: "In the third quarter", 4: "In the fourth quarter"}
ORD = {1: "first", 2: "second", 3: "third", 4: "fourth"}

# ---------------------------------------------------------------- numbers as words
UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def num(n: int) -> str:
    """0-199 as words: 'thirty-four', 'one hundred and twelve'."""
    n = int(n)
    if n < 20:
        return UNITS[n]
    if n < 100:
        return TENS[n // 10] + ("-" + UNITS[n % 10] if n % 10 else "")
    rest = n - 100
    return "one hundred" + (f" and {num(rest)}" if rest else "")


def score_num(n: int) -> str:
    """How a broadcaster reads a team score: 'one thirty-two', 'one oh five', 'ninety-eight'."""
    n = int(n)
    if n < 100:
        return num(n)
    r = n - 100
    return "one " + ("hundred" if r == 0 else f"oh {UNITS[r]}" if r < 10 else num(r))


def count(n: int, noun: str, singular: str) -> str:
    n = int(n)
    return f"{num(n)} {singular if n == 1 else noun}"


PTS = lambda n: count(n, "points", "point")
REB = lambda n: count(n, "rebounds", "rebound")
AST = lambda n: count(n, "assists", "assist")
MIN = lambda n: count(n, "minutes", "minute")


def _scene(vo, text="", kind="moment", big="", face="deadpan", camera="push_in", beat="", play="", energy=2, **opt):
    return {"play": play, "energy": energy, "play_opt": opt,
            "voiceover": vo.strip(), "on_screen_text": text, "visual_type": kind, "big_number": str(big),
            "face": face, "camera": camera, "beat": beat, "visual": "", "image_prompt": "", "sfx": ""}


def _clock_phrase(period: int | None, clock: str | None) -> str:
    q = QUARTERS.get(period or 0, "In overtime" if (period or 0) > 4 else "")
    try:
        m, s = (clock or "").split(":")
        m, s = int(m), int(float(s))
    except ValueError:
        return q
    if period and period >= 4 and m < 2:
        left = m * 60 + s
        return f"With {count(left, 'seconds', 'second')} left"
    return q


def describe_play(p: dict, last: str, n: int = 0) -> tuple[str, str] | None:
    """ESPN play text -> (voice line, on-screen words). None if not interesting. Every line holds its cue word."""
    t = p["text"]
    low = f"{p.get('type')} {t}".lower()
    when = _clock_phrase(p.get("period"), p.get("clock"))
    own = t.startswith(config.PLAYER_NAME)
    if f"({config.PLAYER_NAME} assists)" in t:
        if _is_three(p):
            return [f"{when}, {NICK} finds the open man... and it's a three.", f"{when}, {NICK} kicks it out to the open man... three."][n % 2], "Assist for three"
        if "dunk" in low:
            return f"{when}, {NICK} with the dime, and the slam.", "Assist for a dunk"
        return f"{when}, {NICK} with the assist, and it's good.", "Assist"
    if f"({config.PLAYER_NAME} steals)" in t:
        return f"{when}, {NICK} picks his pocket, steal.", "Steal"
    if t.startswith(config.PLAYER_NAME) and " blocks " in t:
        return f"{when}, {NICK} with the block, rejected.", "Block"
    if own and " makes " in t:
        if "dunk" in low:
            return f"{when}, {NICK} takes off and throws it down.", "Dunk"
        if _is_three(p):
            return [f"{when}, {NICK} from downtown, bang, three.", f"{when}, {NICK} lets it fly, bang.", f"{when}, {NICK} pulls up from deep, three."][n % 3], "Three"
        if "free throw" in t:
            return None
        if "layup" in low:
            return [f"{when}, {NICK} drives and lays it in.", f"{when}, {NICK} attacks the rim, scores.", f"{when}, {NICK} gets to the basket, bucket."][n % 3], "Drive and score"
        if "hook" in low or "float" in low:
            return f"{when}, {NICK} with the floater, good.", "One hand"
        f = _feet(t)
        return f"{when}, {NICK} {'from mid-range, good' if f >= 10 else 'up close, good' if f else 'scores'}.", "Bucket"
    return None


def hashtags_for(team: str) -> list[str]:
    """YouTube shows the first three above the title: the player, the player's team and #NBA."""
    return [config.PLAYER.hashtags[-1], "#NBA", f"#{team.split()[-1]}", "#Basketball", "#NBAHighlights", "#Shorts"]


COMPARISONS = {
    "cold_but_won": [("It's like a chef whose oven breaks, so he serves a salad, and nobody leaves hungry!", "Broken oven, perfect salad"),
                     ("It's like forgetting your umbrella, and it doesn't even rain!", "No umbrella, no rain")],
    "triple_double": [("It's like a friend who helps you move, carries the boxes, builds the closet, and orders the pizza!", "Carries, builds, orders pizza"),
                      ("It's like a Swiss army knife. Blade, opener, screwdriver, all in one pocket!", "Swiss army knife")],
    "scoring": [("It's like the office coffee machine. Press it, another one! And another one!", "Another one! And another!"),
                ("It's like popcorn in the microwave. Pop! And pop! And you can't stop it!", "Popcorn in the microwave")],
    "playmaker": [("It's like a cab driver who knows every shortcut. He knows where everybody's going!", "Knows every shortcut"),
                  ("It's like grandma at a family dinner. Nobody's plate stays empty!", "Grandma at dinner")],
    "boards": [("It's like a robot vacuum. Whatever hits the floor, ends up with him!", "Robot vacuum"),
               ("It's like the neighbor who takes every parking spot. You got there? It's already his!", "Takes every spot")],
    "steady": [("It's like your house keys. Nobody notices them, until the moment you need them!", "Like your house keys"),
               ("It's like the AC in August. Works quietly, and everybody's happy!", "AC in August")],
    "defense": [("It's like the bouncer at the club. Doesn't matter who you are, you're not getting in tonight!", "Not getting in tonight"),
                ("It's like mom guarding the cake before dinner. Reach for it? Forget it!", "Reach for it? Forget it")],
    "cold_loss": [("It's like a remote with dead batteries. You press, and press, and nothing happens!", "Remote, dead batteries"),
                  ("It's like pushing a door that says pull. Again, and again!", "Pushing a pull door")],
    "quiet_plus": [("It's like salt in the food. You don't see it, but when it's missing, everybody notices!", "Like salt in the food"),
                   ("It's like the small screw in the closet. Nobody sees it, and everything stands on it!", "The small screw")],
    "quiet_win": [("It's like bringing only the chips to the barbecue. Not much, but you still get to party!", "Brought chips, still partied"),
                  ("It's like riding in the back seat. You didn't drive, but you got there with everyone!", "Didn't drive, got there")],
    "quiet_loss": [("It's like showing up at the beach with a surfboard, and there are no waves!", "Surfboard, no waves"),
                   ("It's like waiting for a late bus. You stand there, you wait, and it never comes!", "Waiting for the bus"),
                   ("It's like wifi in the stairwell. Signal, no signal!", "Signal, no signal")],
    "role_loss": [("It's like one good tire, on a car with three flats!", "One good tire"),
                  ("It's like one steady leg, on a wobbly table!", "Steady leg, wobbly table")],
    "tough_loss": [("It's like bringing the best cake, to a party that got cancelled!", "Perfect cake, no party"),
                   ("It's like cleaning the whole house, and then the grandkids show up!", "Cleaned it all, then the kids came")],
}
COMPARISONS["near_triple"] = COMPARISONS["triple_double"]


def _pick(options: list, g: dict, salt: int = 0):
    return options[zlib.crc32(f"{g.get('event_id')}/{salt}".encode()) % len(options)]


def _time_call(sec: float) -> str:
    n = int(sec)
    if n >= 60:
        return "Under two minutes" if n >= 90 else "Under ninety seconds"
    if n < 2:
        return "One second left"
    return f"{num(n).capitalize()} seconds left"


def _margin_call(mine: int, theirs: int) -> str:
    d = mine - theirs
    if d == 0:
        return "All tied up!"
    return f"{'Up' if d > 0 else 'Down'} {num(abs(d))}!"


# the clutch items: (lead-in, shout, on-screen text, play). The shout holds the cue word.
CLUTCH_EN = {
    "assist3": ("{n} has it, finds the shooter", "Three!", "Assist for three"),
    "assist": ("{n} has it, the assist", "Bucket!", "Huge assist"),
    "assist_dunk": ("{n} finds him for the alley-oop", "Slam!", "Alley-oop assist"),
    "dunk": ("{n} drives, rises", "And slams it!", "Dunk!"),
    "three": ("{n} pulls up from downtown", "Three!", "Three!"),
    "putback": ("{n} grabs the offensive board", "And puts it back in!", "Putback"),
    "layup": ("{n} drives", "Lays it in!", "Drive and score"),
    "layup2": ("{n} drives again", "And lays it in again!", "Drive and score"),
    "mid": ("{n} rises", "Good!", "Big bucket"),
    "float": ("{n} drives into the lane", "Floater, good!", "Floater!"),
    "steal": ("{n} reaches in", "Steal!", "Steal!"),
    "block": ("{n} goes up", "Rejected!", "Block!"),
}


def clutch_plays(g: dict, limit: int = 4) -> list[dict]:
    """The Hebrew writer finds the plays; here only the words change."""
    out = _clutch_raw(g, limit)
    for i, c in enumerate(out):
        kind = c["item"][3]
        low = c["src"]["text"].lower()
        if kind == "mid" and ("float" in low or "hook" in low or 0 < _feet(c["src"]["text"]) <= 8):
            key = "float"
        elif kind == "assist" and "dunk" in low:
            key = "assist_dunk"
        elif kind == "layup" and any(o["item"][3] in ("layup", "dunk") for o in out[:i]):
            key = "layup2"
        else:
            key = kind
        lead, bang, txt = CLUTCH_EN[key]
        c["item"] = (lead.format(n=NICK), bang, txt, kind)
        c["bug"]["period"] = "OT" if (c["bug"].get("period") or "").startswith("הארכה") else "Q4"
    return out


def write_short(facts: dict) -> dict:
    for n in (4, 3, 2, 1):
        short = _write(facts, n)
        if length.spoken_time([s for s in short["scenes"] if not s.get("w")]) <= length.TOTAL - length.OUTRO + 2:
            break
    return short


def _optional(sc: dict, weight: float, group: str = "") -> dict:
    return {**sc, "w": weight, **({"grp": group} if group else {})}


def _write(facts: dict, max_clutch: int) -> dict:
    g = facts["game"]
    st = g["stats"]
    last = config.PLAYER_NAME.split()[-1]
    won = g["result"] == "W"
    p, r, a = st["points"], st["rebounds"], st["assists"]
    fgm, fga = map(int, st["fg"].split("/"))
    tpm, tpa = map(int, st["three"].split("/"))
    mins = int(float(st.get("minutes") or 0))
    me, opp = g["team"], g["opponent"]
    opp_en = TEAMS_EN.get(opp["abbr"], opp["name"])
    me_en = TEAMS_EN.get(me["abbr"], me["name"])
    Me_en = me_en[0].upper() + me_en[1:]
    when_utc = dt.datetime.fromisoformat(g["date_utc"].replace("Z", "+00:00"))
    day = WEEKDAYS[(when_utc - dt.timedelta(hours=5)).weekday()]
    where = f"against {opp_en}" if g.get("neutral_site") else f"on the road in {opp_en}" if me["home_away"] == "away" and not opp_en.startswith("the ") else \
        f"on the road against {opp_en}" if me["home_away"] == "away" else f"at home against {opp_en}"
    angle = _angle(st, won)
    pm_val = _plus_minus(st)
    periods = g.get("periods") or max([x.get("period") or 0 for x in g.get("all_player_plays", [])] or [4])
    S = []
    ot = periods > 4
    clutch = clutch_plays(g, max_clutch)
    near = sum(v >= 10 for v in (p, r, a)) == 2 and min(p, r, a) in (8, 9)
    of = lambda m, n: f"{num(m)} of {num(n)}"

    # 1. HOOK
    if angle == "triple_double":
        S.append(_scene(f"Triple double! {ME}! {PTS(p)}, {REB(r)}, {AST(a)}!", "Triple double", "hook",
                        f"{p}-{r}-{a}", beat="hook", play="dunk", energy=3))
    elif angle == "cold_but_won":
        S.append(_scene(f"{of(fgm, fga).capitalize()}! That's how {ME} shot tonight, and he still got the win!",
                        f"{fgm}/{fga} FG", "hook", f"{fgm}/{fga}", beat="hook", play="three", energy=3, miss=True))
    elif angle == "cold_loss":
        S.append(_scene(f"{of(fgm, fga).capitalize()}! The rim was closed tonight for {ME}!", f"{fgm}/{fga} FG", "hook", f"{fgm}/{fga}",
                        beat="hook", play="three", energy=3, miss=True))
    elif not won and p >= 15:
        S.append(_scene(f"{' '.join([PTS(p).capitalize() + '!'] + [REB(r).capitalize() + '!'] * (r >= 3) + [AST(a).capitalize() + '!'] * (a >= 3))} And {ME} still goes home without the win!",
                        "Huge. Not enough." if p >= 20 else "Not enough", "hook", p, beat="hook", play="dunk", energy=3))
    elif p >= 20:
        S.append(_scene(f"{PTS(p).capitalize()}! {ME} went off tonight, and {opp_en} had no answer!",
                        f"{p} points", "hook", p, beat="hook", play="dunk", energy=3))
    elif angle == "defense":
        kind = "block" if st["blocks"] >= st["steals"] else "steal"
        what = count(st["blocks"], "blocks", "block") if kind == "block" else count(st["steals"], "steals", "steal")
        S.append(_scene(f"{what.capitalize()}! {ME} did the dirty work on defense tonight!", what.capitalize(), "hook",
                        st["blocks"] if kind == "block" else st["steals"], beat="hook", play=kind, energy=3))
    elif angle == "quiet_plus":
        S.append(_scene(f"Plus {num(pm_val)}! That's what happened to {me_en} with {ME} on the floor!", f"{pm_val:+d} on the floor", "hook", f"{pm_val:+d}",
                        beat="hook", play="assist", energy=3))
    elif angle == "quiet_win":
        S.append(_scene(f"{Me_en} wins! {ME}? A quiet night, with {PTS(p)}!", "Win on a quiet night", "hook", p,
                        beat="hook", play="layup" if fgm else "rebound" if r else "cross", energy=3))
    elif angle == "role_loss":
        S.append(_scene(f"{PTS(p).capitalize()} for {ME}, {of(fgm, fga)} from the field! And {me_en}? They lose!", f"{p} points", "hook", p,
                        beat="hook", play="layup", energy=3))
    elif angle == "quiet_loss":
        S.append(_scene(f"{'Just ' + PTS(p) if p else 'Zero points'}! A tough night for {ME}, and for {me_en}!", "Tough night", "hook", p,
                        beat="hook", energy=3, **({"play": "three", "miss": True} if fga > fgm else {"play": "layup" if fgm else "rebound" if r else "cross"})))
    elif p >= 15:
        S.append(_scene(f"{PTS(p).capitalize()}! {ME} scores, and {me_en} wins!", f"{p} points", "hook", p, beat="hook", play="dunk", energy=3))
    elif a >= 6 and a >= r - 2:
        S.append(_scene(f"{AST(a).capitalize()}! {ME} {'ran the whole show tonight' if a >= 8 else 'found his teammates all night'}!", f"{a} assists", "hook", a,
                        beat="hook", play="assist", energy=3))
    else:
        S.append(_scene(f"{REB(r).capitalize()}! {ME} owned the paint tonight!", f"{r} rebounds", "hook", r, beat="hook",
                        play="rebound", energy=3))

    # 2. CONTEXT
    S.append(_scene(f"Here's the deal: {day}, {me_en} {where}, {NICK} plays {MIN(mins)}!",
                    f"{mins} minutes", "scoreboard", camera="static", beat="context", play="arena", energy=2))
    if st.get("starter") is not None:
        S.append(_optional(_scene(f"{NICK} {'starts' if st['starter'] else 'comes off the bench'}!", "Starter" if st["starter"] else "Off the bench", "moment",
                                  beat="context", play="cross", energy=2), 1))

    # 3. SHOOTING
    ftm, fta = map(int, st["ft"].split("/"))
    mark = len(S)
    fg_vo = f"{of(fgm, fga)} from the field"
    if fta >= 4 and ftm == fta:
        S.append(_scene(f"He goes {fg_vo}, scores!", f"{fgm}/{fga} FG", "stat", f"{fgm}/{fga}", beat="plant", play="layup", energy=2))
        S.append(_scene(f"And at the line? Perfect! {of(ftm, fta).capitalize()}!", f"{ftm}/{fta} FT", "stat",
                        f"{ftm}/{fta}", beat="plant", play="ft", energy=2))
    elif fga < 4 or angle == "role_loss":
        pass
    elif tpm >= 3 and tpm / tpa >= .4:
        S.append(_scene(f"He's hot from downtown! {of(tpm, tpa).capitalize()} from three!", f"{tpm}/{tpa} 3PT", "stat",
                        f"{tpm}/{tpa}", beat="plant", play="three", energy=3))
    elif (st["fg_pct"] or 0) < 35 and not angle.startswith("cold"):
        S.append(_scene(f"The shots? Not falling! {fg_vo.capitalize()}!", f"{fgm}/{fga} FG", "stat", f"{fgm}/{fga}", beat="plant", play="three",
                        energy=2, miss=True))
    elif not angle.startswith("cold"):
        S.append(_scene(f"He scores, {fg_vo}{', and keeps attacking' if fga >= 10 else ''}!", f"{fgm}/{fga} FG", "stat", f"{fgm}/{fga}",
                        beat="plant", play="layup", energy=2))

    said = " ".join(x["voiceover"] for x in S)
    if tpa >= 3 and "from three" not in said and "From deep" not in said:
        S.append(_optional(_scene(f"From deep? {'Just ' + num(tpm) if tpm * 3 <= tpa else num(tpm).capitalize()} for {num(tpa)}!", f"{tpm}/{tpa} 3PT", "stat", f"{tpm}/{tpa}", beat="plant",
                                  play="three", energy=2, **({} if tpm * 2 >= tpa else {"miss": True})), 2.5))
    if fta >= 2 and "at the line" not in said:
        S.append(_optional(_scene(f"And at the line? {of(ftm, fta).capitalize()}, good!", f"{ftm}/{fta} FT", "stat", f"{ftm}/{fta}", beat="plant",
                                  play="ft", energy=2), 2))
    S[mark:] = [x if x.get("w") else _optional(x, 4) for x in S[mark:]]

    # 4. BOARDS and ASSISTS
    mark = len(S)
    if r >= 5:
        double = " Double double!" if r >= 10 and sum(v >= 10 for v in (p, r, a)) == 2 else ""
        S.append(_scene(f"{_pick(['Ball off the rim? His rebound!', 'Who grabs the board? Him!', 'Ball bounces off the rim? He is already there, rebound!'], g)} {REB(r).capitalize()}!{double}",
                        f"{r} rebounds", "stat", r, beat="rival", play="rebound", energy=3))
    if a >= 3:
        tail = " One assist short of a triple double!" if near and a == 9 else ""
        S.append(_scene(f"{_pick(['And he dishes too!', 'And his teammates eat!', 'Need a bucket? He finds you!'], g, 1)} {AST(a).capitalize()}!{tail}",
                        f"{a} assists", "stat", a, beat="rival", play="assist", energy=2))
    if st["steals"] + st["blocks"] >= 3 and angle != "defense":
        kind = "steal" if st["steals"] >= st["blocks"] else "block"
        steals, blocks = count(st["steals"], "steals", "steal"), count(st["blocks"], "blocks", "block")
        first, second = (steals, blocks) if kind == "steal" else (blocks, steals)
        n1, n2 = (st["steals"], st["blocks"]) if kind == "steal" else (st["blocks"], st["steals"])
        S.append(_scene(f"And on defense? {first.capitalize()}!", "Locking it down", "stat", "", beat="rival", play=kind, energy=2))
        if n1 and n2:
            S.append(_scene(f"Plus {second}! Denied!", "Denied!", "stat", "", beat="rival", play="block" if kind == "steal" else "steal", energy=3))
    S[mark:] = [_optional(x, 3, "defense") if x["play"] in ("steal", "block") else _optional(x, 12 if angle == {"rebound": "boards", "assist": "playmaker"}.get(x["play"]) else 5)
                for x in S[mark:]]
    told = S[0]["voiceover"]
    small = [x for x in ((REB(r), "rebounds", r, 5), (AST(a), "assists", a, 3)) if 0 < x[2] < x[3] and x[0] not in told]
    few = [x[0] for x in small]
    if few:
        few_txt = " + ".join(f"{n} {w if n > 1 else w[:-1]}" for _, w, n, _ in small)
        S.append(_optional(_scene(f"He adds {' and '.join(few)} {'along the way' if p else 'tonight'}!", few_txt, "stat", beat="rival",
                                  play="rebound" if small[0][1] == "rebounds" else "assist", energy=2), 3))

    mark = len(S)
    if (st.get("fouls") or 0) >= 5:
        S.append(_optional(_scene("And five fouls! One more, and he's out!" if st["fouls"] == 5 else "And six fouls! He finished the game on the bench!",
                                  f"{st['fouls']} fouls", "stat", st["fouls"], beat="rival", play="cross", energy=2), 2.5))
        S[-1]["per"] = 3.9
    q1, q2 = me.get("quarters") or [], opp.get("quarters") or []
    if len(q1) == len(q2) >= 4 and sum(q1) == me["score"] and sum(q2) == opp["score"]:
        k = max(range(4), key=lambda i: abs(q1[i] - q2[i]))
        hi, lo, team = (q1[k], q2[k], me_en) if q1[k] > q2[k] else (q2[k], q1[k], opp_en)
        if hi - lo >= 6:
            lead, now = sum(q1[:k]) - sum(q2[:k]), sum(q1[:k + 1]) - sum(q2[:k + 1])
            which = ORD[k + 1]
            ahead = me_en if lead > 0 else opp_en
            intro = f"{ahead[0].upper() + ahead[1:]} was up, and then it all flipped! The {which} quarter alone," if lead * now < 0 else f"The most lopsided quarter? The {which}!"
            S.append(_optional(_scene(f"{intro} {num(hi)} to {num(lo)}, {team}!", f"{which.capitalize()} quarter", "stat", f"{hi}-{lo}",
                                      beat="rival", play="cross", energy=2), 4))
            S[-1]["per"] = k + 1.5
        h1, h2 = sum(q1[:2]), sum(q2[:2])
        S.append(_optional(_scene("At the half? " + (f"Tied, {score_num(h1)} all!" if h1 == h2 else f"{score_num(max(h1, h2)).capitalize()} to {score_num(min(h1, h2))}, {me_en if h1 > h2 else opp_en}!"),
                                  "Halftime", "stat", f"{max(h1, h2)}-{min(h1, h2)}", beat="rival", play="hero", energy=2), 2))
        S[-1]["per"] = 2.6
        h1, h2 = sum(q1[:3]), sum(q2[:3])
        S.append(_optional(_scene("After three? " + (f"Tied, {score_num(h1)} all!" if h1 == h2 else f"{score_num(max(h1, h2)).capitalize()} to {score_num(min(h1, h2))}, {me_en if h1 > h2 else opp_en}!"),
                                  "After three", "stat", f"{max(h1, h2)}-{min(h1, h2)}", beat="rival", play="hero", energy=2), .6))
        S[-1]["per"] = 3.6

    # 5. DRAMA
    def overtime():
        S.append(_scene("And the game? We're going to overtime!", "Overtime!", "moment", beat="crisis", play="hero", energy=3))
        tie = _overtime_tie(g)
        if tie:
            S[-1]["bug"] = {"a0": tie, "b0": tie, "a": tie, "b": tie, "clock": None, "period": "TIED"}

    PL = {"Dunk": "dunk", "Three": "three", "Drive and score": "layup", "Steal": "steal", "Block": "block", "Bucket": "three", "One hand": "layup"}

    def other_plays(allowed) -> None:
        kinds = []
        for hp in g.get("highlight_plays", []):
            d = describe_play(hp, last) if allowed(hp) else None
            if d:
                d = describe_play(hp, last, kinds.count(d[1]))
            if not d or kinds.count(d[1]) >= 2:
                continue
            new = d[1] not in kinds and d[1] not in {x["on_screen_text"] for x in S}
            S.append(_optional(_scene(d[0].rstrip(".") + "!", d[1], "moment", beat="turn", energy=3,
                                      play="assist3" if d[1] == "Assist for three" else PL.get(d[1], "assist"),
                                      **({"dist": 4.6} if d[1] == "Bucket" else {})), 6 if new and len(set(kinds)) < 2 else 3.6))
            S[-1]["per"], S[-1]["src"], S[-1]["when"] = hp.get("period") or 0, hp, _clock_phrase(hp.get("period"), hp.get("clock"))
            kinds.append(d[1])
        boards = [q for q in g.get("all_player_plays") or [] if q["text"].startswith(config.PLAYER_NAME) and "rebound" in q["text"] and allowed(q)]
        told_in = {x.get("per") for x in S[mark:]}
        for q in list({q.get("period") or 0: q for q in boards if (q.get("period") or 0) not in told_in}.values())[-2:]:
            q_when, off = _clock_phrase(q.get("period"), q.get("clock")), "offensive" in q["text"]
            S.append(_optional(_scene(f"{q_when}, {NICK} {'grabs the offensive rebound' if off else 'cleans up the defensive rebound'}!", "Rebound", "moment", beat="turn",
                                      play="rebound", energy=2), 1.2))
            S[-1]["per"], S[-1]["src"], S[-1]["when"] = q.get("period") or 0, q, q_when
        S[mark:] = sorted(S[mark:], key=lambda x: x["per"])

    if clutch:
        other_plays(lambda hp: (hp.get("period") or 0) < periods and hp["text"] not in {c["src"]["text"] for c in clutch})
        if ot:
            overtime()
        for i, c in enumerate(clutch):
            lead, bang, txt, play = c["item"]
            when_c = _time_call(c["sec"]) if i == 0 or clutch[i - 1]["sec"] - c["sec"] >= 4 else "And right after that"
            S.append(_scene(f"{when_c}, {lead}... {bang} {_margin_call(c['mine'], c['theirs'])}", txt, "moment",
                            beat="turn", play="three" if play == "mid" else play,
                            energy=3, **({"dist": 4.6} if play == "mid" else {})))
            S[-1]["bug"], S[-1]["src"] = c["bug"], c["src"]
    else:
        other_plays(lambda hp: True)
        if ot:
            k = next((i for i, x in enumerate(S) if i >= mark and (x.get("src") or {}).get("period", 0) > 4), len(S))
            overtime()
            S.insert(k, S.pop())

    # 6. REVEAL
    if pm_val >= 5 and angle != "quiet_plus":
        S.append(_optional(_scene(f"{_pick(['Listen to this:', 'Now check this out:', 'And one more number:'], g, 2)} with {NICK} on the floor, {me_en} was plus {num(pm_val)}!",
                                  f"With {NICK} on the floor", "stat", f"{pm_val:+d}", beat="reveal", play="cross", energy=2), 4))
    comp = angle if angle in ("defense", "cold_loss", "role_loss") or angle.startswith("quiet") else "tough_loss" if not won else "near_triple" if near else angle
    comp_vo, comp_txt = _pick(COMPARISONS[comp], g)
    comp_vo = re.sub(r"^It's like", f"{NICK}'s night? Like", comp_vo)
    S.append(_scene(comp_vo, comp_txt, "comparison", camera="pan_right", beat="reveal", energy=2,
                    **({"play": "hero"} if won or angle in ("defense", "role_loss") else {"play": "three", "miss": True, "ang": -0.5})))

    # 7. PAYOFF + CTA
    tops = [int(x["value"]) for x in g.get("game_leaders") or [] if x.get("category") == "Points" and str(x.get("value")).isdigit()]
    led = p >= 20 and bool(tops) and p >= max(tops)
    big = (led or sum(v >= 10 for v in (p, r, a)) == 3) and (won or opp["score"] - me["score"] < 15)
    final_vo = f"{score_num(max(me['score'], opp['score']))} to {score_num(min(me['score'], opp['score']))}"
    if won:
        end = f"And tonight? Tonight belongs to {NICK}!" if big else "Even a quiet night ends with a smile!" if angle == "quiet_win" else f"What a night for {NICK}!" if p >= 20 else f"And {NICK} played his part!"
        S.append(_scene(f"Final! {final_vo.capitalize()}, {me_en} wins! {end}", f"{Me_en} wins!", "scoreboard",
                        camera="static", beat="payoff", play="celebrate", energy=3))
    else:
        end, txt = (f"But the performance of the night? {NICK}'s!", "Performance of the night") if big else (f"Big night for {NICK}, but not enough this time!" if p >= 20 else "Not enough this time!", "Not enough")
        S.append(_scene(f"Final! {final_vo.capitalize()}, {opp_en} wins it. {end}", txt, "scoreboard", camera="static",
                        beat="payoff", energy=3, **({"play": "dunk", "replay": True} if big else {"play": "hero"})))
    rec = re.fullmatch(r"(\d+)-(\d+)", me.get("record") or "")
    if rec:
        S.append(_optional(_scene(f"{Me_en} is now {num(int(rec[1]))} and {num(int(rec[2]))} on the season!",
                                  f"{me['abbr']} record", "stat", f"{rec[1]}-{rec[2]}", beat="payoff", play="hero", energy=2), 1))
    S.append(_optional(_scene(f"What grade do you give {NICK}? Tell me in the comments!", "Your grade?", "moment", beat="cta", energy=2,
                              **({"play": "layup", "replay": True} if fgm else {"play": "hero"})), 3))
    S.append(_scene("Subscribe, the next game is coming!", "Next game is coming", "cta", camera="static", beat="cta",
                    play="celebrate" if won else "hero", energy=2))
    spoken_name.scenes(S)
    S = length.choose(S)
    for x, y in zip(S, S[1:]):
        if y.get("when") in QUARTERS.values() and x.get("when") == y["when"]:
            y["voiceover"] = y["voiceover"].replace(y["when"], "Same quarter" if x["voiceover"].startswith("In the") else "Still in that quarter", 1)
            x["grp"] = y["grp"] = y["when"]
    for x in S:
        x.pop("when", None), x.pop("per", None)
    plays.assign(S, g, config.PLAYER_NAME)
    for i, s in enumerate(S, 1):
        s["id"] = i

    # ---------------- metadata (plain name, no catchphrase)
    titles = {
        "cold_but_won": [f"The night {ME}'s shots wouldn't fall", f"{ME} missed, and {me_en} still won"],
        "triple_double": [f"{ME} triple double vs {opp_en}", f"{ME} did everything vs {opp_en}"],
        "near_triple": [f"{ME} was close to a triple double", f"{ME} almost had a triple double vs {opp_en}"],
        "scoring": [f"The night {ME} couldn't stop scoring", f"{opp_en} had no answer for {ME}"] if won
                   else [f"{ME} did everything, and it wasn't enough", f"{ME}'s big night ends in a loss"],
        "playmaker": [f"{ME}'s passing vs {opp_en}", f"The night {ME} fed everybody"],
        "boards": [f"Every rebound ended with {ME}", f"{ME} owned the glass vs {opp_en}"],
        "steady": [f"How much {ME} really helped {me_en} win", f"{ME}'s night vs {opp_en}"],
        "defense": [f"The night {ME} locked it down", f"{ME}'s defense vs {opp_en}"],
        "cold_loss": [f"The night the rim closed on {ME}", f"What happened to {ME}'s shot vs {opp_en}"],
        "quiet_plus": [f"The {ME} number nobody talks about", f"What {ME} did quietly vs {opp_en}"],
        "quiet_win": [f"A quiet night for {ME}, and a win", f"{me_en} won, so what about {ME}?"],
        "quiet_loss": [f"What happened to {ME} vs {opp_en}?", f"{ME}'s tough night vs {opp_en}", f"Why it didn't work for {ME} tonight"],
        "role_loss": [f"{ME} scored, and {me_en} lost", f"{ME} scored {p} vs {opp_en}, not enough"],
        "tough_loss": [f"The {ME} game nobody celebrated", f"{ME}'s night vs {opp_en} ends in a loss"],
    }
    title = _pick(titles[angle], g, 1)
    title = title[0].upper() + title[1:]
    opts = [title, f"{p}-{r}-{a}: {ME} vs {opp_en}", f"What really happened to {ME} vs {opp_en}"]
    some = lambda n, text: [text] if n else []
    pl = lambda n, w: f"{n} {w if n != 1 else w[:-1]}"
    stat_line = ", ".join([pl(p, "points"), *some(r, pl(r, "rebounds")), *some(a, pl(a, "assists")), *some(st["steals"], pl(st["steals"], "steals")),
                           *some(st["blocks"], pl(st["blocks"], "blocks")), *some(fga, f"{fgm}-{fga} FG"), *some(tpa, f"{tpm}-{tpa} 3PT"),
                           *some(fta, f"{ftm}-{fta} FT"), f"{mins} minutes"]) + "."
    hashtags = hashtags_for(me["name"])
    desc = "\n".join([
        f"{ME} as the {me['name']} {'beat' if won else 'lost to'} the {opp['name']}, {max(me['score'], opp['score'])}-{min(me['score'], opp['score'])}.",
        stat_line,
        "Source: ESPN (official box score).",
    ])
    tags = [ME, *config.PLAYER.tags_en, "NBA", "basketball", "NBA highlights", me["name"], opp["name"], "Shorts", f"{me['abbr']} vs {opp['abbr']}"]
    return {
        "schema_version": "1.0",
        "writer": "template-en",
        "language": "en",
        "angle": angle,
        "title": title + " #Shorts",
        "title_options": opts,
        "reversal": comp_txt,
        "description": desc,
        "hashtags": hashtags,
        "tags": tags,
        "thumbnail_text": S[0]["on_screen_text"],
        "script": {"full_text": " ".join(s["voiceover"] for s in S)},
        "scenes": S,
        "game": g,
        "sources": [g.get("espn_url")] + [n["url"] for n in _filter_news(g) if n.get("url")],
    }
