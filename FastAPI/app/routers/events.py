"""
Events router — all event CRUD + sub-resources (dishes, trays, lists).
"""

from datetime import datetime
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import delivery_notes
from app.services.event_service import EventService
from app.services.event_calculation_service import EventCalculationService
from app.schemas.calculation import (
    EventCalculationSettingsUpdate,
    EventCalculationSummary,
    EventDessertsUpdate,
    EventDishServingSelectionsRequest,
    EventManualToolRowsRequest,
)
from app.schemas.event import (
    EventCreate, EventUpdate, EventStatusUpdate, EventPriceUpdate,
    EventDishCreate, EventDishUpdate, EventDishBulkRequest,
    EventTrayCreate, EventTrayUpdate, MorningSplitUpdate,
    EventResponse, EventListResponse, EventMealCreate,
    DeliveryNoteTemplateResponse,
    EventPricePreviewRequest,
    EventPricePreviewResponse,
    ShoppingListResponse, EquipmentListResponse,
)
from app.core.enums import EventStatus
from app.schemas.common import SuccessResponse, BulkOperationResponse
from app.models.event import Event
from app.utils.errors import AppException
from app.utils.validation_messages import with_reason
from app.services.event_documents_service import EVENT_DOCUMENTS, EventDocumentsService

router = APIRouter(prefix="/events", tags=["events"])

MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _document_response(event_id: int, db: Session, kind: str, plain: bool = False, output: str = "pdf", **options) -> StreamingResponse:
    """One event document as a file; data comes from the calculation service."""
    if kind not in EVENT_DOCUMENTS or (output == "xlsx" and kind != "shopping"):
        raise HTTPException(status_code=404, detail="המסמך הזה לא קיים")
    event = db.query(Event).filter(Event.id == event_id, Event.is_deleted == False).first()  # noqa: E712
    if not event:
        raise HTTPException(status_code=404, detail="אירוע לא נמצא")
    method, title = EVENT_DOCUMENTS[kind]
    service = EventDocumentsService(db, plain, output)
    try:
        buffer = getattr(service, "shopping_list_xlsx" if output == "xlsx" else method)(event, **options)
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail=with_reason("שגיאה בהגדרת פונט", e))
    date_part = event.date.strftime("%d-%m-%Y") if event.date else ""
    filename = f"{title}_{event.name.replace(' ', '_').replace('/', '-')}_{date_part}.{output}"
    shown = "inline" if output == "pdf" else "attachment"
    return StreamingResponse(buffer, media_type=MEDIA_TYPES[output], headers={
        "Content-Disposition": f"{shown}; filename=\"document.{output}\"; filename*=UTF-8''{quote(filename, safe='')}",
    })

def _svc(db: Session = Depends(get_db)) -> EventService:
    return EventService(db)


# ── CRUD ──────────────────────────────────────────────────────────────


@router.get("", response_model=EventListResponse)
def get_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    status: Optional[str] = None,
    menu_type: Optional[str] = None,
    search: Optional[str] = None,
    svc: EventService = Depends(_svc),
):
    items, total = svc.get_events(
        skip=skip, limit=limit, status=status,
        menu_type=menu_type, search=search,
    )
    return {"items": items, "total": total, "skip": skip, "limit": limit}


@router.get("/range", response_model=list[EventResponse])
def get_events_in_range(
    start: str = Query(...),
    end: str = Query(...),
    svc: EventService = Depends(_svc),
):
    s = datetime.fromisoformat(start)
    e = datetime.fromisoformat(end)
    return svc.get_events_in_range(s, e)


@router.get("/delivery-note-templates", response_model=list[DeliveryNoteTemplateResponse])
def get_delivery_note_templates(db: Session = Depends(get_db)):
    return delivery_notes.get_notes(db)


@router.get("/{event_id}", response_model=EventResponse)
def get_event(event_id: int, svc: EventService = Depends(_svc)):
    return svc.get_event(event_id)


@router.post("", status_code=201, response_model=EventResponse)
def create_event(data: EventCreate, svc: EventService = Depends(_svc)):
    return svc.create_event(data)


@router.post("/{event_id}/meals", status_code=201, response_model=EventResponse)
def create_meal(event_id: int, data: EventMealCreate, svc: EventService = Depends(_svc)):
    """Another meal of the same event, with its own menu and guests (user 2026-12-09)."""
    return svc.create_meal(event_id, data)


@router.post("/price-preview", response_model=EventPricePreviewResponse)
def price_preview(data: EventPricePreviewRequest, svc: EventService = Depends(_svc)):
    """Live summary for the event form: estimated price, menu minimum, dishes a menu change removes."""
    return svc.preview_pricing(data)


@router.put("/{event_id}", response_model=EventResponse)
def update_event(event_id: int, data: EventUpdate, svc: EventService = Depends(_svc)):
    return svc.update_event(event_id, data)


@router.delete("/{event_id}", response_model=SuccessResponse)
def delete_event(event_id: int, restore_stock: bool = False, svc: EventService = Depends(_svc)):
    return svc.delete_event(event_id, restore_stock)


# ── Status ────────────────────────────────────────────────────────────

@router.patch("/{event_id}/status", response_model=EventResponse)
def change_status(event_id: int, data: EventStatusUpdate, svc: EventService = Depends(_svc)):
    return svc.change_status(event_id, data.status)


# ── Pricing ───────────────────────────────────────────────────────────

@router.patch("/{event_id}/price", response_model=EventResponse)
def update_price(event_id: int, data: EventPriceUpdate, svc: EventService = Depends(_svc)):
    """Update the final price and recalculate discount."""
    return svc.update_final_price(event_id, data.final_price)


# ── Dishes ────────────────────────────────────────────────────────────

@router.post("/{event_id}/dishes", response_model=EventResponse)
def add_dish(event_id: int, data: EventDishCreate, svc: EventService = Depends(_svc)):
    return svc.add_dish_to_event(event_id, data)


@router.put("/{event_id}/dishes/{dish_id}", response_model=EventResponse)
def update_dish(event_id: int, dish_id: int, data: EventDishUpdate, event_dish_id: int | None = None, svc: EventService = Depends(_svc)):
    return svc.update_event_dish(event_id, dish_id, data, event_dish_id)


@router.delete("/{event_id}/dishes/{dish_id}", response_model=SuccessResponse)
def remove_dish(event_id: int, dish_id: int, svc: EventService = Depends(_svc)):
    return svc.remove_dish_from_event(event_id, dish_id)


@router.post("/{event_id}/dishes/bulk", response_model=BulkOperationResponse)
def bulk_save_dishes(
    event_id: int,
    data: EventDishBulkRequest,
    svc: EventService = Depends(_svc),
):
    return svc.bulk_save_dishes(
        event_id,
        data.dishes,
        is_draft=data.is_draft,
        replace=data.replace,
    )


@router.post("/{event_id}/dishes/finalize", response_model=BulkOperationResponse)
def finalize_drafts(event_id: int, svc: EventService = Depends(_svc)):
    return svc.finalize_drafts(event_id)


# ── Trays ─────────────────────────────────────────────────────────────

@router.post("/{event_id}/trays", response_model=EventResponse)
def add_tray(event_id: int, data: EventTrayCreate, svc: EventService = Depends(_svc)):
    return svc.add_tray(event_id, data)


@router.put("/{event_id}/trays/{tray_id}", response_model=EventResponse)
def update_tray(event_id: int, tray_id: int, data: EventTrayUpdate, svc: EventService = Depends(_svc)):
    return svc.update_tray(event_id, tray_id, data)


@router.delete("/{event_id}/trays/{tray_id}", response_model=SuccessResponse)
def remove_tray(event_id: int, tray_id: int, svc: EventService = Depends(_svc)):
    return svc.remove_tray(event_id, tray_id)


@router.put("/{event_id}/dishes/{dish_id}/trays", response_model=EventResponse)
def set_dish_trays(event_id: int, dish_id: int, tray_count: int = Body(..., embed=True, ge=0, le=100_000), svc: EventService = Depends(_svc)):
    return svc.set_dish_trays(event_id, dish_id, tray_count)


# ── Morning split ────────────────────────────────────────────────────

@router.patch("/{event_id}/morning-split", response_model=EventResponse)
def toggle_morning_split(event_id: int, data: MorningSplitUpdate, svc: EventService = Depends(_svc)):
    return svc.toggle_morning_split(event_id, data.is_morning_split)


@router.post("/{event_id}/restore-stock", response_model=SuccessResponse)
def restore_stock(event_id: int, svc: EventService = Depends(_svc)):
    return svc.restore_stock(event_id)


@router.post("/{event_id}/deduct-stock", response_model=SuccessResponse)
def deduct_stock(event_id: int, svc: EventService = Depends(_svc)):
    return svc.deduct_stock(event_id)


@router.post("/{event_id}/update-stock", response_model=SuccessResponse)
def update_stock(event_id: int, svc: EventService = Depends(_svc)):
    """The event changed after its stock went down: move only the difference."""
    return svc.update_stock(event_id)


@router.get("/{event_id}/approval-check")
def approval_check(event_id: int, svc: EventService = Depends(_svc)):
    return svc.approval_check(event_id)


# Event-wide calculations

def _calculation_event(event_id: int, db: Session) -> Event:
    event = db.query(Event).filter(Event.id == event_id, Event.is_deleted == False).first()  # noqa: E712
    if not event:
        raise HTTPException(status_code=404, detail="אירוע לא נמצא")
    return event


def _save_calculation_change(event_id: int, db: Session, change) -> EventCalculationSummary:
    """One path for every change on the calculations screen. An approved event (Q045) is frozen again
    with its new quantities, reservations and stock use; approved prices stay. A completed one is closed."""
    event = _calculation_event(event_id, db)
    service = EventService(db)
    if service._is_status(event, EventStatus.COMPLETED):
        raise AppException(400, "לא ניתן לשנות אירוע שהסתיים (המלאי כבר הורד).")
    calculations = EventCalculationService(db)
    change(calculations)
    service._recalc_total(event)
    approved = service._is_status(event, EventStatus.APPROVED)
    if approved:
        service._refresh_approved_snapshot(event)
    db.commit()
    db.refresh(event)
    summary = calculations.summarize(event, use_snapshot=False)
    if approved:
        summary.warnings = ["האירוע מאושר: הכמויות והשריונים עודכנו, המחירים נשארו כפי שאושרו.",
                            *service.stock_warning(event), *summary.warnings]
    return summary


@router.get("/{event_id}/calculations/summary", response_model=EventCalculationSummary)
def get_calculation_summary(event_id: int, db: Session = Depends(get_db)):
    event = _calculation_event(event_id, db)
    return EventCalculationService(db).summarize(event)


@router.put("/{event_id}/calculations/settings", response_model=EventCalculationSummary)
def update_calculation_settings(
    event_id: int,
    data: EventCalculationSettingsUpdate,
    db: Session = Depends(get_db),
):
    return _save_calculation_change(event_id, db, lambda calc: calc.update_settings(event_id, data))


@router.put("/{event_id}/calculations/desserts", response_model=EventCalculationSummary)
def update_event_desserts(event_id: int, data: EventDessertsUpdate, db: Session = Depends(get_db)):
    return EventService(db).set_desserts(event_id, data)


@router.get("/{event_id}/calculations/dish-serving-selections")
def get_dish_serving_selections(event_id: int, db: Session = Depends(get_db)):
    event = _calculation_event(event_id, db)
    service = EventCalculationService(db)
    result = []
    for kind in ("serving", "packaging"):
        selected = service._selection_map(event_id, kind)
        for ed in event.dishes:
            selected_id = selected.get(("dish", ed.id)) or selected.get(("dish_id", ed.dish_id))
            resolved = service._resolve_serving_set(event, ed.dish_id, selected_id, ed) if kind == "serving" else service._resolve_set(ed.dish_id, kind, selected_id)
            if resolved:
                result.append({"dish_id": ed.dish_id, "set_type": kind, "set_id": resolved.id})
    return result


@router.put("/{event_id}/calculations/dish-serving-selections", response_model=EventCalculationSummary)
def update_dish_serving_selections(
    event_id: int,
    data: EventDishServingSelectionsRequest,
    db: Session = Depends(get_db),
):
    return _save_calculation_change(event_id, db, lambda calc: calc.replace_serving_selections(event_id, data.selections))


@router.get("/{event_id}/calculations/manual-tools")
def get_manual_tools(event_id: int, db: Session = Depends(get_db)):
    from app.models.calculation import EventManualToolRow
    _calculation_event(event_id, db)
    return [dict(tool_id=r.tool_id, name=r.name, quantity=r.quantity, is_reusable=r.is_reusable, notes=r.notes)
            for r in db.query(EventManualToolRow).filter_by(event_id=event_id).all()]


@router.put("/{event_id}/calculations/manual-tools", response_model=EventCalculationSummary)
def update_manual_tools(
    event_id: int,
    data: EventManualToolRowsRequest,
    db: Session = Depends(get_db),
):
    return _save_calculation_change(event_id, db, lambda calc: calc.replace_manual_tools(event_id, data.rows))


@router.post("/{event_id}/calculations/recalculate", response_model=EventCalculationSummary)
def recalculate_event(event_id: int, db: Session = Depends(get_db)):
    event = _calculation_event(event_id, db)
    return EventCalculationService(db).summarize(event)


# ── Lists ─────────────────────────────────────────────────────────────

@router.get("/{event_id}/shopping-list", response_model=ShoppingListResponse)
def get_shopping_list(event_id: int, svc: EventService = Depends(_svc)):
    return svc.get_shopping_list(event_id)


@router.get("/{event_id}/equipment-list", response_model=EquipmentListResponse)
def get_equipment_list(event_id: int, svc: EventService = Depends(_svc)):
    return svc.get_equipment_list(event_id)


@router.get("/{event_id}/documents/{kind}")
def get_event_document(event_id: int, kind: str, output: Literal["pdf", "docx", "xlsx"] = Query("pdf", alias="format"),
                       plain: bool = False, all_meals: bool = False, procedures: bool = True, db: Session = Depends(get_db)):
    """waiter / packing / delivery / return / summary / shopping, with or without the letterhead.
    `all_meals` puts every meal (menu) of the event in one file."""
    options = {"all_meals": all_meals}
    if kind == "waiter":
        options["procedures"] = procedures
    return _document_response(event_id, db, kind, plain, output, **options)


# The older addresses of the same documents
@router.get("/{event_id}/delivery-sheet/pdf")
def get_delivery_sheet_pdf(event_id: int, plain: bool = False, db: Session = Depends(get_db)):
    return _document_response(event_id, db, "delivery", plain)


@router.get("/{event_id}/return-sheet/pdf")
def get_return_sheet_pdf(event_id: int, plain: bool = False, db: Session = Depends(get_db)):
    return _document_response(event_id, db, "return", plain)


@router.get("/{event_id}/waiter-pdf")
def get_waiter_pdf(event_id: int, all_meals: bool = False, plain: bool = False, db: Session = Depends(get_db)):
    return _document_response(event_id, db, "waiter", plain, all_meals=all_meals)


@router.get("/{event_id}/catering-pdf")
def get_catering_pdf(event_id: int, all_meals: bool = False, plain: bool = False, db: Session = Depends(get_db)):
    return _document_response(event_id, db, "packing", plain, all_meals=all_meals)


@router.get("/{event_id}/shopping-pdf")
def get_shopping_pdf(event_id: int, plain: bool = False, db: Session = Depends(get_db)):
    return _document_response(event_id, db, "shopping", plain)

