"""The players the channel covers. Everything that is different between them lives here.

The active player is chosen with the PLAYER environment variable (or `check_deni_game.py --player`), one process per player.
To add a player: add a profile here and his key to the matrix in .github/workflows/daily-deni-short.yml.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Player:
    key: str
    name: str                 # exactly as ESPN writes it
    name_he: str
    nick_he: str              # what the script calls him after the first mention
    espn_id: str
    jersey: str
    state_file: str           # which games already have a video
    say: dict = field(default_factory=dict)    # plain word -> vocalised word, only for the voice (captions stay plain)
    look: dict = field(default_factory=dict)   # 3D model in engine/assets and its colours
    spoken_name: str = ""     # if set, every time the narration names him it says this (owner's request), captions too
    nick_en: str = ""         # English: what the script calls him after the first mention
    spoken_name_en: str = ""  # English version of spoken_name
    tags_en: tuple = ()
    hashtags: tuple = ()
    tags: tuple = ()

    @property
    def first_he(self) -> str:
        return self.name_he.split()[0]


PLAYERS = {p.key: p for p in (
    Player(
        key="avdija", name="Deni Avdija", name_he="דני אבדיה", nick_he="דני", espn_id="4683021", jersey="8",
        state_file="processed_games.json", say={"דני": "דֶנִי"}, look={"model": "hero"},
        spoken_name="דני פאקינג אבדיה",   # the channel owner's catchphrase, in voice and captions only
        nick_en="Deni", spoken_name_en="Deni fucking Avdija",
        tags_en=("Avdija", "Deni Avdija highlights", "Avdija highlights", "Portland Trail Blazers", "Blazers"),
        hashtags=("#דניאבדיה", "#DeniAvdija"),
        tags=("דני אבדיה", "Deni Avdija", "אבדיה", "Avdija highlights", "Deni Avdija highlights"),
    ),
    # he is a Danny too, so the script calls him by his last name and nobody mixes up the two
    Player(
        key="wolf", name="Danny Wolf", name_he="דני וולף", nick_he="וולף", espn_id="5107173", jersey="2",
        state_file="processed_games_wolf.json", say={"דני": "דָני"}, look={"model": "wolf", "chant": "chant_wolf"},
        nick_en="Wolf", tags_en=("Wolf", "Danny Wolf highlights", "Danny Wolf Nets", "Brooklyn Nets", "Nets"),
        hashtags=("#דניוולף", "#DannyWolf"),
        tags=("דני וולף", "Danny Wolf", "וולף", "Danny Wolf highlights", "Danny Wolf Nets"),
    ),
)}


def get(key: str) -> Player:
    try:
        return PLAYERS[key.strip().lower()]
    except KeyError:
        raise SystemExit(f"Unknown player {key!r}. Choose one of: {', '.join(PLAYERS)}") from None
