"""Free script writer: builds the Hebrew Short from ESPN data with rules and templates.

No API key and no cost. It follows the viral-explainer-shorts structure: a hook with an exact
number in the first seconds, "תבינו," for context, a doubt beat, the proof, a household
comparison, a punch line and a short call to action. Voice-over numbers are written as Hebrew
words (correct gender) so the TTS reads them naturally; on-screen text keeps digits.
"""
from __future__ import annotations

import datetime as dt
import re

import config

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
def _scene(vo, text="", kind="moment", big="", face="deadpan", camera="push_in", beat=""):
    return {"voiceover": vo.strip(), "on_screen_text": text, "visual_type": kind, "big_number": str(big),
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
    "cold_but_won": ("זה כמו טבח שהתנור שלו התקלקל באמצע הערב. הוא לא נעל את המסעדה, הוא פשוט הגיש סלט, ואף אחד לא יצא רעב.",
                     "תנור מקולקל, סלט מושלם"),
    "triple_double": ("זה כמו אדם שמגיע לעזור במעבר דירה, ובסוף גם סוחב, גם מרכיב את הארון, וגם מזמין פיצה לכולם.",
                      "סוחב, מרכיב, מזמין פיצה"),
    "near_triple": ("זה כמו אדם שמגיע לעזור במעבר דירה, ובסוף גם סוחב, גם מרכיב את הארון, וגם מזמין פיצה לכולם.",
                    "סוחב, מרכיב, מזמין פיצה"),
    "scoring": ("זה כמו מכונת קפה במשרד בבוקר. לוחצים, ויוצא עוד אחד, ועוד אחד, ואף אחד לא שואל איך.",
                "עוד אחד, ועוד אחד"),
    "playmaker": ("זה כמו נהג מונית שמכיר כל קיצור דרך. הוא לא צריך לנהוג הכי מהר, הוא צריך לדעת לאן כולם הולכים.",
                  "מכיר כל קיצור דרך"),
    "boards": ("זה כמו שואב אבק רובוטי. כל כדור שנופל על הרצפה, איכשהו נגמר אצלו.", "שואב אבק רובוטי"),
    "steady": ("זה כמו המפתחות שתמיד נמצאים באותו מקום. לא שמים לב אליהם, עד הרגע שצריך אותם.",
               "תמיד באותו מקום"),
    "tough_loss": ("זה כמו להביא את העוגה הכי טובה למסיבה שבוטלה. העוגה מצוינת, אבל אף אחד לא חוגג.",
                   "עוגה טובה, מסיבה מבוטלת"),
}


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

    # 1. HOOK (0-4 s)
    if angle == "cold_but_won":
        S.append(_scene(f"{num(fgm)} מתוך {num(fga)}. ככה דני אבדיה זרק לסל, ודווקא הוא זה שניצח את המשחק.",
                        f"{fgm} מתוך {fga}", "hook", f"{fgm}/{fga}", "shock", beat="hook"))
    elif angle == "triple_double":
        S.append(_scene(f"טריפל דאבל. דני אבדיה סיים עם {PTS(p)}, {REB(r)} ו{AST(a)}, ואף אחד לא דיבר על זה לפני המשחק.",
                        "טריפל דאבל", "hook", f"{p}-{r}-{a}", "shock", beat="hook"))
    elif angle == "scoring":
        S.append(_scene(f"{PTS(p)}. דני אבדיה פשוט לא הפסיק לקלוע, ו{opp_he} לא מצאה תשובה.",
                        f"{p} נקודות", "hook", p, "shock", beat="hook"))
    elif angle == "tough_loss":
        S.append(_scene(f"דני אבדיה נתן {PTS(p)} ו{REB(r)}, ובכל זאת הלילה הזה נגמר רע.",
                        f"{p} נקודות", "hook", p, "shock", beat="hook"))
    else:
        S.append(_scene(f"{AST(a) if a >= r else REB(r)}. זה המספר שהכריע את המשחק של דני אבדיה, ולא הנקודות.",
                        f"{a if a >= r else r} {'אסיסטים' if a >= r else 'ריבאונדים'}", "hook",
                        a if a >= r else r, "shock", beat="hook"))

    # 2. CONTEXT with "תבינו,"
    S.append(_scene(f"תבינו, יום {day} בלילה, {me_he} משחקת {where}, ודני על המגרש {MIN(mins)}.",
                    f"{me['abbr']} נגד {opp['abbr']}",
                    "scoreboard", camera="static", beat="context"))

    # 3. DOUBT
    if fga >= 8 and (st["fg_pct"] or 0) < 40:
        S.append(_scene(f"אבל הזריקות לא נכנסות. {num(fgm)} מתוך {num(fga)} מהשדה, {num(tpm)} מתוך {num(tpa)} לשלוש.",
                        "הזריקות לא נכנסות", "stat", f"{fgm}/{fga}", "angry", beat="mockery"))
        S.append(_scene("על הנייר, זה בדיוק הערב שבו מושיבים שחקן על הספסל.", "על הנייר: ספסל",
                        "quote", face="deadpan", camera="pull_out", beat="mockery"))
    elif st["turnovers"] >= 5:
        S.append(_scene(f"אבל הכדור בורח לו מהידיים, {num(st['turnovers'], False)} איבודים.",
                        f"{st['turnovers']} איבודים", "stat", st["turnovers"], "angry", beat="mockery"))
    else:
        S.append(_scene(f"והוא קולע {num(fgm)} מתוך {num(fga)} מהשדה, {num(tpm)} מתוך {num(tpa)} מחוץ לקשת.",
                        f"{fgm}/{fga} מהשדה", "stat", f"{fgm}/{fga}", "smirk", beat="plant"))

    # 4. PROOF: the stats that matter
    S.append(_scene(f"{'אבל הוא' if angle == 'cold_but_won' else 'והוא'} לא מפסיק לעבוד. {REB(r)}.",
                    f"{r} ריבאונדים", "stat", r, "deadpan", beat="rival"))
    S.append(_scene(f"ועוד {AST(a)} לחברים." if a > 1 else "ועוד אסיסט.", f"{a} אסיסטים", "stat", a, "smirk",
                    beat="rival"))
    if p and angle not in ("scoring", "cold_but_won", "tough_loss"):
        S.append(_scene(f"ובסוף גם {PTS(p)} על הלוח.", f"{p} נקודות", "stat", p, beat="rival"))

    # 5. MOMENTS from the play-by-play
    used = 0
    for play in g.get("highlight_plays", []):
        d = describe_play(play, last)
        if d and used < 2 and d[1] not in {x["on_screen_text"] for x in S}:
            S.append(_scene(d[0], d[1], "moment", face="smirk", beat="turn"))
            used += 1
    if periods > 4:
        S.append(_scene("והמשחק נגרר להארכה.", "הארכה", "moment", face="shock", beat="crisis"))

    # 6. REVEAL: plus-minus + household comparison
    if pm_val is not None:
        sign = "פלוס" if pm_val >= 0 else "מינוס"
        S.append(_scene(f"תבינו, כשדני היה על המגרש, {me_he} הייתה {sign} {num(abs(pm_val))}.",
                        f"{'+' if pm_val >= 0 else ''}{pm_val} כשהוא על המגרש", "stat", f"{pm_val:+d}", "smirk",
                        beat="reveal"))
    comp_vo, comp_txt = COMPARISONS[angle]
    S.append(_scene(comp_vo, comp_txt, "comparison", camera="pan_right", beat="reveal"))

    # 7. PAYOFF + CTA
    if won:
        S.append(_scene(f"ניצחון, {score_vo}. ומי שהסתכל רק על הזריקות, פספס את כל הסיפור."
                        if angle == "cold_but_won" else f"ניצחון, {score_vo}. ודני? הוא כבר חושב על הבא.",
                        f"{me['score']}-{opp['score']}", "scoreboard", camera="static", face="smirk", beat="payoff"))
    else:
        S.append(_scene(f"הפסד, {score_vo}. אבל דני הראה שהוא מוכן למשחק הבא.",
                        f"{me['score']}-{opp['score']}", "scoreboard", camera="static", beat="payoff"))
    S.append(_scene("תעשו מנוי, יש עוד משחק בקרוב.", "יש עוד משחק", "cta", face="smile", camera="static", beat="cta"))
    for i, s in enumerate(S, 1):
        s["id"] = i

    # ---------------- metadata
    titles = {
        "cold_but_won": "הלילה שהזריקות של דני לא נכנסו",
        "triple_double": "הטריפל דאבל ששקט לכולם",
        "near_triple": f"דני אבדיה היה קרוב לטריפל דאבל",
        "scoring": f"הלילה שדני לא הפסיק לקלוע",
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
        "reversal": COMPARISONS[angle][1],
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
