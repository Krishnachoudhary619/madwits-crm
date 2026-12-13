"""Owner-only backup dashboard and short-lived S3 downloads."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v2.common import Page, paged
from app.db.session import get_db
from app.models import User
from app.services.erp import backups as store
from app.services.erp import perms
from app.services.erp.common import log

router = APIRouter()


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
