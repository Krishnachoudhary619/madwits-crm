"""Scheduled backup metadata and on-demand PostgreSQL exports."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import BinaryIO
from zoneinfo import ZoneInfo

from psycopg.conninfo import conninfo_to_dict
from sqlalchemy.engine import URL

from app.core.config import Settings, get_settings
from app.services.erp.common import Conflict, ErpError, Forbidden, Invalid, NotFound

log = logging.getLogger(__name__)
_export_lock = Lock()


class BackupUnavailable(ErpError):
    status_code = 503


def create_local_backup(database: URL) -> BinaryIO:
    """Create and validate a private archive before sending any bytes to the browser."""
    if not _export_lock.acquire(blocking=False):
        raise Conflict("A database backup is already being prepared. Try again shortly.")
    archive = None
    try:
        # pg_restore reads the file descriptor directly, so seeks must reach the OS.
        archive = tempfile.TemporaryFile(buffering=0)
        connection = database.set(drivername="postgresql").render_as_string(hide_password=False)
        params = conninfo_to_dict(connection)
        env = {"PATH": os.environ["PATH"], "PGDATABASE": params.pop("dbname")}
        env.update({f"PG{key.upper()}": value for key, value in params.items()})
        subprocess.run(
            ["pg_dump", "--format=custom", "--no-password", "--lock-wait-timeout=5s"],
            env=env,
            stdout=archive,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=75,
        )
        archive.seek(0)
        if archive.read(5) != b"PGDMP":
            raise BackupUnavailable("The database backup could not be verified. Please try again.")
        archive.seek(0)
        subprocess.run(
            ["pg_restore", "--file=/dev/null"],
            stdin=archive,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=30,
        )
        archive.seek(0)
        return archive
    except (OSError, subprocess.SubprocessError, BackupUnavailable) as exc:
        if archive is not None:
            archive.close()
        log.warning("Local database backup failed (%s)", type(exc).__name__)
        raise BackupUnavailable("The database backup could not be created. Please try again.") from None
    finally:
        _export_lock.release()

PUBLIC_FIELDS = (
    "id",
    "filename",
    "timestamp",
    "size_bytes",
    "status",
    "duration_seconds",
)


def parse_daily_cron(expr: str) -> tuple[int, int]:
    parts = expr.split()
    if len(parts) != 5 or parts[2:] != ["*", "*", "*"]:
        raise Invalid("BACKUP_SCHEDULE must be a daily expression such as '0 2 * * *'.")
    return int(parts[1]), int(parts[0])


def next_scheduled(settings: Settings, now: datetime | None = None) -> datetime:
    tz = ZoneInfo(settings.shop_timezone)
    current = (now or datetime.now(tz)).astimezone(tz)
    hour, minute = parse_daily_cron(settings.backup_schedule)
    candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= current:
        candidate += timedelta(days=1)
    return candidate


def configured(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.s3_backup_bucket and settings.aws_region)


def _local_index(settings: Settings) -> dict | None:
    path = Path(settings.backup_metadata_dir) / "index.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        log.warning("Backup index.json is not valid JSON")
        return None


def _s3_client(settings: Settings):
    import boto3

    return boto3.client("s3", region_name=settings.aws_region)


def _s3_index(settings: Settings) -> dict | None:
    if not configured(settings):
        return None
    try:
        client = _s3_client(settings)
        body = client.get_object(Bucket=settings.s3_backup_bucket, Key="metadata/index.json")["Body"].read()
        return json.loads(body)
    except Exception as exc:
        log.warning("Could not read backup index from S3: %s", exc)
        return None


def load_index(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    index = _local_index(settings) or _s3_index(settings) or {"backups": []}
    backups = list(index.get("backups") or [])
    index["backups"] = backups
    index["configured"] = configured(settings)
    index["schedule"] = settings.backup_schedule
    index["timezone"] = settings.shop_timezone
    index["retention_days"] = settings.backup_retention_days
    index["next_scheduled_at"] = index.get("next_scheduled_at") or next_scheduled(settings).isoformat()
    return index


def _find(backup_id: str, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    local = Path(settings.backup_metadata_dir) / f"{backup_id}.json"
    if local.is_file():
        return json.loads(local.read_text(encoding="utf-8"))
    index = load_index(settings)
    for row in index["backups"]:
        if row.get("id") == backup_id:
            return row
    raise NotFound("Backup not found.")


def summary(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    index = load_index(settings)
    backups = index["backups"]
    successes = [b for b in backups if b.get("status") == "SUCCESS"]
    failures = [b for b in backups if b.get("status") == "FAILED"]
    running = any(b.get("status") == "RUNNING" for b in backups[:5])
    last_ok = successes[0] if successes else None
    latest = backups[0] if backups else None
    if running:
        system = "RUNNING"
    elif not configured(settings):
        system = "NOT_CONFIGURED"
    elif last_ok:
        system = "OK"
    elif failures:
        system = "FAILED"
    else:
        system = "IDLE"
    return {
        "configured": configured(settings),
        "system_status": system,
        "last_successful_at": last_ok.get("timestamp") if last_ok else None,
        "last_successful_filename": last_ok.get("filename") if last_ok else None,
        "last_status": (latest or {}).get("status"),
        "next_scheduled_at": index["next_scheduled_at"],
        "schedule": settings.backup_schedule,
        "timezone": settings.shop_timezone,
        "retention_days": settings.backup_retention_days,
        "successful_count": len(successes),
        "failed_count": len(failures),
        "total_count": len(backups),
        "latest_size_bytes": last_ok.get("size_bytes") if last_ok else None,
        "items": backups,
    }


def public_summary(settings: Settings | None = None) -> dict:
    data = summary(settings)
    recent_failures = [
        {
            "timestamp": b.get("timestamp"),
            "status": b.get("status"),
            "filename": b.get("filename"),
        }
        for b in data["items"]
        if b.get("status") == "FAILED"
    ][:10]
    return {
        "last_backup_at": data["items"][0]["timestamp"] if data["items"] else None,
        "last_backup_status": data["last_status"],
        "last_successful_at": data["last_successful_at"],
        "next_scheduled_at": data["next_scheduled_at"],
        "total_count": data["total_count"],
        "failed_count": data["failed_count"],
        "system_status": data["system_status"],
        "timezone": data["timezone"],
        "recent_failures": recent_failures,
    }


def detail(backup_id: str, settings: Settings | None = None) -> dict:
    row = _find(backup_id, settings)
    return {k: row.get(k) for k in (*PUBLIC_FIELDS, "s3_key", "upload_status", "error")}


def presign_download(backup_id: str, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    if not configured(settings):
        raise Invalid("Backup storage is not configured.")
    row = _find(backup_id, settings)
    if row.get("status") != "SUCCESS" or not row.get("s3_key"):
        raise Invalid("That backup cannot be downloaded.")
    client = _s3_client(settings)
    url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.s3_backup_bucket, "Key": row["s3_key"]},
        ExpiresIn=settings.backup_download_ttl_seconds,
    )
    return {
        "url": url,
        "filename": row["filename"],
        "expires_in": settings.backup_download_ttl_seconds,
    }


def require_status_token(provided: str | None, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    expected = (settings.backup_status_token or "").strip()
    if len(expected) < 32:
        raise Forbidden("Backup status page is not configured.")
    if not provided or not _equal(provided.strip(), expected):
        raise Forbidden("Invalid backup status token.")


def _equal(left: str, right: str) -> bool:
    import hmac

    left_b, right_b = left.encode("utf-8"), right.encode("utf-8")
    if len(left_b) != len(right_b):
        hmac.compare_digest(right_b, right_b)
        return False
    return hmac.compare_digest(left_b, right_b)
