#!/usr/bin/env bash
# Local alternative to GitHub Actions. Builds only: upload after the review with --upload-built (docs/review.md).
# Expects a venv in .venv and an optional .env file (see .env.example).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && set -a && . ./.env && set +a
mkdir -p logs
status=0
for player in avdija wolf; do
  .venv/bin/python check_deni_game.py --player "$player" --no-upload "$@" >> "logs/$(date +%F).log" 2>&1 || status=1
done
exit $status
