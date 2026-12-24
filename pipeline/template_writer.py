"""Free script writer: builds the Hebrew Short from ESPN data with rules and templates.

No API key and no cost. The script is called like a live broadcast: a hook with the exact numbers in the
first seconds, short shouted lines, the real clutch plays in order with clock and score, one household
comparison, a punch line and a short call to action. Each scene also names the 3D play that is shown
(`play`) and how loud the announcer is (`energy` 1-3). Voice-over numbers are written as Hebrew
words (correct gender) so the TTS reads them naturally; on-screen text keeps digits.
"""
from __future__ import annotations

import datetime as dt
import re

import config
from pipeline import plays

TEAMS_HE = {
    "ATL": "אטלנטה", "BOS": "בוסטון", "BKN": "ברוקלין", "CHA": "שארלוט", "CHI": "שיקגו",
    "CLE": "קליבלנד", "DAL": "דאלאס", "DEN": "דנבר", "DET": "דטרויט", "GS": "גולדן סטייט",
    "HOU": "יוסטון", "IND": "אינדיאנה", "LAC": "הקליפרס", "LAL": "הלייקרס", "MEM": "ממפיס",
    "MIA": "מיאמי", "MIL": "מילווקי", "MIN": "מינסוטה", "NO": "ניו אורלינס", "NY": "הניקס",
    "OKC": "אוקלהומה סיטי", "ORL": "אורלנדו", "PHI": "פילדלפיה", "PHX": "פיניקס", "POR": "פורטלנד",
    "SAC": "סקרמנטו", "SA": "סן אנטוניו", "TOR": "טורונטו", "UTAH": "יוטה", "WSH": "וושינגטון",
}
WEEKDAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
QUARTERS = {1: "ברבע הראשון", 2: "ברבע השני", 3: "ברבע השלישי", 4: "ברבע הרביעי"}

# ---------------------------------------------------------------- Hebrew numbers
F_UNITS = ["", "אחת", "שתיים", "שלוש", "ארבע", "חמש", "שש", "שבע", "שמונה", "תשע"]
M_UNITS = ["", "אחד", "שניים", "שלושה", "ארבעה", "חמישה", "שישה", "שבעה", "שמונה", "תשעה"]
F_TEENS = ["עשר", "אחת עשרה", "שתים עשרה", "שלוש עשרה", "ארבע עשרה", "חמש עשרה", "שש עשרה",
           "שבע עשרה", "שמונה עשרה", "תשע עשרה"]
M_TEENS = ["עשרה", "אחד עשר", "שנים עשר", "שלושה עשר", "ארבעה עשר", "חמישה עשר", "שישה עשר",
           "שבעה עשר", "שמונה עשר", "תשעה עשר"]
TENS = ["", "", "עשרים", "שלושים", "ארבעים", "חמישים", "שישים", "שבעים", "שמונים", "תשעים"]


def num(n: int, fem: bool = True) -> str:
    """Hebrew number words, 0-199 (absolute form)."""
    n = int(n)
    if n == 0:
        return "אפס"
    units, teens = (F_UNITS, F_TEENS) if fem else (M_UNITS, M_TEENS)
    parts = []
    if n >= 100:
        parts.append("מאה")
        n -= 100
    if n >= 20:
        parts.append(TENS[n // 10])
        if n % 10:
            parts.append(units[n % 10])
    elif n >= 10:
        parts.append(teens[n - 10])
    elif n:
        parts.append(units[n])
    if len(parts) > 1:
        parts[-1] = "ו" + parts[-1]
    return " ".join(parts)


def count(n: int, noun: str, fem: bool, singular: str) -> str:
    """'שתי נקודות', 'ריבאונד אחד', 'שבעה אסיסטים'."""
    n = int(n)
    if n == 1:
        return f"{singular} {'אחת' if fem else 'אחד'}"
    if n == 2:
        return f"{'שתי' if fem else 'שני'} {noun}"
    return f"{num(n, fem)} {noun}"


PTS = lambda n: count(n, "נקודות", True, "נקודה")
REB = lambda n: count(n, "ריבאונדים", False, "ריבאונד")
AST = lambda n: count(n, "אסיסטים", False, "אסיסט")
MIN = lambda n: count(n, "דקות", True, "דקה")


# ---------------------------------------------------------------- helpers
def _scene(vo, text="", kind="moment", big="", face="deadpan", camera="push_in", beat="", play="", energy=2, **opt):
    return {"play": play, "energy": energy, "play_opt": opt,
            "voiceover": vo.strip(), "on_screen_text": text, "visual_type": kind, "big_number": str(big),
            "face": face, "camera": camera, "beat": beat, "visual": "", "image_prompt": "", "sfx": ""}


def _clock_phrase(period: int | None, clock: str | None) -> str:
    q = QUARTERS.get(period or 0, "בהארכה" if (period or 0) > 4 else "")
    try:
        m, s = (clock or "").split(":")
        m, s = int(m), int(float(s))
    except ValueError:
        return q
    if period and period >= 4 and m < 2:
        left = m * 60 + s
        return f"{num(left, False) if left != 1 else 'שנייה אחת'} {'שניות' if left != 1 else ''} לסיום".replace("  ", " ")
    return q


def describe_play(p: dict, last: str) -> tuple[str, str] | None:
    """English ESPN play text -> (Hebrew voice line, on-screen words). None if not interesting."""
    t = p["text"]
    when = _clock_phrase(p.get("period"), p.get("clock"))
    own = t.lower().startswith(("deni " + last.lower()).lower()) or t.startswith(config.PLAYER_NAME)
    if f"({config.PLAYER_NAME} assists)" in t:
        if "three point" in t:
            return f"{when}, דני מוסר מחוץ לקשת, והחבר תוקע שלשה.", "אסיסט לשלשה"
        if "dunk" in t.lower():
            return f"{when}, מסירה של דני, ודאנק של החבר.", "אסיסט לדאנק"
        return f"{when}, דני מוצא את החבר הפנוי, סל קל.", "עוד אסיסט"
    if f"({config.PLAYER_NAME} steals)" in t:
        return f"{when}, דני גונב את הכדור מהיריב.", "חטיפה"
    if t.startswith(config.PLAYER_NAME) and " blocks " in t:
        return f"{when}, דני סוגר את הסל בחסימה.", "חסימה"
    if own and " makes " in t:
        if "dunk" in t.lower():
            return f"{when}, דני עף לטבעת ומטביע.", "דאנק"
        if "three point" in t:
            return f"{when}, דני מרים מחוץ לקשת, ושלשה.", "שלשה"
        if "free throw" in t:
            return None
        if "layup" in t.lower() or "driving" in t.lower():
            return f"{when}, דני חודר עד הסל ומניח.", "חדירה"
        return f"{when}, דני קולע מחצי מרחק.", "קליעה"
    return None


def _angle(st: dict, won: bool) -> str:
    p, r, a = st["points"], st["rebounds"], st["assists"]
    tens = sum(v >= 10 for v in (p, r, a))
    fgm, fga = map(int, st["fg"].split("/"))
    cold = fga >= 10 and (st["fg_pct"] or 0) < 40
    if tens == 3:
        return "triple_double"
    if cold and won:
        return "cold_but_won"
    if p >= 25:
        return "scoring"
    if tens == 2 and min(p, r, a) >= 7:
        return "near_triple"
    if a >= 8:
        return "playmaker"
    if r >= 10:
        return "boards"
    return "steady" if won else "tough_loss"


COMPARISONS = {
    "cold_but_won": ("זה כמו טבח שהתנור שלו התקלקל, והגיש סלט, ואף אחד לא יצא רעב!", "תנור מקולקל, סלט מושלם"),
    "triple_double": ("זה כמו חבר שבא לעזור במעבר דירה, וגם סוחב, גם מרכיב את הארון, וגם מזמין פיצה!", "סוחב, מרכיב, מזמין פיצה"),
    "near_triple": ("זה כמו חבר שבא לעזור במעבר דירה, וגם סוחב, גם מרכיב את הארון, וגם מזמין פיצה!", "סוחב, מרכיב, מזמין פיצה"),
    "scoring": ("זה כמו מכונת קפה במשרד. לוחצים, ויוצא עוד אחד! ועוד אחד!", "עוד אחד! ועוד אחד!"),
    "playmaker": ("זה כמו נהג מונית שמכיר כל קיצור דרך. הוא יודע לאן כולם הולכים!", "מכיר כל קיצור דרך"),
    "boards": ("זה כמו שואב אבק רובוטי. כל מה שנופל, נגמר אצלו!", "שואב אבק רובוטי"),
    "steady": ("זה כמו המפתחות של הבית. לא שמים לב אליהם, עד הרגע שצריך אותם!", "כמו המפתחות של הבית"),
    "tough_loss": ("זה כמו להביא את העוגה הכי טובה, למסיבה שבוטלה!", "עוגה מושלמת, מסיבה מבוטלת"),
}


# ---------------------------------------------------------------- clutch plays
def _secs(clock: str | None) -> float:
    parts = str(clock or "0").split(":")
    try:
        return int(parts[0]) * 60 + float(parts[1]) if len(parts) == 2 else float(parts[0])
    except ValueError:
        return 0.0


def _time_call(sec: float) -> str:
    n = int(sec)
    if n >= 60:
        return "דקה וחצי לסיום" if n >= 80 else "דקה לסיום"
    if n < 2:
        return "שנייה לסיום"
    return f"{'שתי' if n == 2 else num(n)} שניות לסיום"


def _margin_call(mine: int, theirs: int) -> str:
    d = mine - theirs
    if d == 0:
        return "שוויון!"
    n = {1: "אחת", 2: "שתיים"}.get(abs(d), num(abs(d)))
    return f"{'יתרון' if d > 0 else 'פיגור'} {n}!"


def clutch_plays(g: dict, limit: int = 4) -> list[dict]:
    """Deni's own baskets, assists, steals and blocks in the last 100 seconds of a close game, in order."""
    plays = g.get("all_player_plays") or []
    last_p = max([p.get("period") or 0 for p in plays] or [0])
    away = g["team"]["home_away"] == "away"
    name, out, board = config.PLAYER_NAME, [], None
    for p in plays:
        sec, t = _secs(p.get("clock")), " ".join((p.get("text") or "").split())
        if (p.get("period") or 0) != last_p or last_p < 4 or sec > 100:
            continue
        try:
            a, h = map(int, p["score"].split("-"))
        except ValueError:
            continue
        mine, theirs = (a, h) if away else (h, a)
        if f"{name} offensive rebound" in t:
            board = sec
            continue
        if abs(mine - theirs) > 9:
            continue
        low, item = t.lower(), None
        if f"({name} assists)" in t:
            three = "three point" in low
            item = ("דני עם הכדור, מוסר", "שלשה!" if three else "סל!", "אסיסט לשלשה" if three else "אסיסט ענק", "assist3" if three else "assist")
        elif t.startswith(f"{name} makes") and "free throw" not in low:
            if "dunk" in low:
                item = ("דני חודר, עולה", "ומטביע!", "דאנק!", "dunk")
            elif "three point" in low:
                item = ("דני עוצר, זורק", "שלשה!", "שלשה!", "three")
            elif board is not None and board - sec <= 3:
                item = ("דני קוטף ריבאונד בהתקפה", "ומחזיר פנימה!", "ריבאונד וסל", "putback")
            elif "layup" in low:
                item = ("דני שוב חודר", "ושוב בפנים!", "חדירה וסל", "layup")
            else:
                item = ("דני זורק", "בפנים!", "קליעה גדולה", "mid")
        elif f"({name} steals)" in t:
            item = ("דני שולח יד", "וחוטף!", "חטיפה!", "steal")
        elif t.startswith(name) and " blocks " in t:
            item = ("דני עולה", "וחוסם!", "חסימה!", "block")
        if item:
            pts = 0 if item[3] in ("steal", "block") else 3 if "three point" in low else 2
            out.append({"src": p, "sec": sec, "mine": mine, "theirs": theirs, "item": item,
                        "bug": {"a0": mine - pts, "b0": theirs, "a": mine, "b": theirs, "clock": sec,
                                "period": "הארכה" if last_p > 4 else "רבע 4"}})
    return out[-limit:]


def _overtime_tie(g: dict) -> int | None:
    """The tied score that sent the game to (the last) overtime, if the play-by-play shows it."""
    ps = [p for p in g.get("all_player_plays") or [] if p.get("period") == 5]
    m = re.fullmatch(r"(\d+)-(\d+)", str(ps[0].get("score"))) if ps else None
    return int(m[1]) if m and m[1] == m[2] else None


def _filter_news(game: dict) -> list[dict]:
    keys = [config.PLAYER_NAME.split()[-1].lower(), game["team"]["name"].split()[-1].lower(),
            game["opponent"]["name"].split()[-1].lower()]
    return [n for n in game.get("espn_news", [])
            if any(k in f'{n.get("headline", "")} {n.get("description", "")}'.lower() for k in keys)]


# ---------------------------------------------------------------- main
def write_short(facts: dict) -> dict:
    g = facts["game"]
    st = g["stats"]
    last = config.PLAYER_NAME.split()[-1]
    won = g["result"] == "W"
    p, r, a = st["points"], st["rebounds"], st["assists"]
    fgm, fga = map(int, st["fg"].split("/"))
    tpm, tpa = map(int, st["three"].split("/"))
    mins = int(float(st.get("minutes") or 0))
    me, opp = g["team"], g["opponent"]
    opp_he = TEAMS_HE.get(opp["abbr"], opp["name"])
    me_he = TEAMS_HE.get(me["abbr"], me["name"])
    when_utc = dt.datetime.fromisoformat(g["date_utc"].replace("Z", "+00:00"))
    day = WEEKDAYS[(when_utc - dt.timedelta(hours=5)).weekday()]
    where = f"בחוץ, אצל {opp_he}" if me["home_away"] == "away" else f"בבית, מול {opp_he}"
    angle = _angle(st, won)
    pm = str(st.get("plus_minus") or "").replace("+", "")
    pm_val = int(pm) if re.fullmatch(r"-?\d+", pm) else None
    periods = g.get("periods") or max([x.get("period") or 0 for x in g.get("all_player_plays", [])] or [4])
    score_vo = f"{num(me['score'])} מול {num(opp['score'])}"
    S = []
    ot = periods > 4
    clutch = clutch_plays(g)
    near = sum(v >= 10 for v in (p, r, a)) == 2 and min(p, r, a) in (8, 9)

    # 1. HOOK: the numbers, shouted
    if angle == "triple_double":
        S.append(_scene(f"טריפל דאבל! דני אבדיה! {PTS(p)}, {REB(r)}, {AST(a)}!", "טריפל דאבל", "hook",
                        f"{p}-{r}-{a}", beat="hook", play="dunk", energy=3))
    elif angle == "cold_but_won":
        S.append(_scene(f"{num(fgm)} מתוך {num(fga)}! ככה דני אבדיה זרק הלילה, ועדיין יצא עם הניצחון!",
                        f"{fgm}/{fga} מהשדה", "hook", f"{fgm}/{fga}", beat="hook", play="three", energy=3, miss=True))
    elif not won and p >= 15:
        S.append(_scene(f"{PTS(p)}! {REB(r)}! {AST(a)}! ודני אבדיה עדיין הולך הביתה בלי ניצחון!",
                        "ענק. ולא הספיק.", "hook", p, beat="hook", play="dunk", energy=3))
    elif p >= 20:
        S.append(_scene(f"{PTS(p)}! דני אבדיה פשוט השתולל הלילה, ול{opp_he} לא הייתה תשובה!",
                        f"{p} נקודות", "hook", p, beat="hook", play="dunk", energy=3))
    elif a >= r:
        S.append(_scene(f"{AST(a)}! דני אבדיה ניהל הלילה את כל ההצגה!", f"{a} אסיסטים", "hook", a, beat="hook",
                        play="assist", energy=3))
    else:
        S.append(_scene(f"{REB(r)}! דני אבדיה שלט הלילה על הצבע!", f"{r} ריבאונדים", "hook", r, beat="hook",
                        play="rebound", energy=3))

    # 2. CONTEXT
    S.append(_scene(f"תבינו: יום {day}, {me_he} {where}, ודני על הפרקט {MIN(mins)}!",
                    f"{mins} דקות על הפרקט", "scoreboard", camera="static", beat="context", play="arena", energy=2))

    # 3. SHOOTING
    ftm, fta = map(int, st["ft"].split("/"))
    fg_vo = f"{num(fgm)} מתוך {num(fga)} מהשדה"
    if fta >= 4 and ftm == fta:
        S.append(_scene(f"הוא קולע {fg_vo}!", f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}", beat="plant", play="layup", energy=2))
        S.append(_scene(f"ומקו העונשין? מושלם! {num(ftm)} מ{num(fta)}!", f"{ftm}/{fta} מהקו", "stat",
                        f"{ftm}/{fta}", beat="plant", play="ft", energy=2))
    elif tpm >= 3:
        S.append(_scene(f"מבחוץ הוא חם! {num(tpm)} מתוך {num(tpa)} לשלוש!", f"{tpm}/{tpa} לשלוש", "stat",
                        f"{tpm}/{tpa}", beat="plant", play="three", energy=3))
    elif angle != "cold_but_won":
        S.append(_scene(f"הוא קולע {fg_vo}, ולא מפסיק לתקוף!", f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}",
                        beat="plant", play="layup", energy=2))

    # 4. BOARDS and ASSISTS
    if r >= 5:
        S.append(_scene(f"כדור חוזר מהטבעת? שלו! {REB(r)}!", f"{r} ריבאונדים", "stat", r, beat="rival",
                        play="rebound", energy=3))
    if a >= 3:
        tail = " אסיסט אחד מטריפל דאבל!" if near and a == 9 else ""
        S.append(_scene(f"והוא גם מחלק! {AST(a)}!{tail}", f"{a} אסיסטים", "stat", a, beat="rival",
                        play="assist", energy=2))
    if st["steals"] + st["blocks"] >= 3:
        kind = "steal" if st["steals"] >= st["blocks"] else "block"
        steals, blocks = count(st["steals"], "חטיפות", True, "חטיפה"), count(st["blocks"], "חסימות", True, "חסימה")
        first, second = (steals, blocks) if kind == "steal" else (blocks, steals)
        n1, n2 = (st["steals"], st["blocks"]) if kind == "steal" else (st["blocks"], st["steals"])
        S.append(_scene(f"ובהגנה? {first}!", "סוגר את ההגנה", "stat", "", beat="rival", play=kind, energy=2))
        if n1 and n2:
            S.append(_scene(f"ועוד {second}! לא היום!", "לא היום!", "stat", "", beat="rival", play="block" if kind == "steal" else "steal", energy=3))

    # 5. DRAMA: overtime, then the real clutch plays in order (or the best plays of the night)
    if ot:
        S.append(_scene("והמשחק? הולך להארכה!", "הארכה!", "moment", beat="crisis", play="hero", energy=3))
        tie = _overtime_tie(g)
        if tie:
            S[-1]["bug"] = {"a0": tie, "b0": tie, "a": tie, "b": tie, "clock": None, "period": "תיקו"}
    if clutch:
        for i, c in enumerate(clutch):
            lead, bang, txt, play = c["item"]
            when_c = _time_call(c["sec"]) if i == 0 or clutch[i - 1]["sec"] - c["sec"] >= 4 else "ומיד אחר כך"
            if i:
                when_c = when_c.replace(" לסיום", "")
            S.append(_scene(f"{when_c}, {lead}... {bang} {_margin_call(c['mine'], c['theirs'])}", txt, "moment",
                            beat="turn", play="three" if play == "mid" else play,
                            energy=3, **({"dist": 4.6} if play == "mid" else {})))
            S[-1]["bug"], S[-1]["src"] = c["bug"], c["src"]
    else:
        used = 0
        for hp in g.get("highlight_plays", []):
            d = describe_play(hp, last)
            if d and used < 2 and d[1] not in {x["on_screen_text"] for x in S}:
                pl = {"דאנק": "dunk", "שלשה": "three", "חדירה": "layup", "חטיפה": "steal", "חסימה": "block", "קליעה": "three"}
                S.append(_scene(d[0].rstrip(".") + "!", d[1], "moment", beat="turn", energy=3,
                                play="assist3" if d[1] == "אסיסט לשלשה" else pl.get(d[1], "assist"),
                                **({"dist": 4.6} if d[1] == "קליעה" else {})))
                S[-1]["src"] = hp
                used += 1

    # 6. REVEAL: plus-minus + household comparison
    if pm_val is not None and pm_val >= 5:
        S.append(_scene(f"ותקשיבו לזה: כשדני היה על הפרקט, {me_he} הייתה בפלוס {num(pm_val)}!",
                        "כשדני על הפרקט", "stat", f"{pm_val:+d}", beat="reveal", play="cross", energy=2))
    comp = "tough_loss" if not won else "near_triple" if near else angle
    comp_vo, comp_txt = COMPARISONS[comp]
    S.append(_scene(comp_vo, comp_txt, "comparison", camera="pan_right", beat="reveal", energy=2,
                    **({"play": "hero"} if won else {"play": "three", "miss": True, "ang": -0.5})))

    # 7. PAYOFF + CTA
    if won:
        S.append(_scene(f"סיום! {score_vo}, ניצחון ל{me_he}! והלילה הזה? כולו של דני!", "ניצחון!", "scoreboard",
                        camera="static", beat="payoff", play="celebrate", energy=3))
    else:
        S.append(_scene(f"סיום! {num(opp['score'])} {num(me['score'])} ל{opp_he}. אבל ההופעה של הלילה? של דני!",
                        "ההופעה של הלילה", "scoreboard", camera="static", beat="payoff", play="dunk", replay=True, energy=3))
    S.append(_scene("תעשו מנוי, המשחק הבא כבר בדרך!", "המשחק הבא בדרך", "cta", camera="static", beat="cta",
                    play="celebrate" if won else "hero", energy=2))
    plays.assign(S, g, config.PLAYER_NAME)   # every scene shows a move from this very game
    for i, s in enumerate(S, 1):
        s["id"] = i

    # ---------------- metadata
    titles = {
        "cold_but_won": "הלילה שהזריקות של דני לא נכנסו",
        "triple_double": "הטריפל דאבל ששקט לכולם",
        "near_triple": "דני אבדיה היה קרוב לטריפל דאבל",
        "scoring": "הלילה שדני לא הפסיק לקלוע" if won else "דני עשה הכל, וזה לא הספיק",
        "playmaker": "המספר שדני הכריע בו את המשחק",
        "boards": "כל כדור שנפל נגמר אצל דני",
        "steady": "למה דני היה הכי חשוב על המגרש",
        "tough_loss": "המשחק הטוב של דני שאף אחד לא חגג",
    }
    title = titles[angle]
    opts = [title, f"{p}-{r}-{a}: דני אבדיה מול {opp_he}", f"מה באמת קרה לדני מול {opp_he}"]
    stat_line = (f"{p} נק' · {r} ריב' · {a} אס' · {st['steals']} חט' · {st['blocks']} חס' · "
                 f"{st['turnovers']} איב' · שדה {st['fg']} · שלוש {st['three']} · עונשין {st['ft']} · "
                 f"+/- {st.get('plus_minus')} · {mins} דק'")
    hashtags = ["#דניאבדיה", "#NBA", "#Shorts", f"#{me['name'].split()[-1]}", "#כדורסל", "#DeniAvdija"]
    desc = "\n".join([
        f"דני אבדיה {'בניצחון' if won else 'בהפסד'} של {me_he} מול {opp_he}, {me['score']}-{opp['score']}.",
        stat_line,
        "המקור: ESPN (בוקסקור רשמי).",
    ])
    tags = ["דני אבדיה", "Deni Avdija", "אבדיה", "NBA", "כדורסל", "NBA בעברית", me["name"], opp["name"],
            me_he, opp_he, "Avdija highlights", "Deni Avdija highlights", "ישראלי ב-NBA", "Israeli NBA player",
            "basketball", "Shorts", f"{me['abbr']} vs {opp['abbr']}"]
    short = {
        "schema_version": "1.0",
        "writer": "template",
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
    return short
