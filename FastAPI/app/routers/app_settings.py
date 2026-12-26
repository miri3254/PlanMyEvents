"""Small app-wide settings edited in the Settings screen."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import guest_limits, save_checks, stock_timing

router = APIRouter(prefix="/app-settings", tags=["app-settings"])


class StockTimingPayload(BaseModel):
    mode: str = Field(..., description="next_day / before / at / after")
    hours: float = Field(0, ge=0)


@router.get("/stock-deduction")
def get_stock_deduction(db: Session = Depends(get_db)):
    timing = stock_timing.get_timing(db)
    return {**timing, "description": stock_timing.describe(timing)}


@router.put("/stock-deduction")
def set_stock_deduction(payload: StockTimingPayload, db: Session = Depends(get_db)):
    timing = stock_timing.set_timing(db, payload.mode, payload.hours)
    return {**timing, "description": stock_timing.describe(timing)}


class GuestWarningPayload(BaseModel):
    limit: int = Field(..., ge=1, le=1_000_000)


@router.get("/guest-warning")
def get_guest_warning(db: Session = Depends(get_db)):
    return {"limit": guest_limits.get_limit(db)}


@router.put("/guest-warning")
def set_guest_warning(payload: GuestWarningPayload, db: Session = Depends(get_db)):
    return {"limit": guest_limits.set_limit(db, payload.limit)}


class StockWarningPayload(BaseModel):
    limit: int = Field(..., ge=1, le=1_000_000_000)


@router.get("/stock-warning")
def get_stock_warning(db: Session = Depends(get_db)):
    return {"limit": save_checks.get_stock_limit(db)}


@router.put("/stock-warning")
def set_stock_warning(payload: StockWarningPayload, db: Session = Depends(get_db)):
    return {"limit": save_checks.set_stock_limit(db, payload.limit)}


@router.get("/save-check")
def save_check(
    kind: Literal["product", "tool", "dish", "menu"],
    item_id: Optional[int] = None,
    name: Optional[str] = None,
    stock: Optional[float] = None,
    sub_category: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Asked by a form before saving: what looks like a mistake. Empty list = just save."""
    return {"warnings": save_checks.save_warnings(db, kind, item_id, name, stock, sub_category)}
