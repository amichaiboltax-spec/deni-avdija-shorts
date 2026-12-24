# Short JSON format (v1.0)

The pipeline reads and writes one JSON file per video (`short.json`). Any tool or person can hand-write
one and run `python check_deni_game.py --from-json my_short.json` to render and upload it.

Only `scenes[].voiceover` (or `script.full_text`) is required. Everything else has defaults.

```json
{
  "schema_version": "1.0",
  "title": "4-8 Hebrew words #Shorts",
  "title_options": ["...", "...", "..."],
  "reversal": "one line: who turned out to be right",
  "description": "Hebrew description for YouTube",
  "hashtags": ["#דניאבדיה", "#NBA", "#Shorts"],
  "tags": ["דני אבדיה", "Deni Avdija", "..."],
  "thumbnail_text": "2-4 words",
  "script": {"full_text": "all voice-over text", "word_count": 150},
  "game": {"team": {"abbr": "POR", "score": 118, "winner": true}, "opponent": {"abbr": "LAL", "score": 110}},
  "scenes": [
    {
      "id": 1,
      "start": 0.0, "end": 3.2,
      "beat": "hook",
      "voiceover": "the exact narration of this scene",
      "on_screen_text": "1-5 words shown big",
      "visual_type": "hook | scoreboard | stat | moment | quote | comparison | cta",
      "visual": "what is drawn",
      "big_number": "30",
      "play": "dunk | layup | three | ft | assist | assist3 | rebound | putback | block | steal | cross | hero | celebrate | arena",
      "energy": 3
    }
  ]
}
```

Accepted aliases: `narration`/`vo`/`text` for `voiceover`; `overlay`/`caption`/`text_on_screen` for
`on_screen_text`; `type` for `visual_type`; `shots`/`storyboard` for `scenes`; `youtube_title`,
`youtube_description`; tags as a list or a comma-separated string.
`play` is the 3D action (guessed from the text when missing) and `energy` (1-3) drives the crowd, the beat and the fallback voice.
The finish of the action is timed to the word that names it ("ומטביע!", "שלשה!", "בפנים!") or else to the last shouted word.
`start`/`end` are recomputed from the real voice-over length when rendering.
