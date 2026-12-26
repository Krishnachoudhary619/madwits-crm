#!/bin/sh
# Idempotent production deploy. Never removes PostgreSQL volumes or resets data.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$ROOT"

COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/docker-compose.prod.yml}"
if [ -f "$ROOT/.env.production" ]; then
  ENV_FILE="${ENV_FILE:-$ROOT/.env.production}"
elif [ -f "$ROOT/.env" ]; then
  ENV_FILE="${ENV_FILE:-$ROOT/.env}"
else
  echo "Missing .env.production (or .env). Copy .env.production.example and fill in secrets." >&2
  exit 1
fi

compose() {
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"
}

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Required command not found: $1" >&2
    exit 1
  fi
}

need_var() {
  eval "val=\${$1:-}"
  if [ -z "$val" ]; then
    echo "Missing required environment variable $1 in $ENV_FILE" >&2
    exit 1
  fi
}

echo "==> Checking Docker"
need_cmd docker
if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required (docker compose)." >&2
  exit 1
fi

echo "==> Loading $ENV_FILE"
# shellcheck disable=SC1090
set -a
. "$ENV_FILE"
set +a

need_var POSTGRES_USER
need_var POSTGRES_PASSWORD
need_var POSTGRES_DB
need_var JWT_SECRET
need_var AWS_REGION
need_var S3_BACKUP_BUCKET
need_var BACKUP_STATUS_TOKEN

if [ "${SKIP_AWS_CHECK:-0}" != "1" ]; then
  echo "==> Checking AWS / S3 (from the backup image after build)"
fi

echo "==> Tagging previous application images for rollback"
for image in madweb-crm-prod-api madweb-crm-prod-web madweb-crm-prod-nginx; do
  if docker image inspect "${image}:latest" >/dev/null 2>&1; then
    docker tag "${image}:latest" "${image}:prev"
  fi
done

echo "==> Building images"
compose build

echo "==> Starting PostgreSQL"
compose up -d postgres
echo "==> Waiting for PostgreSQL health"
i=0
pg_ok=0
while [ "$i" -lt 30 ]; do
  if compose exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    pg_ok=1
    break
  fi
  i=$((i + 1))
  sleep 2
done
if [ "$pg_ok" != "1" ]; then
  echo "PostgreSQL did not become healthy." >&2
  compose ps
  exit 1
fi

echo "==> Starting API (Alembic upgrade head only; no data reset)"
compose up -d api
echo "==> Starting web, nginx and backup scheduler"
compose up -d web nginx backup

echo "==> Waiting for services"
i=0
ready=0
while [ "$i" -lt 45 ]; do
  if compose exec -T api curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 \
    && compose exec -T web wget -qO- http://127.0.0.1:3000/crm/api/health >/dev/null 2>&1 \
    && compose exec -T nginx wget -qO- http://127.0.0.1/nginx-health >/dev/null 2>&1; then
    ready=1
    break
  fi
  i=$((i + 1))
  sleep 2
done
if [ "$ready" != "1" ]; then
  echo "One or more services failed health checks." >&2
  compose ps
  compose logs --tail=80 api web nginx backup
  echo "Rollback (application images only, database volume is untouched):" >&2
  echo "  docker tag madweb-crm-prod-api:prev madweb-crm-prod-api:latest && docker compose -f docker-compose.prod.yml --env-file $ENV_FILE up -d api" >&2
  exit 1
fi

if [ "${SKIP_AWS_CHECK:-0}" != "1" ]; then
  echo "==> Verifying S3 access from the backup container"
  if ! compose exec -T backup python3 - <<'PY'
import os, sys
import boto3
bucket = os.environ["S3_BACKUP_BUCKET"]
region = os.environ["AWS_REGION"]
client = boto3.client("s3", region_name=region)
client.head_bucket(Bucket=bucket)
print("S3 bucket reachable:", bucket)
PY
  then
    echo "S3 check failed. Services are running; database was not modified. Fix IAM / bucket and re-run ./deploy.sh" >&2
    exit 1
  fi
fi

PUBLIC_URL="${PUBLIC_URL:-http://127.0.0.1}"
echo
echo "Deployment complete."
echo "  Application:     $PUBLIC_URL"
echo "  Backup page:     $PUBLIC_URL/backups  (owner login)"
echo "  Private status:  $PUBLIC_URL/backup-status"
echo "  Manual backup:   ./scripts/backup-now.sh"
compose ps
