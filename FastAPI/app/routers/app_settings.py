"""Small app-wide settings edited in the Settings screen."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import guest_limits, stock_timing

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
