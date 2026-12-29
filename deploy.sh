#!/usr/bin/env bash
# Run inside a Fly.io Sprite from the repository directory.
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
command -v sprite-env >/dev/null || { echo "Run this script inside a Fly.io Sprite." >&2; exit 1; }
curl -fsS --max-time 3 http://sprite.internal/v1/gateway/list >/dev/null 2>&1 && GEN=2 || GEN=1
if [ "$GEN" = 2 ]; then
  curl -fsS --max-time 3 http://sprite.internal/v1/gateway/list >/dev/null
  sprite-env service register http --port 8080 --protocol http --cwd "$DIR" \
    --env PORT=8080 --env TINSEL_MODE=live --env SPRITES_GENERATION=2 \
    -- python3 server.py
else
  sprite-env services create tinsel --cmd python3 --args "server.py" \
    --dir "$DIR" --http-port 8080 --env "PORT=8080,TINSEL_MODE=live,SPRITES_GENERATION=1"
fi
echo "Service registered. Make its URL public for the judges, then open /api/state to verify connectors."
