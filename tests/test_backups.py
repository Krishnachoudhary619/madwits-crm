import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.config import get_settings
from app.services.erp.backups import next_scheduled, public_summary, summary
from tests.auth_support import login_header, seed_user

V2 = "/api/v2"


def _index(path: Path) -> None:
    backup_id = str(uuid4())
    row = {
        "id": backup_id,
        "filename": "crm_backup_2026-12-13_02-00-00.dump",
        "timestamp": "2026-12-13T02:00:00+05:30",
        "size_bytes": 2048,
        "status": "SUCCESS",
        "s3_key": "backups/crm_backup_2026-12-13_02-00-00.dump",
        "upload_status": "UPLOADED",
        "error": None,
        "duration_seconds": 1.2,
    }
    failed = {
        "id": str(uuid4()),
        "filename": "crm_backup_2026-12-12_02-00-00.dump",
        "timestamp": "2026-12-12T02:00:00+05:30",
        "size_bytes": None,
        "status": "FAILED",
        "s3_key": "backups/crm_backup_2026-12-12_02-00-00.dump",
        "upload_status": "FAILED",
        "error": "S3 timeout",
        "duration_seconds": 8.0,
    }
    (path / f"{row['id']}.json").write_text(json.dumps(row), encoding="utf-8")
    (path / f"{failed['id']}.json").write_text(json.dumps(failed), encoding="utf-8")
    (path / "index.json").write_text(
        json.dumps({"backups": [row, failed], "next_scheduled_at": "2026-12-14T02:00:00+05:30"}),
        encoding="utf-8",
    )
    return row["id"]


def test_next_scheduled_is_2am_kolkata():
    settings = get_settings()
    now = datetime(2026, 12, 13, 15, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    nxt = next_scheduled(settings, now)
    assert nxt.hour == 2 and nxt.minute == 0
    assert nxt.date().isoformat() == "2026-12-14"


def test_summary_from_metadata_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_METADATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    _index(tmp_path)
    data = summary()
    assert data["successful_count"] == 1
    assert data["failed_count"] == 1
    assert data["latest_size_bytes"] == 2048
    pub = public_summary()
    assert "s3_key" not in pub
    assert pub["failed_count"] == 1
    get_settings.cache_clear()


def test_owner_can_list_backups(tmp_path, monkeypatch, api_client: TestClient, schema_engine: Engine):
    monkeypatch.setenv("BACKUP_METADATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    backup_id = _index(tmp_path)
    user, pw = seed_user(schema_engine, role="OWNER")
    headers = login_header(api_client, user.username, pw)
    listed = api_client.get(f"{V2}/backups", headers=headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["successful_count"] == 1
    assert body["items"][0]["filename"].startswith("crm_backup_")
    detail = api_client.get(f"{V2}/backups/{backup_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["error"] is None
    get_settings.cache_clear()


def test_staff_cannot_list_or_download_backups(tmp_path, monkeypatch, api_client: TestClient, schema_engine: Engine):
    monkeypatch.setenv("BACKUP_METADATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    backup_id = _index(tmp_path)
    user, pw = seed_user(schema_engine, role="ACCOUNTANT")
    headers = login_header(api_client, user.username, pw)
    assert api_client.get(f"{V2}/backups", headers=headers).status_code == 403
    assert api_client.get(f"{V2}/backups/{backup_id}/download", headers=headers).status_code == 403
    get_settings.cache_clear()


def test_anonymous_cannot_download(api_client: TestClient):
    r = api_client.get(f"{V2}/backups/{uuid4()}/download")
    assert r.status_code == 401


def test_backup_status_token_gate(tmp_path, monkeypatch, client: TestClient):
    from app.api import backup_status as page

    page._hits.clear()
    monkeypatch.setenv("BACKUP_METADATA_DIR", str(tmp_path))
    monkeypatch.setenv("BACKUP_STATUS_TOKEN", "T" * 32)
    get_settings.cache_clear()
    _index(tmp_path)
    denied = client.get("/api/v2/backup-status/public")
    assert denied.status_code == 403
    html = client.get("/backup-status")
    assert html.status_code == 200
    assert "token" in html.text.lower()
    assert "noindex" in html.headers.get("x-robots-tag", "")
    ok = client.get("/api/v2/backup-status/public", headers={"x-backup-status-token": "T" * 32})
    assert ok.status_code == 200, ok.text
    payload = ok.json()
    assert "recent_failures" in payload
    assert "s3_key" not in payload
    assert "POSTGRES" not in json.dumps(payload)
    get_settings.cache_clear()


def test_backup_status_rate_limit(monkeypatch, client: TestClient):
    from app.api import backup_status as page

    page._hits.clear()
    monkeypatch.setenv("BACKUP_STATUS_TOKEN", "U" * 32)
    get_settings.cache_clear()
    original = page.LIMIT
    page.LIMIT = 3
    try:
        for _ in range(3):
            client.get("/api/v2/backup-status/public")
        blocked = client.get("/api/v2/backup-status/public")
        assert blocked.status_code == 429
    finally:
        page.LIMIT = original
        page._hits.clear()
        get_settings.cache_clear()
