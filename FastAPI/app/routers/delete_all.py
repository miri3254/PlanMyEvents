"""Emptying one table, or the whole system (user 2026-12-30)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.delete_all_service import DeleteAllService

router = APIRouter(prefix="/delete-all", tags=["delete-all"])


class DeleteTableRequest(BaseModel):
    restore_stock: bool = False  # events only: what went down for events that did not take place yet


class DeleteEverythingRequest(BaseModel):
    reset_settings: bool


def _svc(db: Session = Depends(get_db)) -> DeleteAllService:
    return DeleteAllService(db)


@router.post("")
def delete_everything(data: DeleteEverythingRequest, svc: DeleteAllService = Depends(_svc)):
    return svc.delete_everything(data.reset_settings)


@router.get("/{kind}")
def preview(kind: str, svc: DeleteAllService = Depends(_svc)):
    """What would be deleted and what would stay. Changes nothing."""
    return svc.preview(kind)


@router.post("/{kind}")
def delete_table(kind: str, data: DeleteTableRequest, svc: DeleteAllService = Depends(_svc)):
    return svc.delete_kind(kind, data.restore_stock)
