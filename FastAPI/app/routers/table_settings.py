"""Settings → per-guest tool sets: table setting (disposable / real) and spare disposables of tray menus."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.names import RequiredName
from app.services.table_setting_service import TableSettingService

router = APIRouter(prefix="/table-settings", tags=["Table settings"])


class TableSettingItemIn(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    tool_id: Optional[int] = Field(None, gt=0)
    quantity: float = Field(1, ge=0)
    quantity_basis: Literal["place_setting", "serving_group"] = "place_setting"


class TableSettingCreate(BaseModel):
    name: RequiredName
    group: Literal["disposable", "real", "tray"]
    items: list[TableSettingItemIn] = []


class TableSettingUpdate(BaseModel):
    name: Optional[RequiredName] = None
    items: Optional[list[TableSettingItemIn]] = None
    is_default: Optional[Literal[True]] = None  # choosing another default; the present one cannot just be unset


def _svc(db: Session = Depends(get_db)) -> TableSettingService:
    return TableSettingService(db)


@router.get("")
def list_kinds(svc: TableSettingService = Depends(_svc)):
    return svc.list()


@router.post("", status_code=201)
def create_kind(data: TableSettingCreate, svc: TableSettingService = Depends(_svc)):
    return svc.create(data.model_dump())


@router.put("/{kind_id}")
def update_kind(kind_id: int, data: TableSettingUpdate, svc: TableSettingService = Depends(_svc)):
    return svc.update(kind_id, data.model_dump(exclude_unset=True))


@router.delete("/{kind_id}")
def delete_kind(kind_id: int, svc: TableSettingService = Depends(_svc)):
    svc.delete(kind_id)
    return {"success": True, "message": "הסט נמחק"}
