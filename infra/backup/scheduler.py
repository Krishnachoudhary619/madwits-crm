#!/usr/bin/env python3
"""Run backups on BACKUP_SCHEDULE (Asia/Kolkata by default) without overlapping jobs."""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from run_backup import metadata_dir, next_scheduled, now_tz, parse_daily_cron, run, timezone

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s scheduler %(levelname)s %(message)s",
)
log = logging.getLogger("scheduler")


def last_success_at() -> datetime | None:
    index_path = metadata_dir() / "index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    for row in index.get("backups", []):
        if row.get("status") == "SUCCESS" and row.get("timestamp"):
            return datetime.fromisoformat(row["timestamp"])
    return None


def missed_backup() -> bool:
    last = last_success_at()
    if last is None:
        return True
    return now_tz() - last.astimezone(timezone()) > timedelta(hours=23)


def sleep_until_next(expr: str) -> None:
    target = next_scheduled(now_tz(), expr)
    seconds = max(5.0, (target - now_tz()).total_seconds())
    log.info("Next backup at %s (sleep %.0fs)", target.isoformat(), seconds)
    time.sleep(seconds)


def main() -> None:
    expr = os.environ.get("BACKUP_SCHEDULE", "0 2 * * *")
    parse_daily_cron(expr)
    Path(os.environ.get("BACKUP_METADATA_DIR", "/var/lib/crm-backup/metadata")).mkdir(
        parents=True, exist_ok=True
    )
    log.info("Backup scheduler started schedule=%s tz=%s", expr, timezone())
    if missed_backup():
        log.info("No successful backup in the last 23 hours; running catch-up")
        run()
    while True:
        sleep_until_next(expr)
        run()


if __name__ == "__main__":
    main()
