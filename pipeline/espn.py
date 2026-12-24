"""Game lookup and box score from ESPN's public JSON endpoints (no key needed)."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Any

import requests

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
HEADERS = {"User-Agent": "Mozilla/5.0 (shorts-pipeline)"}
GAME_LENGTH = dt.timedelta(hours=2, minutes=40)  # tip-off -> final buzzer estimate


def _get(url: str, **params) -> dict[str, Any]:
    r = requests.get(url, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def _find_player(summary: dict, player_name: str) -> tuple[dict, dict, list[str]] | None:
    """Return (athlete_entry, team, labels) for the player in the box score."""
    target = _norm(player_name)
    last = target.split()[-1]
    for team_block in summary.get("boxscore", {}).get("players", []):
        for stat_group in team_block.get("statistics", []):
            labels = [l.upper() for l in stat_group.get("labels", [])]
            for a in stat_group.get("athletes", []):
                name = _norm(a.get("athlete", {}).get("displayName", ""))
                if name == target or (last in name and name.split()[0][:1] == target[:1]):
                    return a, team_block.get("team", {}), labels
    return None


def find_recent_game(player_name: str, lookback_hours: int = 24,
                     now: dt.datetime | None = None) -> dict | None:
    """Find a *finished* game in the last `lookback_hours` in which the player appeared."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(hours=lookback_hours)
    seen: set[str] = set()
    # ESPN groups games by US date; scanning UTC today/yesterday/day-before covers every timezone.
    for days_back in range(0, 3):
        day = (now - dt.timedelta(days=days_back)).strftime("%Y%m%d")
        for ev in _get(SCOREBOARD, dates=day).get("events", []):
            if ev["id"] in seen:
                continue
            seen.add(ev["id"])
            if not ev.get("status", {}).get("type", {}).get("completed"):
                continue
            tip = dt.datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
            if not (since <= tip + GAME_LENGTH <= now + dt.timedelta(hours=1)):
                continue
            summary = _get(SUMMARY, event=ev["id"])
            hit = _find_player(summary, player_name)
            if hit and not hit[0].get("didNotPlay"):
                return build_game(ev, summary, player_name)
    return None


def get_game(event_id: str, player_name: str) -> dict:
    summary = _get(SUMMARY, event=event_id)
    comp = summary["header"]["competitions"][0]
    ev = {"id": event_id, "date": comp.get("date"), "name": summary["header"].get("name", "")}
    return build_game(ev, summary, player_name)


def _stat_line(entry: dict, labels: list[str]) -> dict[str, Any]:
    raw = dict(zip(labels, entry.get("stats", [])))

    def split(key):  # "7-12" -> (7, 12)
        try:
            m, a = raw.get(key, "0-0").split("-")
            return int(m), int(a)
        except ValueError:
            return 0, 0

    def num(key):
        try:
            return int(str(raw.get(key, "0")).replace("+", ""))
        except ValueError:
            return 0

    fgm, fga = split("FG")
    tpm, tpa = split("3PT")
    ftm, fta = split("FT")
    pct = lambda m, a: round(100 * m / a, 1) if a else None
    return {
        "minutes": raw.get("MIN"), "points": num("PTS"), "rebounds": num("REB"),
        "assists": num("AST"), "steals": num("STL"), "blocks": num("BLK"),
        "turnovers": num("TO"), "fouls": num("PF"), "plus_minus": raw.get("+/-"),
        "fg": f"{fgm}/{fga}", "fg_pct": pct(fgm, fga),
        "three": f"{tpm}/{tpa}", "three_pct": pct(tpm, tpa),
        "ft": f"{ftm}/{fta}", "ft_pct": pct(ftm, fta),
        "starter": entry.get("starter"), "raw": raw,
    }


HIGHLIGHT_WORDS = ("dunk", "three point", "3-pt", "block", "steal", "alley", "and one", "layup", "assists")


def _player_plays(summary: dict, last_name: str) -> list[dict]:
    plays = []
    for p in summary.get("plays", []) or []:
        text = p.get("text", "")
        if last_name.lower() not in text.lower() or "enters the game" in text:
            continue
        spot = p.get("coordinate") or {}
        plays.append({
            "type": (p.get("type") or {}).get("text"), "x": spot.get("x"), "y": spot.get("y"),
            "period": p.get("period", {}).get("number"),
            "clock": p.get("clock", {}).get("displayValue"),
            "text": text,
            "scoring": p.get("scoringPlay", False),
            "score": f'{p.get("awayScore")}-{p.get("homeScore")}',
        })
    return plays


def _pick_highlights(plays: list[dict], n: int = 6) -> list[dict]:
    def score(p):
        t = p["text"].lower()
        s = sum(w in t for w in HIGHLIGHT_WORDS) * 2
        s += 3 if (p["period"] or 0) >= 4 else 0
        s += 1 if p["scoring"] else 0
        return s
    best = sorted(plays, key=score, reverse=True)[:n]
    return sorted(best, key=lambda p: ((p["period"] or 0), -_clock_secs(p["clock"])))


def _clock_secs(c: str | None) -> float:
    try:
        m, s = (c or "0:0").split(":")
        return int(m) * 60 + float(s)
    except ValueError:
        return 0.0


def build_game(ev: dict, summary: dict, player_name: str) -> dict:
    entry, team, labels = _find_player(summary, player_name)
    comp = summary["header"]["competitions"][0]
    teams = []
    for c in comp["competitors"]:
        teams.append({
            "name": c["team"].get("displayName"), "abbr": c["team"].get("abbreviation"),
            "color": c["team"].get("color"), "alternate_color": c["team"].get("alternateColor"),
            "home_away": c.get("homeAway"), "score": int(c.get("score") or 0),
            "winner": c.get("winner", False),
            "record": next((r.get("summary") for r in c.get("record", []) if r.get("type") in ("total", None)), None),
        })
    mine = next(t for t in teams if t["abbr"] == team.get("abbreviation"))
    opp = next(t for t in teams if t is not mine)
    plays = _player_plays(summary, player_name.split()[-1])
    news = [{"headline": a.get("headline"), "description": a.get("description"),
             "url": (a.get("links", {}).get("web", {}) or {}).get("href")}
            for a in (summary.get("news", {}) or {}).get("articles", [])[:6]]
    leaders = []
    for blk in summary.get("leaders", []) or []:
        for cat in blk.get("leaders", []):
            top = (cat.get("leaders") or [{}])[0]
            leaders.append({"team": blk.get("team", {}).get("abbreviation"), "category": cat.get("displayName"),
                            "player": top.get("athlete", {}).get("displayName"), "value": top.get("displayValue")})
    art = summary.get("article") or {}
    story = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", art.get("story") or "")).strip()
    periods = max([(p.get("period") or {}).get("number") or 0 for p in summary.get("plays") or []] or [4])
    return {
        "event_id": ev["id"],
        "periods": periods,
        "overtime": periods > 4,
        "recap": {"headline": art.get("headline"), "text": story[:6000]} if story else None,
        "date_utc": ev.get("date") or comp.get("date"),
        "name": ev.get("name") or summary["header"].get("name"),
        "season": summary["header"].get("season", {}),
        "player": player_name,
        "team": mine, "opponent": opp,
        "result": "W" if mine["winner"] else "L",
        "final_score": f'{mine["abbr"]} {mine["score"]} - {opp["score"]} {opp["abbr"]}',
        "stats": _stat_line(entry, labels),
        "highlight_plays": _pick_highlights(plays),
        "all_player_plays": plays[-120:],
        "game_leaders": leaders,
        "espn_news": news,
        "espn_url": f'https://www.espn.com/nba/game/_/gameId/{ev["id"]}',
    }
