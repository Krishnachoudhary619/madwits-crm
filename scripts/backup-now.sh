#!/bin/sh
# Run one backup immediately. Does not drop data. Requires the backup service.
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-}"
if [ -z "$ENV_FILE" ]; then
  if [ -f "$ROOT/.env.production" ]; then
    ENV_FILE="$ROOT/.env.production"
  elif [ -f "$ROOT/.env" ]; then
    ENV_FILE="$ROOT/.env"
  fi
fi
if [ -n "$ENV_FILE" ]; then
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T backup python3 /app/run_backup.py
else
  docker compose -f "$COMPOSE_FILE" exec -T backup python3 /app/run_backup.py
fi
