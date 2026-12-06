
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session


class Body(BaseModel):
    model_config = ConfigDict(extra="ignore")

    def data(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class Page:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
        self.page, self.page_size = page, page_size


def paged(items: list, total: int, p: Page) -> dict:
    return {"items": items, "total": total, "page": p.page, "page_size": p.page_size}


def commit(db: Session) -> None:
    db.commit()


__all__ = ["Body", "Page", "paged", "commit", "date", "Decimal", "UUID"]
