#!/usr/bin/env bash
# Start StoryReel Studio on port 12000 (override with PORT=...).
# Bootstraps a local .venv and ffmpeg so the app survives a rebuilt container.
set -e
cd "$(dirname "$0")"
PORT="${PORT:-12000}"

if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi

if [ ! -x .venv/bin/python ]; then
  echo "· membuat virtualenv .venv"
  python3 -m venv .venv
fi
if ! .venv/bin/python -c "import fastapi, uvicorn, edge_tts, PIL, httpx" 2>/dev/null; then
  echo "· memasang dependensi Python"
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -r requirements.txt
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "· ffmpeg belum ada, mencoba memasang"
  if command -v apt-get >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg
  else
    echo "! ffmpeg tidak ditemukan dan tidak bisa dipasang otomatis; render akan gagal" >&2
  fi
fi

exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
