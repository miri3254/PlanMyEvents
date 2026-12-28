"""Small app-wide settings edited in the Settings screen."""
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.calculation import DessertConfigPayload, DessertConfigResponse, DessertPreviewRequest, DessertSetPreview
from app.schemas.calculation_config import CalculationConfigResponse, CalculationConfigUpdate
from app.schemas.event import DeliveryNoteTemplateResponse
from app.schemas.names import RequiredName
from app.services import delivery_notes, guest_limits, save_checks, stock_timing, tray_tablecloths
from app.services.calculation_config import CalculationConfigService
from app.services.dessert_service import DessertService
from app.services.event_service import EventService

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


class TrayTableclothsPayload(BaseModel):
    quantity: int = Field(..., ge=0, le=tray_tablecloths.MAXIMUM)


@router.get("/tray-tablecloths")
def get_tray_tablecloths(db: Session = Depends(get_db)):
    return {"quantity": tray_tablecloths.get_default(db)}


@router.put("/tray-tablecloths")
def set_tray_tablecloths(payload: TrayTableclothsPayload, db: Session = Depends(get_db)):
    return {"quantity": tray_tablecloths.set_default(db, payload.quantity)}


class StockWarningPayload(BaseModel):
    limit: int = Field(..., ge=1, le=1_000_000_000)


@router.get("/stock-warning")
def get_stock_warning(db: Session = Depends(get_db)):
    return {"limit": save_checks.get_stock_limit(db)}


@router.put("/stock-warning")
def set_stock_warning(payload: StockWarningPayload, db: Session = Depends(get_db)):
    return {"limit": save_checks.set_stock_limit(db, payload.limit)}


@router.get("/desserts", response_model=DessertConfigResponse)
def get_desserts(db: Session = Depends(get_db)):
    return DessertService(db).get_config()


@router.put("/desserts", response_model=DessertConfigResponse)
def set_desserts(payload: DessertConfigPayload, db: Session = Depends(get_db)):
    return EventService(db).save_dessert_config(payload)


@router.post("/desserts/preview", response_model=list[DessertSetPreview])
def preview_desserts(payload: DessertPreviewRequest):
    """Quantities of each set for a number of guests, before saving. Nothing is stored."""
    return DessertService.preview(payload.config, payload.guests)


@router.get("/calculations", response_model=CalculationConfigResponse)
def get_calculation_config(db: Session = Depends(get_db)):
    return CalculationConfigService(db).view()


@router.get("/calculations/usage")
def calculation_config_usage(db: Session = Depends(get_db)):
    """Which dishes the sweet table list and the kinds of meat are connected to."""
    return CalculationConfigService(db).usage()


@router.put("/calculations", response_model=CalculationConfigResponse)
def set_calculation_config(payload: CalculationConfigUpdate, db: Session = Depends(get_db)):
    return EventService(db).save_calculation_config(payload.with_keys(), payload.menu_links)


@router.delete("/calculations", response_model=CalculationConfigResponse)
def reset_calculation_config(db: Session = Depends(get_db)):
    """Back to the numbers of the client's workbook."""
    return EventService(db).save_calculation_config(None)


class DeliveryNotesPayload(BaseModel):
    notes: list[Annotated[RequiredName, Field(max_length=255)]] = Field(..., max_length=100)


@router.put("/delivery-notes", response_model=list[DeliveryNoteTemplateResponse])
def set_delivery_notes(payload: DeliveryNotesPayload, db: Session = Depends(get_db)):
    return delivery_notes.save_notes(db, payload.notes)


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
