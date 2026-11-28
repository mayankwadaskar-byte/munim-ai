#!/usr/bin/env bash
# Start Munim AI at http://localhost:8000
# Claude mode: export ANTHROPIC_API_KEY=... first. Offline mode: MUNIM_OFFLINE=1 ./run.sh
set -e
cd "$(dirname "$0")"
[ -f data/seed/client.json ] || python3 data/generate_seed.py
exec python3 -m uvicorn app:app --app-dir backend --host 0.0.0.0 --port "${PORT:-8000}"
