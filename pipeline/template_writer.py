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
import zlib

import config
from pipeline import spoken_name, length, plays

TEAMS_HE = {
    "ATL": "אטלנטה", "BOS": "בוסטון", "BKN": "ברוקלין", "CHA": "שארלוט", "CHI": "שיקגו",
    "CLE": "קליבלנד", "DAL": "דאלאס", "DEN": "דנבר", "DET": "דטרויט", "GS": "גולדן סטייט",
    "HOU": "יוסטון", "IND": "אינדיאנה", "LAC": "הקליפרס", "LAL": "הלייקרס", "MEM": "ממפיס",
    "MIA": "מיאמי", "MIL": "מילווקי", "MIN": "מינסוטה", "NO": "ניו אורלינס", "NY": "הניקס",
    "OKC": "אוקלהומה סיטי", "ORL": "אורלנדו", "PHI": "פילדלפיה", "PHX": "פיניקס", "POR": "פורטלנד",
    "SAC": "סקרמנטו", "SA": "סן אנטוניו", "TOR": "טורונטו", "UTAH": "יוטה", "WSH": "וושינגטון",
}
ME, NICK = config.PLAYER_NAME_HE, config.PLAYER.nick_he   # full name for the first mention, short name after it


def to(team: str) -> str:
    """'to' + a team name: לבוסטון, but לניקס (the article is swallowed)."""
    return "ל" + (team[1:] if team in ("הניקס", "הלייקרס", "הקליפרס") else team)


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
        return f"{count(left, 'שניות', True, 'שנייה')} לסיום"
    return q


def _is_three(p: dict) -> bool:
    """ESPN writes some threes as '25-foot running jump shot', so the points decide."""
    return p.get("value") == 3 or "three point" in p["text"].lower()


def _feet(text: str) -> int:
    m = re.search(r"(\d+)-foot", text)
    return int(m[1]) if m else 0


def describe_play(p: dict, last: str) -> tuple[str, str] | None:
    """English ESPN play text -> (Hebrew voice line, on-screen words). None if not interesting."""
    t = p["text"]
    low = f"{p.get('type')} {t}".lower()   # ESPN often names the kind of shot only in the type
    when = _clock_phrase(p.get("period"), p.get("clock"))
    own = t.startswith(config.PLAYER_NAME)
    if f"({config.PLAYER_NAME} assists)" in t:
        if _is_three(p):
            return f"{when}, {NICK} מוצא חבר מחוץ לקשת, ושלשה.", "אסיסט לשלשה"
        if "dunk" in low:
            return f"{when}, מסירה של {NICK}, ודאנק של החבר.", "אסיסט לדאנק"
        return f"{when}, {NICK} מוסר, והחבר קולע.", "עוד אסיסט"
    if f"({config.PLAYER_NAME} steals)" in t:
        return f"{when}, {NICK} גונב את הכדור מהיריב.", "חטיפה"
    if t.startswith(config.PLAYER_NAME) and " blocks " in t:
        return f"{when}, {NICK} סוגר את הסל בחסימה.", "חסימה"
    if own and " makes " in t:
        if "dunk" in low:
            return f"{when}, {NICK} עף לטבעת ומטביע.", "דאנק"
        if _is_three(p):
            return f"{when}, {NICK} מרים מחוץ לקשת, ושלשה.", "שלשה"
        if "free throw" in t:
            return None
        if "layup" in low:
            return f"{when}, {NICK} חודר עד הסל ומניח.", "חדירה"
        if "hook" in low or "float" in low:
            return f"{when}, {NICK} זורק ביד אחת, וקולע.", "ביד אחת"
        return f"{when}, {NICK} קולע{'' if not _feet(t) else ' מחצי מרחק' if _feet(t) >= 10 else ' מקרוב'}.", "קליעה"
    return None


def hashtags_for(team: str) -> list[str]:
    """YouTube shows the first three above the title: the player in Hebrew, in English, and #NBA."""
    return [*config.PLAYER.hashtags, "#NBA", f"#{team.split()[-1]}", "#כדורסל", "#NBAבעברית", "#Shorts"]


def _plus_minus(st: dict) -> int:
    pm = str(st.get("plus_minus") or "").replace("+", "")
    return int(pm) if re.fullmatch(r"-?\d+", pm) else 0


def _angle(st: dict, won: bool) -> str:
    p, r, a = st["points"], st["rebounds"], st["assists"]
    tens = sum(v >= 10 for v in (p, r, a))
    fgm, fga = map(int, st["fg"].split("/"))
    cold = fga >= 10 and (st["fg_pct"] or 0) < 40
    if tens == 3:
        return "triple_double"
    if cold and won and p < 20 and tens < 2:
        return "cold_but_won"
    if p >= 25:
        return "scoring"
    if tens == 2 and min(p, r, a) >= 8:
        return "near_triple"
    if a >= 8:
        return "playmaker"
    if r >= 10:
        return "boards"
    if p < 15 and max(st["steals"], st["blocks"]) >= 3:
        return "defense"
    if not won and p < 20 and fga >= 10 and (st["fg_pct"] or 0) < 35:
        return "cold_loss"
    if p < 15 and r < 8 and a < 6:   # a role player's evening: said as it was, not sold as a great game
        if _plus_minus(st) >= 5:
            return "quiet_plus"
        if won:
            return "quiet_win"
        return "role_loss" if p >= 12 or (p >= 6 and fga >= 5 and (st["fg_pct"] or 0) >= 45) else "quiet_loss"
    return "steady" if won else "tough_loss"


# several per angle: the same kind of game comes back often, so the game id picks one
COMPARISONS = {
    "cold_but_won": [("זה כמו טבח שהתנור שלו התקלקל, והגיש סלט, ואף אחד לא יצא רעב!", "תנור מקולקל, סלט מושלם"),
                     ("זה כמו לשכוח את המטרייה, ולגלות שבכלל לא ירד גשם!", "בלי מטרייה, בלי גשם")],
    "triple_double": [("זה כמו חבר שבא לעזור במעבר דירה, וגם סוחב, גם מרכיב את הארון, וגם מזמין פיצה!", "סוחב, מרכיב, מזמין פיצה"),
                      ("זה כמו אולר. סכין, פותחן, מברג, והכל בכיס אחד!", "אולר על הפרקט")],
    "scoring": [("זה כמו מכונת קפה במשרד. לוחצים, ויוצא עוד אחד! ועוד אחד!", "עוד אחד! ועוד אחד!"),
                ("זה כמו פופקורן במיקרו. פופ! ועוד פופ! ואי אפשר לעצור את זה!", "פופקורן במיקרו")],
    "playmaker": [("זה כמו נהג מונית שמכיר כל קיצור דרך. הוא יודע לאן כולם הולכים!", "מכיר כל קיצור דרך"),
                  ("זה כמו סבתא בארוחת שישי. אף אחד לא נשאר בלי צלחת!", "סבתא בארוחת שישי")],
    "boards": [("זה כמו שואב אבק רובוטי. כל מה שנופל, נגמר אצלו!", "שואב אבק רובוטי"),
               ("זה כמו השכן שתופס כל חניה ברחוב. הגעת? היא כבר שלו!", "תופס כל חניה")],
    "steady": [("זה כמו המפתחות של הבית. לא שמים לב אליהם, עד הרגע שצריך אותם!", "כמו המפתחות של הבית"),
               ("זה כמו המזגן באוגוסט. עובד בשקט, וכולם נהנים!", "מזגן באוגוסט")],
    "defense": [("זה כמו שומר בכניסה למועדון. לא משנה מי אתה, היום לא נכנסים!", "היום לא נכנסים"),
                ("זה כמו אמא ליד עוגה לפני הארוחה. שלחת יד? שכחת מזה!", "שלחת יד? שכחת מזה")],
    "cold_loss": [("זה כמו שלט בלי בטריות. לוחצים, ולוחצים, ושום דבר לא קורה!", "שלט בלי בטריות"),
                  ("זה כמו לדחוף דלת שכתוב עליה למשוך. עוד פעם, ועוד פעם!", "דוחף, וכתוב למשוך")],
    "quiet_plus": [("זה כמו מלח באוכל. לא רואים אותו, אבל כשהוא חסר, כולם מרגישים!", "כמו מלח באוכל"),
                   ("זה כמו הבורג הקטן בארון. אף אחד לא רואה אותו, והכל עומד עליו!", "הבורג הקטן בארון")],
    "quiet_win": [("זה כמו להביא רק חומוס לעל האש. לא הרבה, אבל גם אתה חוגג!", "הביא חומוס, חוגג עם כולם"),
                  ("זה כמו לשבת מאחור בנסיעה. לא נהגת, אבל הגעת עם כולם!", "לא נהג, אבל הגיע")],
    "quiet_loss": [("זה כמו להגיע לים עם גלשן, ולגלות שאין גלים!", "גלשן יש, גלים אין"),
                   ("זה כמו אוטובוס שמאחר. עומדים, מחכים, והוא לא בא!", "מחכים לאוטובוס"),
                   ("זה כמו וויי פיי בחדר מדרגות. יש קליטה, אין קליטה!", "יש קליטה, אין קליטה")],
    "role_loss": [("זה כמו להכין סלט טעים, כשהבשר על האש כבר נשרף!", "הסלט טעים, הבשר נשרף"),
                  ("זה כמו רגל אחת יציבה, בשולחן שמתנדנד!", "רגל יציבה, שולחן מתנדנד")],
    "tough_loss": [("זה כמו להביא את העוגה הכי טובה, למסיבה שבוטלה!", "עוגה מושלמת, מסיבה מבוטלת"),
                   ("זה כמו לנקות את כל הבית, ואז מגיעים הנכדים!", "ניקה הכל, ואז באו הנכדים")],
}
COMPARISONS["near_triple"] = COMPARISONS["triple_double"]


def _pick(options: list, g: dict, salt: int = 0):
    """The same game always gets the same text, the next game usually another one."""
    return options[zlib.crc32(f"{g.get('event_id')}/{salt}".encode()) % len(options)]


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
    n = {1: "נקודה", 2: "שתיים"}.get(abs(d), num(abs(d)))
    return f"{'יתרון' if d > 0 else 'פיגור'} {n}!"


def clutch_plays(g: dict, limit: int = 4) -> list[dict]:
    """The player's own baskets, assists, steals and blocks in the last 100 seconds of a close game, in order."""
    plays = g.get("all_player_plays") or []
    last_p = g.get("periods") or max([p.get("period") or 0 for p in plays] or [0])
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
            three = _is_three(p)
            item = (f"{NICK} עם הכדור, מוסר", "שלשה!" if three else "סל!", "אסיסט לשלשה" if three else "אסיסט ענק", "assist3" if three else "assist")
        elif t.startswith(f"{name} makes") and "free throw" not in low:
            if "dunk" in low:
                item = (f"{NICK} חודר, עולה", "ומטביע!", "דאנק!", "dunk")
            elif _is_three(p):
                item = (f"{NICK} עוצר, זורק", "שלשה!", "שלשה!", "three")
            elif board is not None and board - sec <= 3:
                item = (f"{NICK} קוטף ריבאונד בהתקפה", "ומחזיר פנימה!", "ריבאונד וסל", "putback")
            elif "layup" in low:
                item = (f"{NICK} שוב חודר", "ושוב בפנים!", "חדירה וסל", "layup") if any(o["item"][3] in ("layup", "dunk") for o in out) else (f"{NICK} חודר", "בפנים!", "חדירה וסל", "layup")
            else:
                item = (f"{NICK} זורק", "בפנים!", "קליעה גדולה", "mid")
        elif f"({name} steals)" in t:
            item = (f"{NICK} שולח יד", "וחוטף!", "חטיפה!", "steal")
        elif t.startswith(name) and " blocks " in t:
            item = (f"{NICK} עולה", "וחוסם!", "חסימה!", "block")
        if item:
            pts = 0 if item[3] in ("steal", "block") else 3 if _is_three(p) else 2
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
    """The script for a video of length.TOTAL seconds: as many clutch plays as fit, then the best other lines."""
    for n in (4, 3, 2, 1):
        short = _write(facts, n)
        if length.spoken_time([s for s in short["scenes"] if not s.get("w")]) <= length.TOTAL - length.OUTRO + 2:   # these stay whatever the voice
            break
    return short


def _optional(sc: dict, weight: float, group: str = "") -> dict:
    """A line that may be left out when the time is short; the higher the weight, the later it goes."""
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
    opp_he = TEAMS_HE.get(opp["abbr"], opp["name"])
    me_he = TEAMS_HE.get(me["abbr"], me["name"])
    when_utc = dt.datetime.fromisoformat(g["date_utc"].replace("Z", "+00:00"))
    day = WEEKDAYS[(when_utc - dt.timedelta(hours=5)).weekday()]
    where = f"מול {opp_he}" if g.get("neutral_site") else f"בחוץ, אצל {opp_he}" if me["home_away"] == "away" else f"בבית, מול {opp_he}"
    angle = _angle(st, won)
    pm_val = _plus_minus(st)
    periods = g.get("periods") or max([x.get("period") or 0 for x in g.get("all_player_plays", [])] or [4])
    score_vo = f"{num(me['score'])} מול {num(opp['score'])}"
    S = []
    ot = periods > 4
    clutch = clutch_plays(g, max_clutch)
    near = sum(v >= 10 for v in (p, r, a)) == 2 and min(p, r, a) in (8, 9)

    # 1. HOOK: the numbers, shouted
    if angle == "triple_double":
        S.append(_scene(f"טריפל דאבל! {ME}! {PTS(p)}, {REB(r)}, {AST(a)}!", "טריפל דאבל", "hook",
                        f"{p}-{r}-{a}", beat="hook", play="dunk", energy=3))
    elif angle == "cold_but_won":
        S.append(_scene(f"{num(fgm)} מתוך {num(fga)}! ככה {ME} זרק הלילה, ועדיין יצא עם הניצחון!",
                        f"{fgm}/{fga} מהשדה", "hook", f"{fgm}/{fga}", beat="hook", play="three", energy=3, miss=True))
    elif angle == "cold_loss":
        S.append(_scene(f"{num(fgm)} מתוך {num(fga)}! הטבעת הייתה סגורה הלילה בפני {ME}!", f"{fgm}/{fga} מהשדה", "hook", f"{fgm}/{fga}",
                        beat="hook", play="three", energy=3, miss=True))
    elif not won and p >= 15:
        S.append(_scene(f"{' '.join([PTS(p) + '!'] + [REB(r) + '!'] * (r >= 3) + [AST(a) + '!'] * (a >= 3))} ו{ME} עדיין הולך הביתה בלי ניצחון!",
                        "ענק. ולא הספיק." if p >= 20 else "לא הספיק", "hook", p, beat="hook", play="dunk", energy=3))
    elif p >= 20:
        S.append(_scene(f"{PTS(p)}! {ME} פשוט השתולל הלילה, ו{to(opp_he)} לא הייתה תשובה!",
                        f"{p} נקודות", "hook", p, beat="hook", play="dunk", energy=3))
    elif angle == "defense":
        kind = "block" if st["blocks"] >= st["steals"] else "steal"
        what = count(st["blocks"], "חסימות", True, "חסימה") if kind == "block" else count(st["steals"], "חטיפות", True, "חטיפה")
        S.append(_scene(f"{what}! {ME} עשה הלילה את העבודה בהגנה!", what, "hook", st["blocks"] if kind == "block" else st["steals"],
                        beat="hook", play=kind, energy=3))
    elif angle == "quiet_plus":
        S.append(_scene(f"פלוס {num(pm_val)}! זה מה שקרה ל{me_he} כש{ME} היה על הפרקט!", f"{pm_val:+d} על הפרקט", "hook", f"{pm_val:+d}",
                        beat="hook", play="assist", energy=3))
    elif angle == "quiet_win":
        S.append(_scene(f"{me_he} מנצחת! {ME}? ערב שקט, עם {PTS(p) if p else 'אפס נקודות'}!", "ניצחון בערב שקט", "hook", p,
                        beat="hook", play="layup" if fgm else "rebound" if r else "cross", energy=3))
    elif angle == "role_loss":
        S.append(_scene(f"{PTS(p)} ל{ME}, {num(fgm)} מתוך {num(fga)} מהשדה! ו{me_he}? מפסידה!", f"{p} נקודות", "hook", p,
                        beat="hook", play="layup", energy=3))
    elif angle == "quiet_loss":
        S.append(_scene(f"{'רק ' + PTS(p) if p else 'אפס נקודות'}! לילה לא פשוט ל{ME}, וגם ל{me_he}!", "לילה לא פשוט", "hook", p,
                        beat="hook", energy=3, **({"play": "three", "miss": True} if fga > fgm else {"play": "layup" if fgm else "rebound" if r else "cross"})))
    elif p >= 15:
        S.append(_scene(f"{PTS(p)}! {ME} קולע, ו{me_he} מנצחת!", f"{p} נקודות", "hook", p, beat="hook", play="dunk", energy=3))
    elif a >= 6 and a >= r - 2:
        S.append(_scene(f"{AST(a)}! {ME} {'ניהל הלילה את כל ההצגה' if a >= 8 else 'מצא הלילה את החברים'}!", f"{a} אסיסטים", "hook", a, beat="hook",
                        play="assist", energy=3))
    else:
        S.append(_scene(f"{REB(r)}! {ME} שלט הלילה על הצבע!", f"{r} ריבאונדים", "hook", r, beat="hook",
                        play="rebound", energy=3))

    # 2. CONTEXT
    S.append(_scene(f"תבינו: יום {day}, {me_he} {where}, {NICK} על הפרקט {MIN(mins)}!",
                    f"{mins} דקות על הפרקט", "scoreboard", camera="static", beat="context", play="arena", energy=2))

    if st.get("starter") is not None:
        S.append(_optional(_scene(f"{NICK} {'פתח בחמישייה' if st['starter'] else 'עלה מהספסל'}!", "בחמישייה" if st["starter"] else "מהספסל", "moment",
                                  beat="context", play="cross", energy=2), 1))

    # 3. SHOOTING
    ftm, fta = map(int, st["ft"].split("/"))
    mark = len(S)
    fg_vo = f"{num(fgm)} מתוך {num(fga)} מהשדה"
    if fta >= 4 and ftm == fta:
        S.append(_scene(f"הוא קולע {fg_vo}!", f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}", beat="plant", play="layup", energy=2))
        S.append(_scene(f"ומקו העונשין? מושלם! {num(ftm)} מ{num(fta)}!", f"{ftm}/{fta} מהקו", "stat",
                        f"{ftm}/{fta}", beat="plant", play="ft", energy=2))
    elif fga < 4 or angle == "role_loss":
        pass   # one or two shots are not a story, and there the hook has said it
    elif tpm >= 3 and tpm / tpa >= .4:
        S.append(_scene(f"מבחוץ הוא חם! {num(tpm)} מתוך {num(tpa)} לשלוש!", f"{tpm}/{tpa} לשלוש", "stat",
                        f"{tpm}/{tpa}", beat="plant", play="three", energy=3))
    elif (st["fg_pct"] or 0) < 35 and not angle.startswith("cold"):
        S.append(_scene(f"הזריקות? לא נפלו לו! {fg_vo}!", f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}", beat="plant", play="three",
                        energy=2, miss=True))
    elif not angle.startswith("cold"):
        S.append(_scene(f"הוא קולע {fg_vo}{', ולא מפסיק לתקוף' if fga >= 10 else ''}!", f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}",
                        beat="plant", play="layup", energy=2))

    said = " ".join(x["voiceover"] for x in S)
    if tpa >= 3 and "לשלוש" not in said:
        S.append(_optional(_scene(f"בזריקות לשלוש? {'רק ' if tpm * 3 <= tpa else ''}{num(tpm)} מתוך {num(tpa)}!", f"{tpm}/{tpa} לשלוש", "stat", f"{tpm}/{tpa}", beat="plant",
                                  play="three", energy=2, **({} if tpm * 2 >= tpa else {"miss": True})), 2.5))
    if fta >= 2 and "העונשין" not in said:
        S.append(_optional(_scene(f"ומקו העונשין? {num(ftm)} מתוך {num(fta)}!", f"{ftm}/{fta} מהקו", "stat", f"{ftm}/{fta}", beat="plant",
                                  play="ft", energy=2), 2))
    S[mark:] = [x if x.get("w") else _optional(x, 4) for x in S[mark:]]

    # 4. BOARDS and ASSISTS
    mark = len(S)
    if r >= 5:
        double = " דאבל דאבל!" if r >= 10 and sum(v >= 10 for v in (p, r, a)) == 2 else ""
        S.append(_scene(f"{_pick(['כדור חוזר מהטבעת? שלו!', 'מי לוקח את הכדור מתחת לסל? הוא!', 'הכדור קופץ מהטבעת? הוא כבר שם!'], g)} {REB(r)}!{double}", f"{r} ריבאונדים", "stat", r, beat="rival",
                        play="rebound", energy=3))
    if a >= 3:
        tail = " אסיסט אחד מטריפל דאבל!" if near and a == 9 else ""
        S.append(_scene(f"{_pick(['והוא גם מחלק!', 'וגם החברים נהנים!', 'רוצים מסירות? קיבלתם!'], g, 1)} {AST(a)}!{tail}", f"{a} אסיסטים", "stat", a, beat="rival",
                        play="assist", energy=2))
    if st["steals"] + st["blocks"] >= 3 and angle != "defense":
        kind = "steal" if st["steals"] >= st["blocks"] else "block"
        steals, blocks = count(st["steals"], "חטיפות", True, "חטיפה"), count(st["blocks"], "חסימות", True, "חסימה")
        first, second = (steals, blocks) if kind == "steal" else (blocks, steals)
        n1, n2 = (st["steals"], st["blocks"]) if kind == "steal" else (st["blocks"], st["steals"])
        S.append(_scene(f"ובהגנה? {first}!", "נועל את ההגנה", "stat", "", beat="rival", play=kind, energy=2))
        if n1 and n2:
            S.append(_scene(f"ועוד {second}! לא היום!", "לא היום!", "stat", "", beat="rival", play="block" if kind == "steal" else "steal", energy=3))
    S[mark:] = [_optional(x, 3, "defense") if x["play"] in ("steal", "block") else _optional(x, 12 if angle == {"rebound": "boards", "assist": "playmaker"}.get(x["play"]) else 5)
                for x in S[mark:]]   # the number the title is about always stays
    told = S[0]["voiceover"]   # the opening of a big night lists them already
    small = [x for x in ((REB(r), "ריבאונדים", r, 5), (AST(a), "אסיסטים", a, 3)) if 0 < x[2] < x[3] and x[0] not in told]
    few = [x[0] for x in small]
    if few:   # small numbers, but they are his
        few_txt = " + ".join(f"{n} {w}" if n > 1 else f"{w[:-2]} אחד" for _, w, n, _ in small)
        S.append(_optional(_scene(f"וגם {' ו'.join(few)} {'הוא מוסיף בדרך' if p else 'יש לו הערב'}!", few_txt, "stat", beat="rival", play="rebound" if small[0][1] == "ריבאונדים" else "assist", energy=2), 3))

    # the story of the game itself, from the score by quarters ("per": its place between the plays)
    mark = len(S)
    if (st.get("fouls") or 0) >= 5:
        S.append(_optional(_scene("וחמש עבירות! עוד אחת, והוא בחוץ!" if st["fouls"] == 5 else "ושש עבירות! הוא סיים את המשחק על הספסל!",
                                  f"{st['fouls']} עבירות", "stat", st["fouls"], beat="rival", play="cross", energy=2), 2.5))
        S[-1]["per"] = 3.9
    q1, q2 = me.get("quarters") or [], opp.get("quarters") or []
    if len(q1) == len(q2) >= 4 and sum(q1) == me["score"] and sum(q2) == opp["score"]:
        k = max(range(4), key=lambda i: abs(q1[i] - q2[i]))
        hi, lo, team = (q1[k], q2[k], me_he) if q1[k] > q2[k] else (q2[k], q1[k], opp_he)
        if hi - lo >= 6:
            lead, now = sum(q1[:k]) - sum(q2[:k]), sum(q1[:k + 1]) - sum(q2[:k + 1])
            which = QUARTERS[k + 1].split()[1]
            intro = f"{me_he if lead > 0 else opp_he} הובילה, ואז הכול התהפך! {QUARTERS[k + 1]} לבד," if lead * now < 0 else f"הרבע הכי חד-צדדי? {which}!"
            S.append(_optional(_scene(f"{intro} {num(hi)}, {num(lo)} {to(team)}!", f"רק הרבע {which}", "stat", f"{hi}-{lo}",
                                      beat="rival", play="cross", energy=2), 4))
            S[-1]["per"] = k + 1.5
        h1, h2 = sum(q1[:2]), sum(q2[:2])
        S.append(_optional(_scene("ובמחצית? " + (f"שוויון, {num(h1)} {num(h2)}!" if h1 == h2 else f"{num(max(h1, h2))}, {num(min(h1, h2))} {to(me_he if h1 > h2 else opp_he)}!"),
                                  "במחצית", "stat", f"{max(h1, h2)}-{min(h1, h2)}", beat="rival", play="hero", energy=2), 2))
        S[-1]["per"] = 2.6
        h1, h2 = sum(q1[:3]), sum(q2[:3])
        S.append(_optional(_scene("ולפני הרבע האחרון? " + (f"שוויון, {num(h1)} {num(h2)}!" if h1 == h2 else f"{num(max(h1, h2))}, {num(min(h1, h2))} {to(me_he if h1 > h2 else opp_he)}!"),
                                  "אחרי שלושה רבעים", "stat", f"{max(h1, h2)}-{min(h1, h2)}", beat="rival", play="hero", energy=2), .6))
        S[-1]["per"] = 3.6

    # 5. DRAMA: overtime, then the real clutch plays in order (or the best plays of the night)
    def overtime():
        S.append(_scene("והמשחק? הולך להארכה!", "הארכה!", "moment", beat="crisis", play="hero", energy=3))
        tie = _overtime_tie(g)
        if tie:
            S[-1]["bug"] = {"a0": tie, "b0": tie, "a": tie, "b": tie, "clock": None, "period": "תיקו"}

    def other_plays(allowed) -> None:
        """More plays of the night, in order; the first two different ones matter most."""
        kinds = []
        for hp in g.get("highlight_plays", []):
            d = describe_play(hp, last) if allowed(hp) else None
            if not d or kinds.count(d[1]) >= 2:
                continue
            new = d[1] not in kinds and d[1] not in {x["on_screen_text"] for x in S}
            pl = {"דאנק": "dunk", "שלשה": "three", "חדירה": "layup", "חטיפה": "steal", "חסימה": "block", "קליעה": "three", "ביד אחת": "layup"}
            S.append(_optional(_scene(d[0].rstrip(".") + "!", d[1], "moment", beat="turn", energy=3,
                                      play="assist3" if d[1] == "אסיסט לשלשה" else pl.get(d[1], "assist"),
                                      **({"dist": 4.6} if d[1] == "קליעה" else {})), 6 if new and len(set(kinds)) < 2 else 3.6))   # his own plays before the story of the teams
            S[-1]["per"], S[-1]["src"], S[-1]["when"] = hp.get("period") or 0, hp, _clock_phrase(hp.get("period"), hp.get("clock"))
            kinds.append(d[1])
        boards = [q for q in g.get("all_player_plays") or [] if q["text"].startswith(config.PLAYER_NAME) and "rebound" in q["text"] and allowed(q)]
        told_in = {x.get("per") for x in S[mark:]}
        for q in list({q.get("period") or 0: q for q in boards if (q.get("period") or 0) not in told_in}.values())[-2:]:   # for a quiet night
            q_when, off = _clock_phrase(q.get("period"), q.get("clock")), "offensive" in q["text"]
            S.append(_optional(_scene(f"{q_when}, {NICK} {'לוקח ריבאונד בהתקפה' if off else 'סוגר את הריבאונד בהגנה'}!", "ריבאונד", "moment", beat="turn",
                                      play="rebound", energy=2), 1.2))
            S[-1]["per"], S[-1]["src"], S[-1]["when"] = q.get("period") or 0, q, q_when
        S[mark:] = sorted(S[mark:], key=lambda x: x["per"])

    if clutch:
        other_plays(lambda hp: (hp.get("period") or 0) < periods and hp["text"] not in {c["src"]["text"] for c in clutch})
        if ot:
            overtime()
        for i, c in enumerate(clutch):
            lead, bang, txt, play = c["item"]
            when_c = _time_call(c["sec"]) if i == 0 or clutch[i - 1]["sec"] - c["sec"] >= 4 else "ומיד אחר כך"
            if i and "שניות" in when_c:
                when_c = when_c.replace(" לסיום", "")
            S.append(_scene(f"{when_c}, {lead}... {bang} {_margin_call(c['mine'], c['theirs'])}", txt, "moment",
                            beat="turn", play="three" if play == "mid" else play,
                            energy=3, **({"dist": 4.6} if play == "mid" else {})))
            S[-1]["bug"], S[-1]["src"] = c["bug"], c["src"]
    else:
        other_plays(lambda hp: True)
        if ot:   # it goes between the plays before it and the plays in it
            k = next((i for i, x in enumerate(S) if i >= mark and (x.get("src") or {}).get("period", 0) > 4), len(S))
            overtime()
            S.insert(k, S.pop())

    # 6. REVEAL: plus-minus + household comparison
    if pm_val >= 5 and angle != "quiet_plus":   # there it already opened the video
        S.append(_optional(_scene(f"{_pick(['ותקשיבו לזה:', 'ועכשיו שימו לב:', 'ויש עוד מספר:'], g, 2)} כש{NICK} היה על הפרקט, {me_he} הייתה בפלוס {num(pm_val)}!",
                        f"כש{NICK} על הפרקט", "stat", f"{pm_val:+d}", beat="reveal", play="cross", energy=2), 4))
    comp = angle if angle in ("defense", "cold_loss", "role_loss") or angle.startswith("quiet") else "tough_loss" if not won else "near_triple" if near else angle
    comp_vo, comp_txt = _pick(COMPARISONS[comp], g)
    comp_vo = re.sub(r"^זה כמו", f"הערב של {NICK}? כמו", comp_vo)   # what is being compared
    S.append(_scene(comp_vo, comp_txt, "comparison", camera="pan_right", beat="reveal", energy=2,
                    **({"play": "hero"} if won or angle in ("defense", "role_loss") else {"play": "three", "miss": True, "ang": -0.5})))

    # 7. PAYOFF + CTA. "His night" is only said when the numbers carry it
    tops = [int(x["value"]) for x in g.get("game_leaders") or [] if x.get("category") == "Points" and str(x.get("value")).isdigit()]
    led = p >= 20 and bool(tops) and p >= max(tops)
    big = (led or sum(v >= 10 for v in (p, r, a)) == 3) and (won or opp["score"] - me["score"] < 15)
    if won:
        end = f"והלילה הזה? כולו של {NICK}!" if big else "וגם ערב שקט נגמר בחיוך!" if angle == "quiet_win" else f"ולילה ענק של {NICK}!" if p >= 20 else f"וגם ל{NICK} יש חלק בזה!"
        S.append(_scene(f"סיום! {score_vo}, ניצחון {to(me_he)}! {end}", "ניצחון!", "scoreboard",
                        camera="static", beat="payoff", play="celebrate", energy=3))
    else:
        end, txt = (f"אבל ההופעה של הלילה? של {NICK}!", "ההופעה של הלילה") if big else (f"לילה גדול של {NICK}, והפעם זה לא הספיק!" if p >= 20 else "הפעם זה לא הספיק!", "לא הספיק")
        S.append(_scene(f"סיום! {num(opp['score'])}, {num(me['score'])} {to(opp_he)}. {end}", txt, "scoreboard", camera="static",
                        beat="payoff", energy=3, **({"play": "dunk", "replay": True} if big else {"play": "hero"})))
    rec = re.fullmatch(r"(\d+)-(\d+)", me.get("record") or "")
    if rec:
        S.append(_optional(_scene(f"{me_he} עומדת עכשיו על {count(int(rec[1]), 'ניצחונות', False, 'ניצחון')} ו{count(int(rec[2]), 'הפסדים', False, 'הפסד')}!",
                                  f"המאזן של {me_he}", "stat", f"{rec[1]}-{rec[2]}", beat="payoff", play="hero", energy=2), 1))
    S.append(_optional(_scene(f"ואיזה ציון אתם נותנים ל{NICK}? תכתבו בתגובות!", "איזה ציון הוא מקבל?", "moment", beat="cta", energy=2,
                              **({"play": "layup", "replay": True} if fgm else {"play": "hero"})), 3))
    S.append(_scene("תעשו מנוי, המשחק הבא כבר בדרך!", "המשחק הבא בדרך", "cta", camera="static", beat="cta",
                    play="celebrate" if won else "hero", energy=2))
    spoken_name.scenes(S)   # before choosing lines, so the longer name is counted in the 45 seconds
    S = length.choose(S)
    for x, y in zip(S, S[1:]):   # not the same opening twice in a row
        if y.get("when") in QUARTERS.values() and x.get("when") == y["when"]:
            y["voiceover"] = y["voiceover"].replace(y["when"], "ובאותו רבע" if "ברבע" in x["voiceover"] else "ושוב, באותו רבע", 1)
            x["grp"] = y["grp"] = y["when"]   # the second line makes no sense without the first
    for x in S:
        x.pop("when", None), x.pop("per", None)
    plays.assign(S, g, config.PLAYER_NAME)   # every scene shows a move from this very game
    for i, s in enumerate(S, 1):
        s["id"] = i

    # ---------------- metadata
    titles = {
        "cold_but_won": [f"הלילה שהזריקות של {ME} לא נכנסו", f"{ME} החטיא, ו{me_he} ניצחה"],
        "triple_double": [f"טריפל דאבל של {ME} מול {opp_he}", f"{ME} עשה הכל מול {opp_he}"],
        "near_triple": [f"{ME} היה קרוב לטריפל דאבל", f"כמעט טריפל דאבל ל{ME} מול {opp_he}"],
        "scoring": [f"הלילה ש{ME} לא הפסיק לקלוע", f"{to(opp_he)} לא הייתה תשובה ל{ME}"] if won
                   else [f"{ME} עשה הכל, וזה לא הספיק", f"הלילה הגדול של {ME} נגמר בהפסד"],
        "playmaker": [f"המסירות של {ME} מול {opp_he}", f"הלילה ש{ME} האכיל את כולם"],
        "boards": [f"כל כדור שנפל נגמר אצל {ME}", f"{ME} שלט מתחת לסל מול {opp_he}"],
        "steady": [f"כמה {ME} באמת עזר ל{me_he} לנצח", f"הערב של {ME} מול {opp_he}"],
        "defense": [f"הלילה ש{ME} נעל את ההגנה", f"ההגנה של {ME} מול {opp_he}"],
        "cold_loss": [f"הלילה שהטבעת נסגרה בפני {ME}", f"מה קרה לזריקה של {ME} מול {opp_he}"],
        "quiet_plus": [f"המספר של {ME} שפחות מדברים עליו", f"מה {ME} עשה בשקט מול {opp_he}"],
        "quiet_win": [f"ערב שקט של {ME}, וניצחון", f"{me_he} ניצחה, ומה עם {ME}?"],
        "quiet_loss": [f"מה קרה ל{ME} מול {opp_he}?", f"הערב הקשה של {ME} מול {opp_he}", f"למה זה לא הלך ל{ME} הלילה"],
        "role_loss": [f"{ME} קלע, ו{me_he} הפסידה", f"{ME} קלע {p} מול {opp_he}, וזה לא הספיק"],
        "tough_loss": [f"המשחק של {ME} שאף אחד לא חגג", f"הערב של {ME} מול {opp_he} נגמר בהפסד"],
    }
    title = _pick(titles[angle], g, 1)
    opts = [title, f"{p}-{r}-{a}: {ME} מול {opp_he}", f"מה באמת קרה ל{ME} מול {opp_he}"]
    some = lambda n, text: [text] if n else []
    stat_line = ", ".join([f"{p} נקודות", *some(r, f"{r} ריבאונדים"), *some(a, f"{a} אסיסטים"), *some(st["steals"], f"{st['steals']} חטיפות"),
                           *some(st["blocks"], f"{st['blocks']} חסימות"), *some(fga, f"{fgm} מ-{fga} מהשדה"), *some(tpa, f"{tpm} מ-{tpa} לשלוש"),
                           *some(fta, f"{ftm} מ-{fta} מהקו"), f"{mins} דקות"]) + "."
    for many, one in (("נקודות", "נקודה אחת"), ("ריבאונדים", "ריבאונד אחד"), ("אסיסטים", "אסיסט אחד"), ("חטיפות", "חטיפה אחת"), ("חסימות", "חסימה אחת")):
        stat_line = re.sub(rf"(?<!\d)1 {many}", one, stat_line)
    hashtags = hashtags_for(me["name"])
    desc = "\n".join([
        f"{ME} {'בניצחון' if won else 'בהפסד'} של {me_he} מול {opp_he}, {max(me['score'], opp['score'])}-{min(me['score'], opp['score'])}.",
        stat_line,
        "המקור: ESPN (בוקסקור רשמי).",
    ])
    tags = [*config.PLAYER.tags[:3], "NBA", "כדורסל", "NBA בעברית", me["name"], opp["name"], me_he, opp_he, *config.PLAYER.tags[3:],
            "ישראלי ב-NBA", "Israeli NBA player", "basketball", "Shorts", f"{me['abbr']} vs {opp['abbr']}"]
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
