#!/usr/bin/env bash
# Start StoryReel Studio on port 12000 (override with PORT=...).
set -e
cd "$(dirname "$0")"
PORT="${PORT:-12000}"
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
