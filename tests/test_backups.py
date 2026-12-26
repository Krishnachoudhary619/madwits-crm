import json
import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine, URL

from app.core.config import get_settings
from app.services.erp import backups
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
    assert api_client.post(f"{V2}/backups/local", headers=headers).status_code == 403
    get_settings.cache_clear()


def test_anonymous_cannot_download(api_client: TestClient):
    r = api_client.get(f"{V2}/backups/{uuid4()}/download")
    assert r.status_code == 401
    assert api_client.post(f"{V2}/backups/local").status_code == 401


def test_local_backup_download_and_audit(monkeypatch, api_client, schema_engine):
    user, password = seed_user(schema_engine, role="OWNER")
    headers = login_header(api_client, user.username, password)
    archive = tempfile.TemporaryFile()
    data = b"PGDMP" + b"x" * 100000
    archive.write(data)
    archive.seek(0)
    monkeypatch.setattr(backups, "create_local_backup", lambda database: archive)
    response = api_client.post(f"{V2}/backups/local", headers=headers)
    assert response.status_code == 200
    assert response.content == data
    assert archive.closed
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-length"] == str(len(data))
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["content-disposition"].endswith('.dump"')
    with schema_engine.connect() as conn:
        detail = conn.execute(
            text("SELECT detail FROM activity_log WHERE user_id = :id AND action = 'downloadBackup'"),
            {"id": user.id},
        ).scalar_one()
    assert detail == {"source": "local", "size_bytes": len(data)}


def test_failed_backup_hides_database_details(monkeypatch, api_client, schema_engine):
    user, password = seed_user(schema_engine, role="OWNER")
    headers = login_header(api_client, user.username, password)

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "pg_dump", stderr="private connection details")

    monkeypatch.setattr(backups.subprocess, "run", fail)
    response = api_client.post(f"{V2}/backups/local", headers=headers)
    assert response.status_code == 503
    assert "private connection details" not in response.text
    assert "content-disposition" not in response.headers


def test_local_backup_rewinds_archive_for_verification(monkeypatch):
    data = b"PGDMP" + b"x" * 8192
    database = URL.create("postgresql+psycopg", username="test", password="test-password", database="test")

    def run(command, **kwargs):
        if command[0] == "pg_dump":
            assert "test-password" not in str(command)
            assert kwargs["env"]["PGDATABASE"] == "test"
            os.write(kwargs["stdout"].fileno(), data)
        else:
            assert command[0] == "pg_restore"
            assert os.read(kwargs["stdin"].fileno(), len(data)) == data

    monkeypatch.setattr(backups.subprocess, "run", run)
    with backups.create_local_backup(database) as archive:
        assert archive.read() == data


def test_local_backup_rejects_concurrent_request(api_client, schema_engine):
    user, password = seed_user(schema_engine, role="OWNER")
    headers = login_header(api_client, user.username, password)
    with backups._export_lock:
        response = api_client.post(f"{V2}/backups/local", headers=headers)
    assert response.status_code == 409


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
