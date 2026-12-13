#!/bin/sh
# Restore a PostgreSQL custom-format dump from S3. Requires typed confirmation
# before overwriting the running production database.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$ROOT"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/docker-compose.prod.yml}"
if [ -f "$ROOT/.env.production" ]; then
  ENV_FILE="${ENV_FILE:-$ROOT/.env.production}"
elif [ -f "$ROOT/.env" ]; then
  ENV_FILE="${ENV_FILE:-$ROOT/.env}"
else
  echo "Missing .env.production (or .env)." >&2
  exit 1
fi

compose() {
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"
}

# shellcheck disable=SC1090
set -a
. "$ENV_FILE"
set +a

TARGET_DB="${TARGET_DB:-$POSTGRES_DB}"
DUMP_KEY="${1:-}"
FRESH="${FRESH:-0}"

usage() {
  echo "Usage: $0 s3://$S3_BACKUP_BUCKET/backups/crm_backup_YYYY-MM-DD_HH-MM-SS.dump" >&2
  echo "   or: $0 backups/crm_backup_YYYY-MM-DD_HH-MM-SS.dump" >&2
  echo "List available dumps:" >&2
  echo "  docker compose -f docker-compose.prod.yml --env-file $ENV_FILE exec backup python3 -c \"import os,boto3; c=boto3.client('s3',region_name=os.environ['AWS_REGION']); print('\\n'.join(o['Key'] for o in c.list_objects_v2(Bucket=os.environ['S3_BACKUP_BUCKET'], Prefix='backups/').get('Contents') or []))\"" >&2
  echo "Restore into a new empty database (does not touch $POSTGRES_DB):" >&2
  echo "  FRESH=1 TARGET_DB=madweb_crm_restore $0 backups/crm_backup_....dump" >&2
}

if [ -z "$DUMP_KEY" ]; then
  usage
  exit 1
fi

case "$DUMP_KEY" in
  s3://*)
    DUMP_KEY="${DUMP_KEY#s3://}"
    DUMP_KEY="${DUMP_KEY#*/}"
    ;;
esac
case "$DUMP_KEY" in
  backups/*) ;;
  crm_backup_*) DUMP_KEY="backups/$DUMP_KEY" ;;
esac

TMP="/tmp/crm-restore-$$.dump"
cleanup() { rm -f "$TMP"; }
trap cleanup EXIT

echo "==> Downloading s3://$S3_BACKUP_BUCKET/$DUMP_KEY"
DUMP_KEY="$DUMP_KEY" compose exec -T -e DUMP_KEY="$DUMP_KEY" backup python3 -c "import os,boto3; boto3.client('s3', region_name=os.environ['AWS_REGION']).download_file(os.environ['S3_BACKUP_BUCKET'], os.environ['DUMP_KEY'], '/tmp/crm-restore.dump')"
compose cp backup:/tmp/crm-restore.dump "$TMP"
compose exec -T backup rm -f /tmp/crm-restore.dump

if [ ! -s "$TMP" ]; then
  echo "Download produced an empty file." >&2
  exit 1
fi
# Custom-format dumps start with 'PGDMP'
magic="$(dd if="$TMP" bs=5 count=1 2>/dev/null || true)"
if [ "$magic" != "PGDMP" ]; then
  echo "File is not a PostgreSQL custom-format dump (expected PGDMP header)." >&2
  exit 1
fi

if [ "$FRESH" = "1" ]; then
  echo "==> Creating database $TARGET_DB if missing"
  compose exec -T postgres sh -c "psql -U \"$POSTGRES_USER\" -d postgres -tc \"SELECT 1 FROM pg_database WHERE datname='$TARGET_DB'\"" | grep -q 1 \
    || compose exec -T postgres sh -c "psql -U \"$POSTGRES_USER\" -d postgres -c \"CREATE DATABASE \\\"$TARGET_DB\\\"\""
  echo "==> Restoring into $TARGET_DB"
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres \
    sh -c "pg_restore --clean --if-exists -U \"$POSTGRES_USER\" -d \"$TARGET_DB\"" < "$TMP"
  echo "Restore into $TARGET_DB finished."
  exit 0
fi

echo "This will ERASE current data in database '$TARGET_DB' on the running production Postgres volume."
printf "Type the database name to confirm: "
read -r confirm
if [ "$confirm" != "$TARGET_DB" ]; then
  echo "Aborted."
  exit 1
fi

echo "==> Restoring into $TARGET_DB"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres \
  sh -c "pg_restore --clean --if-exists -U \"$POSTGRES_USER\" -d \"$TARGET_DB\"" < "$TMP"
echo "Restore finished. Restart API if connections were interrupted: docker compose -f docker-compose.prod.yml --env-file $ENV_FILE restart api"
