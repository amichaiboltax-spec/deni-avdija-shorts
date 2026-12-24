# Blind review before every upload

Standing rule from the channel owner: **no video goes to YouTube until a blind critic has passed it.**
This covers the automatic daily videos of every player.

## How the daily flow works

1. 06:30 UTC the workflow builds each player's video **without uploading** (it always runs with `--no-upload`).
2. It puts a review copy in a **draft release** named `review-<player>-<run id>`
   (`short.mp4`, `short.json`, `research.json`, `short.md`, `thumbnail.jpg`). Drafts are visible only to the owner.
3. A daily Claude scheduled task (about 10:00 UTC) runs the review below.
4. A pass dispatches the workflow with `upload_run=<run id>` and `player=<player>`. That uploads the very same file,
   marks the game as done and deletes the draft release.
5. On a fail nothing is uploaded. The findings go to the owner's project, and the draft release stays for a fix.

## The review (done by the scheduled Claude session)

```bash
gh api "repos/amichaiboltax-spec/deni-avdija-shorts/releases?per_page=30" \
  --jq '.[] | select(.draft and (.tag_name|startswith("review-"))) | .tag_name'
gh release download <tag> -R amichaiboltax-spec/deni-avdija-shorts -D /tmp/<tag>
python tools/review_prep.py /tmp/<tag>          # -> /tmp/<tag>/review: sheets, moments, facts.md, script.md
```

Start a **new** critic agent for every video and every round (never reuse one, never tell it about earlier rounds,
never tell it how the video was made or what was fixed). Give it only the files in `review/` and this checklist.
It answers `PASS` or `FAIL` with each problem's time stamp and severity (significant / minor).

Checklist for the critic:
- **Motion, frame by frame:** stutters, jumps, sliding feet, limbs through bodies or the ball, frozen frames.
- **Hands at the release** of every shot: the ball leaves the correct hand, palm faces the rim, ball and hand meet.
- **The moves match the game:** each move shown is a play the player really made (facts.md), shot type and side right.
- **Facts:** every number said or written matches facts.md (points, rebounds, assists, score, opponent, overtime).
- **Text:** Hebrew reads right to left, nothing cut off or overlapping, no English left by mistake, no typos.
- **Script:** the player is called by his name in the profile (Avdija "דני", Wolf "וולף"); no claim the facts don't back.
- **Ending and pacing:** no black or empty frames, the last word lands, nothing runs past the voice.

A video **passes** only with no significant problem. Minor problems are listed for later fixes but do not block.

Upload after a pass:

```bash
gh api -X POST repos/amichaiboltax-spec/deni-avdija-shorts/actions/workflows/daily-deni-short.yml/dispatches \
  -f ref=main -f 'inputs[player]=<player>' -f 'inputs[upload_run]=<run id>'
```
