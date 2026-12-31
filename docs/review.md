# Blind review before every upload

Standing rule from the channel owner: **no video goes to YouTube until a blind critic has passed it.**
This covers the automatic daily videos of every player.

## How the daily flow works

1. 06:30 UTC the workflow builds each player's video **without uploading** (it always runs with `--no-upload`).
2. It prepares the review material with `tools/review_prep.py` and pushes it to a branch `review/<player>-<run id>-<game id>`:
   contact sheets, dense frames around every scene, the cover, `facts.md`, `script.md`, `short_small.mp4`, `short.json`, `research.json`.
   A run after two games makes one branch per video. A lost review copy can be made again with `review_run=<run id>`.
   (Run artifacts live on a host the Claude session cannot reach; a branch can always be fetched.)
3. A daily Claude scheduled task (about 10:00 UTC) runs the review below.
4. A pass dispatches the workflow with `upload_run=<run id>` and `player=<player>`. That uploads the very same file,
   marks the game as done and deletes the review branch.
5. On a fail nothing is uploaded. The findings go to the owner's project, and the review branch stays for a fix.

## The review (done by the scheduled Claude session)

```bash
git ls-remote https://github.com/amichaiboltax-spec/deni-avdija-shorts.git 'refs/heads/review/*'
git clone -q --depth 1 -b review/<player>-<run id>-<game id> https://github.com/amichaiboltax-spec/deni-avdija-shorts.git /tmp/rv
```

Start a **new** critic agent for every video and every round (never reuse one, never tell it about earlier rounds,
never tell it how the video was made or what was fixed). Give it only the files in that folder and this checklist.
It answers `PASS` or `FAIL` with each problem's time stamp and severity (significant / minor).

Checklist for the critic:
- **Motion, frame by frame:** stutters, jumps, sliding feet, limbs through bodies or the ball, frozen frames.
- **Hands at the release** of every shot: the ball leaves the correct hand, palm faces the rim, ball and hand meet.
- **The moves match the game:** each move shown is a play the player really made (facts.md), shot type and side right.
- **Facts:** every number said or written matches facts.md (points, rebounds, assists, score, opponent, overtime).
- **Text:** Hebrew reads right to left, nothing cut off or overlapping, no English left by mistake, no typos.
- **Script:** no claim the facts don't back. Everything the viewer hears or reads is in English (owner's decision, 2026-12-31). Avdija is named "Deni fucking Avdija" every time, in voice and captions. That is intended, it's the channel owner's catchphrase, so don't flag it; flag a mention that lacks it. Wolf is "Danny Wolf" / "Wolf".
- **Ending and pacing:** no black or empty frames, the last word lands, nothing runs past the voice.

A video **passes** only with no significant problem. Minor problems are listed for later fixes but do not block.

Upload after a pass. Afterwards check that the run succeeded and that the game's `youtube_id` is in the state file;
if not, dispatch it again. A game whose review branch still exists is not built again unless `force` is set, so a failed
video needs a fix and a new build with `force=true` and its `game_id` (the review branch of the failed build can then be deleted).

```bash
gh api -X POST repos/amichaiboltax-spec/deni-avdija-shorts/actions/workflows/daily-deni-short.yml/dispatches \
  -f ref=main -f 'inputs[player]=<player>' -f 'inputs[upload_run]=<run id>' -f 'inputs[game_id]=<game id>'
```
