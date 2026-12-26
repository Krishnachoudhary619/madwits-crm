"""Owner-only backup dashboard, local exports and short-lived S3 downloads."""
from __future__ import annotations

from datetime import datetime
from os import fstat
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.api.v2.common import Page, paged
from app.core.config import get_settings
from app.db.session import get_db
from app.models import User
from app.services.erp import backups as store
from app.services.erp import perms
from app.services.erp.common import log

router = APIRouter()


@router.post("/backups/local")
def create_local_backup(
    db: Session = Depends(get_db),
    user: User = Depends(perms.require_owner),
):
    stamp = datetime.now(ZoneInfo(get_settings().shop_timezone)).strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"crm_backup_{stamp}.dump"
    archive = store.create_local_backup(db.get_bind().url)
    try:
        size = fstat(archive.fileno()).st_size
        log(db, user, "downloadBackup", filename, source="local", size_bytes=size)
        db.commit()
        return StreamingResponse(
            iter(lambda: archive.read(64 * 1024), b""),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(size),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
            background=BackgroundTask(archive.close),
        )
    except Exception:
        archive.close()
        raise


@router.get("/backups")
def list_backups(
    page: Page = Depends(),
    _: User = Depends(perms.require_owner),
):
    data = store.summary()
    items = data.pop("items")
    start = (page.page - 1) * page.page_size
    return {**data, **paged(items[start:start + page.page_size], len(items), page)}


@router.get("/backups/{backup_id}")
def get_backup(backup_id: UUID, _: User = Depends(perms.require_owner)):
    return store.detail(str(backup_id))


@router.get("/backups/{backup_id}/download")
def download_backup(
    backup_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(perms.require_owner),
):
    payload = store.presign_download(str(backup_id))
    log(db, user, "downloadBackup", payload["filename"])
    db.commit()
    return payload
