#!/usr/bin/env bash
# Local alternative to GitHub Actions. Expects a venv in .venv and a .env file with ANTHROPIC_API_KEY.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && set -a && . ./.env && set +a
mkdir -p logs
.venv/bin/python check_deni_game.py "$@" >> "logs/$(date +%F).log" 2>&1
