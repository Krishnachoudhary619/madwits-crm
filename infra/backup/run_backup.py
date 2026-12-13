#!/usr/bin/env python3
"""One-shot encrypted-at-rest PostgreSQL dump to private S3. No CRM database writes."""
from __future__ import annotations

import fcntl
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s backup %(levelname)s %(message)s",
)
log = logging.getLogger("backup")

STATUSES = ("RUNNING", "SUCCESS", "FAILED")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise SystemExit(f"Missing required environment variable {name}")
    return value


def timezone() -> ZoneInfo:
    return ZoneInfo(os.environ.get("SHOP_TIMEZONE", "Asia/Kolkata"))


def now_tz() -> datetime:
    return datetime.now(timezone())


def parse_daily_cron(expr: str) -> tuple[int, int]:
    parts = expr.split()
    if len(parts) != 5 or parts[2:] != ["*", "*", "*"]:
        raise ValueError("BACKUP_SCHEDULE must be a daily cron like '0 2 * * *'")
    return int(parts[1]), int(parts[0])


def next_scheduled(after: datetime, expr: str) -> datetime:
    hour, minute = parse_daily_cron(expr)
    local = after.astimezone(timezone())
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate


def metadata_dir() -> Path:
    path = Path(os.environ.get("BACKUP_METADATA_DIR", "/var/lib/crm-backup/metadata"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def lock_path() -> Path:
    path = Path(os.environ.get("BACKUP_LOCK_PATH", "/var/lib/crm-backup/backup.lock"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def s3_client():
    import boto3

    kwargs = {"region_name": env("AWS_REGION")}
    return boto3.client("s3", **kwargs)


def write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def record(payload: dict) -> Path:
    dest = metadata_dir() / f"{payload['id']}.json"
    write_json(dest, payload)
    update_index(payload)
    return dest


def update_index(payload: dict) -> None:
    index_path = metadata_dir() / "index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        index = {"backups": []}
    backups = [b for b in index.get("backups", []) if b.get("id") != payload["id"]]
    backups.insert(0, payload)
    index = {
        "backups": backups[:365],
        "schedule": os.environ.get("BACKUP_SCHEDULE", "0 2 * * *"),
        "timezone": os.environ.get("SHOP_TIMEZONE", "Asia/Kolkata"),
        "next_scheduled_at": next_scheduled(
            now_tz(), os.environ.get("BACKUP_SCHEDULE", "0 2 * * *")
        ).isoformat(),
        "updated_at": now_tz().isoformat(),
    }
    write_json(index_path, index)


def upload(client, bucket: str, key: str, path: Path) -> None:
    extra = {"ServerSideEncryption": "AES256"}
    client.upload_file(str(path), bucket, key, ExtraArgs=extra)
    head = client.head_object(Bucket=bucket, Key=key)
    size = int(head["ContentLength"])
    local_size = path.stat().st_size
    if size != local_size:
        raise RuntimeError(f"S3 object size {size} != local {local_size}")


def run() -> int:
    lock_file = lock_path().open("a+")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.warning("Backup already running; skipping")
        return 0

    backup_id = str(uuid.uuid4())
    started = now_tz()
    stamp = started.strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"crm_backup_{stamp}.dump"
    bucket = env("S3_BACKUP_BUCKET")
    dump_key = f"backups/{filename}"
    meta_key = f"metadata/runs/{backup_id}.json"
    payload = {
        "id": backup_id,
        "filename": filename,
        "timestamp": started.isoformat(),
        "size_bytes": None,
        "status": "RUNNING",
        "s3_key": dump_key,
        "upload_status": "PENDING",
        "error": None,
        "duration_seconds": None,
    }
    record(payload)
    tmpdir = Path(tempfile.mkdtemp(prefix="crm-backup-"))
    dump_path = tmpdir / filename
    t0 = time.monotonic()
    try:
        env_dump = os.environ.copy()
        env_dump["PGPASSWORD"] = env("POSTGRES_PASSWORD")
        subprocess.run(
            [
                "pg_dump",
                "-h",
                os.environ.get("POSTGRES_HOST", "postgres"),
                "-p",
                os.environ.get("POSTGRES_PORT", "5432"),
                "-U",
                env("POSTGRES_USER"),
                "-d",
                env("POSTGRES_DB"),
                "-Fc",
                "-f",
                str(dump_path),
            ],
            check=True,
            env=env_dump,
            capture_output=True,
            text=True,
        )
        client = s3_client()
        upload(client, bucket, dump_key, dump_path)
        payload["size_bytes"] = dump_path.stat().st_size
        payload["upload_status"] = "UPLOADED"
        payload["status"] = "SUCCESS"
        payload["duration_seconds"] = round(time.monotonic() - t0, 2)
        local_meta = record(payload)
        upload(client, bucket, meta_key, local_meta)
        upload(client, bucket, "metadata/index.json", metadata_dir() / "index.json")
        log.info("Backup %s uploaded (%s bytes)", filename, payload["size_bytes"])
        return 0
    except Exception as exc:
        payload["status"] = "FAILED"
        payload["upload_status"] = "FAILED"
        payload["error"] = str(exc)[:2000]
        payload["duration_seconds"] = round(time.monotonic() - t0, 2)
        local_meta = record(payload)
        try:
            client = s3_client()
            upload(client, bucket, meta_key, local_meta)
            upload(client, bucket, "metadata/index.json", metadata_dir() / "index.json")
        except Exception as upload_exc:
            log.error("Could not store failure metadata in S3: %s", upload_exc)
        log.exception("Backup failed")
        return 1
    finally:
        dump_path.unlink(missing_ok=True)
        try:
            tmpdir.rmdir()
        except OSError:
            pass
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


if __name__ == "__main__":
    sys.exit(run())
