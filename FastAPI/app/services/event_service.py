"""
Event service — aggregate root for all event operations.

All dish/tray/list/status operations on an event go through here.
"""

import math
import re
from datetime import datetime, time, timedelta, timezone
from functools import cached_property

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.services.cost_rules import product_unit_price
from app.services import product_categories, guest_limits, stock_timing
from app.services.contact_checks import check_contacts, known_contacts
from app.services.kosher_rules import is_dish_allowed_in_menu, kosher_conflict_message
from app.repositories.event_repo import EventRepository
from app.repositories.dish_repo import DishRepository
from app.repositories.menu_repo import MenuRepository
from app.repositories.audit_repo import AuditRepository
from app.models.event import (
    DeliveryNoteTemplate,
    Event,
    EventBox,
    EventDeliveryNote,
    EventOwner,
    EventDish,
    EventTraySelection,
)
from app.models.dish import Dish, DishIngredient
from app.models.product import Product
from app.models.tool import Tool
from app.models.menu import MenuCategory, MenuTemplate
from app.services.menu_service import effective_quota
from app.models.calculation import EventCalculationSnapshot
from app.core.enums import EventStatus, AuditAction
from app.core.constants import MIN_GUESTS, ALLOWED_STATUS_TRANSITIONS
from app.schemas.event import (
    EventCreate, EventUpdate, EventStatusUpdate,
    EventDishCreate, EventDishUpdate, EventTrayCreate, EventTrayUpdate,
    EventResponse, EventDishResponse, EventTrayResponse,
    EventOwnerResponse, EventOwnerCreate,
    ShoppingListItem, ShoppingListResponse,
    EquipmentListItem, EquipmentListResponse,
)
from app.utils.errors import AppException
from app.utils.app_logging import logger
from app.services.event_calculation_service import EventCalculationService, tray_value
from app.services.table_setting_service import TableSettingService
from app.services.document_text_service import DocumentTextService
from app.services.calculation_config import DEFAULTS, CalculationConfigService, number, rounded
from app.services.settings_links import LinkResolver
from app.services.dessert_service import DessertService
from app.services.workbook_rules import vat_multiplier


STOCK_OUTDATED = "האירוע השתנה אחרי שהמלאי שלו כבר ירד. להשלמת ההפרש יש ללחוץ 'עדכון המלאי' בפרטי האירוע."


class EventService:
    DAY_SEQUENCE_COLORS = {
        1: "orange",
        2: "green",
        3: "purple",
        4: "sky",
        5: "red",
    }

    def __init__(self, db: Session):
        self.db = db
        self.repo = EventRepository(db)
        self.dish_repo = DishRepository(db)
        self.menu_repo = MenuRepository(db)
        self.audit = AuditRepository(db)
        self.calculations = EventCalculationService(db)
        # User decisions 2026-11-23: rule breaches are warnings, not blocks.
        self._op_warnings: dict[int, list[str]] = {}
        self._main_event_ids: set[int] | None = None  # filled only while building a list
        self._approved_changed: set[int] = set()
        self._template_cache: dict[str, object] = {}

    # ── helpers ───────────────────────────────────────────────────────

    def _get_or_404(self, event_id: int) -> Event:
        event = self.repo.get_with_relations(event_id)
        if not event:
            raise AppException(404, "אירוע לא נמצא")
        return event

    def _get_day_events(self, event_date: datetime) -> list[Event]:
        day_start = datetime.combine(event_date.date(), time.min)
        day_end = datetime.combine(event_date.date(), time.max)
        return (
            self.db.query(Event)
            .filter(Event.is_deleted == False)  # noqa: E712
            .filter(Event.date >= day_start, Event.date <= day_end)
            .all()
        )

    def _event_time_sort_key(self, event: Event) -> tuple[int, int]:
        raw_time = (event.event_time or "").strip()
        if raw_time:
            parts = raw_time.split(":")
            try:
                hour = int(parts[0])
                minute = int(parts[1]) if len(parts) > 1 else 0
                if 0 <= hour <= 23 and 0 <= minute <= 59:
                    return (hour * 60 + minute, event.id or 0)
            except (TypeError, ValueError):
                pass

        if event.date:
            minutes = event.date.hour * 60 + event.date.minute
            if minutes:
                return (minutes, event.id or 0)

        return (24 * 60, event.id or 0)

    def _recalculate_day_sequences(self, event_date: datetime | None) -> None:
        if not event_date:
            return

        events = sorted(self._get_day_events(event_date), key=self._event_time_sort_key)
        for sequence_number, day_event in enumerate(events, start=1):
            day_event.day_sequence_number = sequence_number
            day_event.day_sequence_color = self.DAY_SEQUENCE_COLORS.get(sequence_number)
        self.db.flush()

    def _replace_delivery_notes(self, event_id: int, template_ids: list[int] | None) -> None:
        if template_ids is None:
            return

        normalized_ids = list(dict.fromkeys([int(note_id) for note_id in template_ids if note_id]))
        if normalized_ids:
            found_ids = {
                row.id
                for row in self.db.query(DeliveryNoteTemplate)
                .filter(DeliveryNoteTemplate.id.in_(normalized_ids))
                .all()
            }
            missing = [note_id for note_id in normalized_ids if note_id not in found_ids]
            if missing:
                raise AppException(400, "אחת מהערות המשלוח שנבחרו כבר לא קיימת. יש לרענן את המסך ולבחור שוב.")

        self.db.query(EventDeliveryNote).filter(EventDeliveryNote.event_id == event_id).delete()
        for template_id in normalized_ids:
            self.db.add(EventDeliveryNote(event_id=event_id, template_id=template_id))

    def _replace_boxes(self, event_id: int, boxes_data) -> None:
        if boxes_data is None:
            return

        self.db.query(EventBox).filter(EventBox.event_id == event_id).delete()
        for box in boxes_data:
            payload = box.model_dump() if hasattr(box, "model_dump") else dict(box)
            box_type = (payload.get("box_type") or "").strip()
            if not box_type:
                continue
            self.db.add(
                EventBox(
                    event_id=event_id,
                    box_type=box_type,
                    quantity=payload.get("quantity") or 1,
                    notes=payload.get("notes"),
                )
            )

    def complete_past_approved_events(self) -> int:
        """Runs on GET events. Approved events take their stock and close by the Settings rule
        (stock_timing): N hours before / at / N hours after the start, or the next day."""
        timing = stock_timing.get_timing(self.db)
        now = datetime.now()
        # "before" may fall due before the event date; look ahead by those hours plus a day.
        horizon = now + timedelta(hours=(timing.get("hours") or 0) + 24)
        events = self.repo.get_approved_before(horizon)
        changed = 0
        for event in events:
            due = stock_timing.deduction_due_at(event, timing)
            close = stock_timing.completion_due_at(event, timing)
            if due is None or now < due:
                continue
            # Stock given back by hand stays back until "הורד מלאי" is pressed.
            held = bool((event.stock_plan or {}).get("held"))
            if event.stock_deducted_at is None and not held and self._deduct_inventory(event):
                self.audit.log("event", event.id, AuditAction.UPDATED.value,
                               {"stock_deducted": True, "automatic": True, "rule": timing})
                changed += 1
            if close is not None and now >= close and self._claim(
                    event, Event.status == EventStatus.APPROVED, status=EventStatus.COMPLETED):
                self.calculations.release_reservations(event.id)
                self.audit.log(
                    "event",
                    event.id,
                    AuditAction.STATUS_CHANGED.value,
                    {
                        "from": EventStatus.APPROVED.value,
                        "to": EventStatus.COMPLETED.value,
                        "automatic": True,
                    },
                )
                changed += 1
        if changed:
            self.db.commit()
            logger.info(f"Stock timing: {changed} automatic stock/status changes")
        elif events:
            self.db.rollback()  # nothing to save; let go of the write lock a lost claim may hold
        return changed

    def _claim(self, event: Event, condition, **values) -> bool:
        """Change the event only if it is still in the expected state. The dashboard asks five things at
        once, and each request used to deduct the same event's stock (2026-12-26); the database lets one win."""
        self.db.flush()
        won = self.db.query(Event).filter(Event.id == event.id, condition).update(values, synchronize_session=False)
        self.db.refresh(event, ["status", "stock_deducted_at", "stock_plan"])
        return bool(won)

    def _move_stock(self, model, item_id: int, delta: float):
        """Add to the stock in the database itself, never from a value read earlier."""
        self.db.flush()
        amount = func.coalesce(model.quantity_in_stock, 0) + delta
        if model is Product:
            amount = func.round(amount, 4)
        self.db.query(model).filter(model.id == item_id).update({"quantity_in_stock": amount}, synchronize_session=False)
        item = self.db.query(model).filter(model.id == item_id).first()
        if item:
            self.db.refresh(item, ["quantity_in_stock"])
        return item

    @staticmethod
    def _sync_date_with_time(event: Event) -> None:
        """Item 36 (2026-12-10): event_time ("HH:MM") is the one source of the start time;
        the stored date carries the same time so calendar, sorting and documents agree."""
        start = stock_timing.event_start(event)
        if start is not None and event.date is not None and start != event.date:
            event.date = start

    def _lookup_by_ids(self, model, ids) -> dict:
        """Load rows for the given ids in one query (avoids per-row N+1 lookups)."""
        unique_ids = {i for i in ids if i}
        if not unique_ids:
            return {}
        return {row.id: row for row in self.db.query(model).filter(model.id.in_(unique_ids)).all()}

    def _response_warnings(self, event: Event) -> list[str]:
        warnings = list(self._op_warnings.pop(event.id, []))
        if self._is_status(event, EventStatus.DRAFT) or self._is_status(event, EventStatus.APPROVED):
            menu_type = str(event.menu_type)
            message = self._min_guests_warning(event.guest_count, menu_type, self._template_for(menu_type))
            if message:
                warnings.append(message)
            message = guest_limits.warning(self._guest_limit, event.guest_count)
            if message:
                warnings.append(message)
            start = stock_timing.event_start(event)
            if self._is_status(event, EventStatus.DRAFT) and start and start < datetime.now():
                warnings.append(f"תאריך האירוע ({start:%d/%m/%Y}) כבר עבר.")
            message = self._seating_warning(event)
            if message:
                warnings.append(message)
            warnings.extend(self._quota_warnings(event))
            warnings.extend(self._kosher_warnings(event))
        return warnings

    def _kosher_warnings(self, event: Event) -> list[str]:
        """A dish whose kosher type was changed after it was chosen no longer fits the menu."""
        template = self._template_for(str(event.menu_type)) if event.menu_type else None
        if not template:
            return []
        names = sorted({row.dish.name for row in [*event.dishes, *event.tray_selections]
                        if row.dish and not is_dish_allowed_in_menu(template.kosher_type, row.dish.kosher_type)})
        return [f"כשרות: באירוע {template.kosher_type} יש מנות שלא מתאימות לתפריט: {', '.join(names)}."] if names else []

    @cached_property
    def _guest_limit(self) -> int:
        return guest_limits.get_limit(self.db)

    @staticmethod
    def _seating_warning(event: Event) -> str | None:
        """Item 25: the places per side were typed for another guest count."""
        total = 0
        for side in event.seating_sides or []:
            try:
                total += int(float(side.get("places") or 0))
            except (TypeError, ValueError, AttributeError):
                continue
        if total and total != (event.guest_count or 0):
            return (f"סה\"כ המקומות בחלוקה לפי צד ({total}) שונה ממספר האורחים ({event.guest_count}). "
                    f"אפשר לעדכן בעריכת האירוע, בכפתור 'התאמה למספר האורחים'.")
        return None

    def _quota_warnings(self, event: Event) -> list[str]:
        """Item 33: more dishes than the category allows. Upgrades and gifts are extra by definition."""
        counts: dict[int, int] = {}
        for ed in event.dishes:
            if ed.category_id and not ed.is_upgrade and not ed.is_gift:
                counts[ed.category_id] = counts.get(ed.category_id, 0) + 1
        warnings = []
        for category_id, category in self._lookup_by_ids(MenuCategory, counts).items():
            quota = effective_quota(category, event.guest_count or 0)
            if quota and counts[category_id] > quota:
                warnings.append(f"בקטגוריה '{category.name_hebrew}' אפשר לבחור עד {quota} מנות, ונבחרו {counts[category_id]}.")
        return warnings

    def _require_menu(self, menu_type: str) -> None:
        """Item 9: an event must point at a menu that exists."""
        if not self._template_for(menu_type):
            raise AppException(422, f"התפריט '{menu_type}' לא קיים. יש לבחור תפריט מהרשימה.")

    @staticmethod
    def _valid_time(value: str | None) -> str | None:
        """'9:05' → '09:05'; empty → None; anything that is not an hour of the day → 422."""
        text = (value or "").strip()
        if not text:
            return None
        match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", text)
        if not match or int(match[1]) > 23 or int(match[2]) > 59:
            raise AppException(422, f"שעת האירוע '{text}' לא תקינה. יש להזין שעה בין 00:00 ל־23:59.")
        return f"{int(match[1]):02d}:{match[2]}"

    def _build_response(self, event: Event) -> dict:
        from app.models.menu import MenuCategory, MenuSubMeal

        dish_by_id = self._lookup_by_ids(
            Dish,
            [ed.dish_id for ed in event.dishes] + [t.dish_id for t in event.tray_selections],
        )
        category_by_id = self._lookup_by_ids(
            MenuCategory,
            [ed.category_id for ed in event.dishes] + [t.category_id for t in event.tray_selections],
        )
        sub_meal_by_id = self._lookup_by_ids(MenuSubMeal, [ed.sub_meal_id for ed in event.dishes])

        dishes = []
        for ed in event.dishes:
            dish = dish_by_id.get(ed.dish_id)
            cat = category_by_id.get(ed.category_id) if ed.category_id else None
            sm = sub_meal_by_id.get(ed.sub_meal_id) if ed.sub_meal_id else None
            dishes.append({
                "id": ed.id,
                "event_id": ed.event_id,
                "dish_id": ed.dish_id,
                "sub_meal_id": ed.sub_meal_id,
                "category_id": ed.category_id,
                "quantity": ed.quantity,
                "is_upgrade": ed.is_upgrade,
                "is_gift": ed.is_gift,
                "serving_mode": ed.serving_mode,
                "extra_charge": ed.extra_charge,
                "notes": ed.notes,
                "is_draft": ed.is_draft,
                "snapshot_base_price": ed.snapshot_base_price,
                "snapshot_client_price": ed.snapshot_client_price,
                "created_at": ed.created_at,
                "dish_name": dish.name if dish else None,
                "dish_kosher_type": dish.kosher_type.value if dish and hasattr(dish.kosher_type, "value") else None,
                "category_name_hebrew": cat.name_hebrew if cat else None,
                "sub_meal_name": sm.name if sm else None,
                "current_base_price": dish.base_price if dish else None,
            })

        owners = [
            {
                "id": o.id, "event_id": o.event_id, "name": o.name,
                "phone": o.phone, "email": o.email, "order": o.order,
                "created_at": o.created_at,
            }
            for o in event.owners
        ]

        trays = []
        for t in event.tray_selections:
            dish = dish_by_id.get(t.dish_id)
            cat = category_by_id.get(t.category_id) if t.category_id else None
            trays.append({
                "id": t.id, "event_id": t.event_id, "dish_id": t.dish_id,
                "category_id": t.category_id, "tray_count": t.tray_count,
                "price_per_tray": t.price_per_tray, "cost_per_tray": t.cost_per_tray, "notes": t.notes,
                "created_at": t.created_at,
                "dish_name": dish.name if dish else None,
                "category_name_hebrew": cat.name_hebrew if cat else None,
            })

        delivery_notes = []
        for link in event.delivery_notes:
            if link.template:
                delivery_notes.append({
                    "id": link.id,
                    "event_id": link.event_id,
                    "template_id": link.template_id,
                    "note": link.template.note,
                })

        boxes = [
            {
                "id": box.id,
                "event_id": box.event_id,
                "box_type": box.box_type,
                "quantity": box.quantity,
                "notes": box.notes,
                "created_at": box.created_at,
            }
            for box in event.boxes
        ]
        total_boxes = sum((box.get("quantity") or 0) for box in boxes)
        calc_settings = self.calculations.get_settings(event.id, create=False)
        has_calc_snapshot = (
            self.db.query(EventCalculationSnapshot)
            .filter(EventCalculationSnapshot.event_id == event.id)
            .first()
            is not None
        )

        return {
            "id": event.id,
            "name": event.name,
            "event_category": getattr(event, "event_category", None),
            "menu_type": str(event.menu_type),
            "status": event.status.value if hasattr(event.status, "value") else str(event.status),
            "date": event.date,
            "event_time": event.event_time,
            "hebrew_date": event.hebrew_date,
            "day_sequence_number": getattr(event, "day_sequence_number", 1) or 1,
            "day_sequence_color": getattr(event, "day_sequence_color", None),
            "address": event.address,
            "city": event.city,
            "guest_count": event.guest_count,
            "is_real_dishes": getattr(event, 'is_real_dishes', False),
            "is_morning_split": event.is_morning_split,
            "split_extra_charge": event.split_extra_charge,
            "stock_deducted_at": event.stock_deducted_at,
            "stock_difference": self._stock_difference_rows(event),
            "base_price_per_guest": event.base_price_per_guest,
            "real_dishes_extra_per_guest": getattr(event, 'real_dishes_extra_per_guest', 0.0) or 0.0,
            "calculated_price": getattr(event, 'calculated_price', 0.0) or 0.0,
            "final_price": getattr(event, 'final_price', None),
            "discount_percent": getattr(event, 'discount_percent', 0.0) or 0.0,
            "discount_amount": getattr(event, 'discount_amount', 0.0) or 0.0,
            "total_price": event.total_price,
            "notes": event.notes,
            "venue_name": getattr(event, "venue_name", None),
            "floor": getattr(event, "floor", None),
            "has_elevator": getattr(event, "has_elevator", False),
            "access_code": getattr(event, "access_code", None),
            "onsite_contact_name": getattr(event, "onsite_contact_name", None),
            "onsite_contact_phone": getattr(event, "onsite_contact_phone", None),
            "hall_owner_name": getattr(event, "hall_owner_name", None),
            "hall_owner_phone": getattr(event, "hall_owner_phone", None),
            "has_nearby_parking": getattr(event, "has_nearby_parking", False),
            "has_back_entrance": getattr(event, "has_back_entrance", False),
            "requires_carts": getattr(event, "requires_carts", False),
            "access_notes": getattr(event, "access_notes", None),
            "seating_sides": getattr(event, "seating_sides", None) or [],
            "dishware_type": getattr(event, "dishware_type", None) or ("כלים אמיתיים" if getattr(event, "is_real_dishes", False) else "חד פעמי"),
            "delivery_contents_notes": getattr(event, "delivery_contents_notes", None),
            "last_minute_items": getattr(event, "last_minute_items", None),
            "equipment_dropoff_location": getattr(event, "equipment_dropoff_location", None),
            "check_refrigerator": getattr(event, "check_refrigerator", False),
            "check_freezer": getattr(event, "check_freezer", False),
            "check_hot_plate": getattr(event, "check_hot_plate", False),
            "connect_gas": getattr(event, "connect_gas", False),
            "put_in_refrigerator": getattr(event, "put_in_refrigerator", False),
            "put_in_freezer": getattr(event, "put_in_freezer", False),
            "put_on_hot_plate": getattr(event, "put_on_hot_plate", False),
            "count_boxes": getattr(event, "count_boxes", False),
            "check_drinks": getattr(event, "check_drinks", False),
            "check_rolls": getattr(event, "check_rolls", False),
            "delivery_special_notes": getattr(event, "delivery_special_notes", None),
            "selected_delivery_note_template_ids": [note["template_id"] for note in delivery_notes],
            "delivery_notes": delivery_notes,
            "boxes": boxes,
            "total_boxes": total_boxes,
            "driver_texts": DocumentTextService(self.db).event_overrides(event.id),
            "created_at": event.created_at,
            "updated_at": event.updated_at,
            # חישובים אוטומטיים
            "waiter_count": self.calculations.waiter_count(event),
            "table_count": self.calculations.table_count(event),
            "dishes": dishes,
            "owners": owners,
            "tray_selections": trays,
            "calculation_settings": {
                "id": calc_settings.id,
                "event_id": calc_settings.event_id,
                "drinks_enabled": calc_settings.drinks_enabled,
                "drink_types": calc_settings.drink_types,
                "orange_flavored_mode": calc_settings.orange_flavored_mode,
                "rolls_enabled": calc_settings.rolls_enabled,
                "roll_splits": calc_settings.roll_splits,
                "table_shape": calc_settings.table_shape,
                "tablecloth_tool_id": calc_settings.tablecloth_tool_id,
                "use_rectangular_for_square": calc_settings.use_rectangular_for_square,
                "table_overrides": calc_settings.table_overrides,
                "event_tool_set_items": calc_settings.event_tool_set_items,
                "tablecloth_split": calc_settings.tablecloth_split,
                "tray_tablecloths": calc_settings.tray_tablecloths,
                "desserts_enabled": calc_settings.desserts_enabled,
                "other_drinks": calc_settings.other_drinks,
                "dish_order_quantities": calc_settings.dish_order_quantities,
                "full_setting": calc_settings.full_setting,
                "portions_per_guest": calc_settings.portions_per_guest,
                "table_setting": calc_settings.table_setting,
                "quantity_overrides": calc_settings.quantity_overrides,
                "extra_products": calc_settings.extra_products,
                "credit_card_enabled": calc_settings.credit_card_enabled,
                "credit_card_amount": calc_settings.credit_card_amount,
                "credit_card_installments": calc_settings.credit_card_installments,
                "credit_card_rate": calc_settings.credit_card_rate,
                "credit_card_vat_multiplier": calc_settings.credit_card_vat_multiplier,
            } if calc_settings else None,
            "has_calculation_snapshot": has_calc_snapshot,
            "warnings": self._response_warnings(event),
            **self._meals_response(event),
        }

    # ── meals: one event, several meals, each its own event row (user 2026-12-09) ──

    def _meal_root(self, event: Event) -> Event:
        root = event
        if event.parent_event_id:
            parent = self.db.query(Event).filter(Event.id == event.parent_event_id, Event.is_deleted == False).first()  # noqa: E712
            root = parent or event
        return root

    def _meal_group(self, event: Event) -> list[Event]:
        root = self._meal_root(event)
        children = self.db.query(Event).filter(Event.parent_event_id == root.id, Event.is_deleted == False).all()  # noqa: E712
        meals = [root] + [c for c in children if c.id != root.id]
        if event not in meals:
            meals.append(event)
        return sorted(meals, key=lambda e: ((e.date or datetime.min).date(), *self._event_time_sort_key(e)))

    @staticmethod
    def _meal_price(event: Event) -> float:
        return float(event.final_price if event.final_price is not None else (event.calculated_price or 0.0))

    def _has_more_meals(self, event_id: int) -> bool:
        if self._main_event_ids is not None:
            return event_id in self._main_event_ids
        return self.db.query(Event.id).filter(
            Event.parent_event_id == event_id, Event.is_deleted == False).first() is not None  # noqa: E712

    def _list_response(self, events: list[Event]) -> list[dict]:
        """Many events: find which of them have more meals once, not once per event."""
        self._main_event_ids = {row[0] for row in self.db.query(Event.parent_event_id).filter(
            Event.parent_event_id.isnot(None), Event.is_deleted == False).distinct()}  # noqa: E712
        try:
            return [self._build_response(e) for e in events]
        finally:
            self._main_event_ids = None

    def _meals_response(self, event: Event) -> dict:
        if not event.parent_event_id and not self._has_more_meals(event.id):
            return {"parent_event_id": event.parent_event_id, "meals": [], "meals_total_price": None}
        meals = self._meal_group(event)
        rows = []
        for meal in meals:
            template = self._template_for(str(meal.menu_type))
            rows.append({
                "id": meal.id, "name": meal.name, "menu_type": meal.menu_type,
                "menu_name": template.name if template else meal.menu_type,
                "status": meal.status.value if hasattr(meal.status, "value") else str(meal.status),
                "date": meal.date, "event_time": meal.event_time, "guest_count": meal.guest_count,
                "price": round(self._meal_price(meal), 2), "is_current": meal.id == event.id,
            })
        return {"parent_event_id": event.parent_event_id, "meals": rows,
                "meals_total_price": round(sum(r["price"] for r in rows if r["status"] != EventStatus.CANCELLED.value), 2)}

    _MEAL_COPY_SKIP = {"name", "menu_type", "date", "event_time", "hebrew_date", "guest_count", "owners",
                       "selected_delivery_note_template_ids", "boxes", "driver_texts", "notes"}

    def create_meal(self, event_id: int, data) -> dict:
        """Add another meal to an event: same client, place and dishware; its own menu and guests."""
        root = self._meal_root(self._get_or_404(event_id))
        template = self.menu_repo.get_template_by_type(data.menu_type)
        if not template:
            raise AppException(404, "התפריט לא נמצא")
        copied = {key: getattr(root, key) for key in EventCreate.model_fields
                  if key not in self._MEAL_COPY_SKIP and hasattr(root, key)}
        create = EventCreate(
            **copied,
            name=(data.name or "").strip() or f"{root.name} – {template.name}",
            menu_type=data.menu_type,
            date=data.date or root.date,
            event_time=data.event_time,
            hebrew_date=root.hebrew_date if not data.date else None,
            guest_count=data.guest_count or root.guest_count,
            owners=[EventOwnerCreate(name=o.name or "", phone=o.phone, email=o.email, order=o.order or 0)
                    for o in (root.owners or []) if (o.name or o.phone or o.email)],
        )
        created = self.create_event(create, known=known_contacts(root))
        meal = self._get_or_404(created["id"])
        meal.parent_event_id = root.id
        self.db.commit()
        logger.info(f"סעודה נוספת נוצרה: {meal.name} (ID={meal.id}) לאירוע {root.id}")
        return self._build_response(self.repo.get_with_relations(meal.id))

    # ── CRUD ──────────────────────────────────────────────────────────

    def get_events(self, **kwargs) -> tuple[list[dict], int]:
        self.complete_past_approved_events()
        events, total = self.repo.get_list(**kwargs)
        return self._list_response(events), total

    def get_event(self, event_id: int) -> dict:
        self.complete_past_approved_events()
        event = self._get_or_404(event_id)
        return self._build_response(event)

    def get_events_in_range(self, start: datetime, end: datetime) -> list[dict]:
        self.complete_past_approved_events()
        events = self.repo.get_in_range(start, end)
        return self._list_response(events)

    def create_event(self, data: EventCreate, known: set[str] = frozenset()) -> dict:
        check_contacts(data, known)
        menu_type_val = data.menu_type
        self._require_menu(menu_type_val)
        data.event_time = self._valid_time(data.event_time)
        template = self.menu_repo.get_template_by_type(menu_type_val)
        # Resolve base price from template
        base_price = template.base_price_per_guest if template else None
        real_dishes_extra = getattr(template, 'real_dishes_extra_per_guest', 0.0) if template else 0.0

        event_data = data.model_dump(exclude={"owners", "selected_delivery_note_template_ids", "boxes", "driver_texts"})
        if not event_data.get("dishware_type"):
            event_data["dishware_type"] = "כלים אמיתיים" if event_data.get("is_real_dishes") else "חד פעמי"

        db_event = Event(**event_data)
        self._sync_date_with_time(db_event)
        db_event.base_price_per_guest = base_price
        db_event.real_dishes_extra_per_guest = real_dishes_extra or 0.0
        db_event.calculated_price = 0.0
        db_event.final_price = None
        db_event.discount_percent = 0.0
        db_event.discount_amount = 0.0
        db_event.total_price = 0.0
        db_event.status = EventStatus.DRAFT

        self.repo.create(db_event)
        self.db.flush()
        self._recalculate_day_sequences(db_event.date)

        # Calculate initial price
        self._recalc_total(db_event)

        # Owners
        if data.owners:
            self.repo.replace_owners(db_event.id, data.owners)
        self._replace_delivery_notes(db_event.id, data.selected_delivery_note_template_ids)
        self._replace_boxes(db_event.id, data.boxes)
        DocumentTextService(self.db).replace_event_overrides(db_event.id, data.driver_texts)

        self.db.commit()
        self.db.refresh(db_event)

        self.audit.log("event", db_event.id, AuditAction.CREATED.value)
        self.db.commit()

        logger.info(f"אירוע נוצר: {db_event.name} (ID={db_event.id})")
        return self._build_response(self.repo.get_with_relations(db_event.id))

    def _ensure_not_changed_meanwhile(self, event: Event, expected: datetime | None) -> None:
        """The form names the version it was checked against. Another window or person saved since then →
        409, and the screen compares again instead of overwriting (user 2026-12-27)."""
        if expected is None:
            return
        if expected.tzinfo is not None:
            expected = expected.astimezone(timezone.utc).replace(tzinfo=None)
        # Claimed in the database, so of two saves that arrive together only one passes.
        won = self.db.query(Event).filter(Event.id == event.id, Event.updated_at == expected).update(
            {"updated_at": datetime.now(timezone.utc).replace(tzinfo=None)}, synchronize_session=False)
        if not won:
            self.db.rollback()
            raise AppException(409, "האירוע השתנה בינתיים בחלון אחר. לא נשמר כלום.")

    def update_event(self, event_id: int, data: EventUpdate) -> dict:
        event = self._get_or_404(event_id)
        check_contacts(data, known_contacts(event))
        update_data = data.model_dump(exclude_unset=True, exclude={"owners", "selected_delivery_note_template_ids", "boxes", "driver_texts"})
        self._ensure_not_changed_meanwhile(event, update_data.pop("expected_updated_at", None))
        old_date = event.date
        # The status has its own request, with its own rules (stock, reservations, price freeze).
        wanted_status = update_data.pop("status", None)
        if wanted_status is not None and not (wanted_status == getattr(event.status, "value", event.status)):
            raise AppException(422, "הסטטוס לא משתנה בעדכון הפרטים. יש לשנות אותו בשדה הסטטוס של האירוע.")
        # Only a changed value is checked, so an older event with a bad one can still be edited.
        if update_data.get("menu_type") and update_data["menu_type"] != str(event.menu_type):
            self._require_menu(update_data["menu_type"])
        if "event_time" in update_data and update_data["event_time"] != event.event_time:
            update_data["event_time"] = self._valid_time(update_data["event_time"])

        logger.info(f"🔧 Update event {event_id}: {update_data}")
        logger.info(f"📋 Owners in request: {data.owners}")

        # The UI sends the whole form, so only real changes count.
        frozen_fields = ("guest_count", "is_real_dishes", "is_morning_split", "menu_type")
        changed_frozen = [
            f for f in frozen_fields
            if f in update_data and update_data[f] != (str(event.menu_type) if f == "menu_type" else getattr(event, f, None))
        ]
        old_time = event.event_time
        if self._is_status(event, EventStatus.COMPLETED):
            new_day = update_data.get("date") or event.date
            if new_day.date() != event.date.date() or update_data.get("event_time", event.event_time) != event.event_time:
                raise AppException(400, "לא ניתן לשנות תאריך או שעה של אירוע שהסתיים (המלאי כבר ירד).")
        if "final_price" in update_data:
            self._ensure_price_open(event, update_data["final_price"])
        if changed_frozen:
            self._ensure_editable(event)
        menu_changed = "menu_type" in changed_frozen
        old_guests = event.guest_count
        old_total = event.calculated_price or 0

        self.repo.update(event, update_data)
        if "date" in update_data or "event_time" in update_data:
            if old_time and not event.event_time and "date" not in update_data:
                # The hour was erased: the date must not keep it (the form saves a date without an hour as noon).
                event.date = datetime.combine(event.date.date(), time(12))
            self._sync_date_with_time(event)
            if self._is_status(event, EventStatus.APPROVED) and event.date != old_date:
                self._move_reservations(event, old_date)

        if "guest_count" in changed_frozen:
            self._rescale_dish_units(event, old_guests)
            days = self.calculations.config()["events"]["guest_change_days"]
            left = (event.date.date() - datetime.now().date()).days if event.date else None
            if days and left is not None and 0 <= left <= days:
                when = "היום" if left == 0 else "מחר" if left == 1 else f"בעוד {left} ימים"
                self._op_warnings.setdefault(event.id, []).append(
                    f"מספר הסועדים שונה מ־{old_guests} ל־{event.guest_count}, והאירוע {when}. "
                    f"כדאי לוודא שההזמנות והקניות מתעדכנות.")

        if menu_changed:
            self._replace_dishes_after_menu_change(event)
            settings = self.calculations.get_settings(event.id, create=False)
            if settings:
                settings.portions_per_guest = None  # typed for the previous kind of menu
        if menu_changed and not self._is_status(event, EventStatus.APPROVED):
            # Approved events keep their approved prices (user decision Q046).
            template = self.menu_repo.get_template_by_type(str(event.menu_type))
            event.base_price_per_guest = template.base_price_per_guest if template else None
            event.real_dishes_extra_per_guest = (getattr(template, "real_dishes_extra_per_guest", 0.0) or 0.0) if template else 0.0

        sequence_dates = []
        if "date" in update_data and update_data["date"].date() != old_date.date():
            sequence_dates.append(old_date)
        if "date" in update_data or "event_time" in update_data:
            sequence_dates.append(event.date)

        if data.owners is not None:
            self.repo.replace_owners(event_id, data.owners)
        if data.selected_delivery_note_template_ids is not None:
            self._replace_delivery_notes(event_id, data.selected_delivery_note_template_ids)
        if data.boxes is not None:
            self._replace_boxes(event_id, data.boxes)
        DocumentTextService(self.db).replace_event_overrides(event_id, data.driver_texts)

        # Recalculate price if relevant fields changed
        if menu_changed or any(field in update_data for field in ['guest_count', 'is_real_dishes', 'is_morning_split', 'final_price']):
            self._recalc_total(event)
            new_total = event.calculated_price or 0
            if self._is_status(event, EventStatus.APPROVED) and round(new_total, 2) != round(old_total, 2):
                # Item 24 (2026-12-10): say plainly what changed — the per-guest price, not the total.
                bucket = self._op_warnings.setdefault(event.id, [])
                bucket[:] = [w for w in bucket if not w.startswith("האירוע מאושר:")]
                bucket.append(f"האירוע מאושר: המחיר לסועד נשמר כפי שאושר, הסכום עודכן מ־₪{old_total:,.0f} ל־₪{new_total:,.0f}. "
                              f"הכמויות והשריונים חושבו מחדש.")

        for sequence_date in sequence_dates:
            self._recalculate_day_sequences(sequence_date)

        self.audit.log("event", event_id, AuditAction.UPDATED.value)
        self.db.commit()
        return self._build_response(self.repo.get_with_relations(event_id))

    def _move_reservations(self, event: Event, old_date: datetime | None) -> None:
        """An approved event moved: its real tools are reserved on the new day, and what is short there is said."""
        self.calculations.move_reservations(event)
        if old_date and old_date.date() == event.date.date():
            return
        short = [f"{r.name} (חסר {math.ceil(r.shortage)})" for r in self.calculations.summarize(event).tool_requirements
                 if r.is_reusable and (r.shortage or 0) > 0]
        if short:
            self._op_warnings.setdefault(event.id, []).append(
                f"בתאריך החדש ({event.date:%d/%m/%Y}) חסרים כלים: {', '.join(short)}.")

    def preview_pricing(self, data) -> dict:
        """Event form summary bar: what saving these values would cost. Nothing is written."""
        from types import SimpleNamespace

        event = self._get_or_404(data.event_id) if data.event_id else None
        menu_type = data.menu_type or (str(event.menu_type) if event else None)
        template = self._template_for(menu_type) if menu_type else None
        approved = bool(event) and self._is_status(event, EventStatus.APPROVED)
        menu_changed = bool(event) and menu_type != str(event.menu_type)
        if event and (approved or not menu_changed):
            # Approved events keep their prices (Q046); unchanged menu keeps the event's own.
            base, real_extra = event.base_price_per_guest, event.real_dishes_extra_per_guest
        else:
            base = template.base_price_per_guest if template else None
            real_extra = (getattr(template, "real_dishes_extra_per_guest", 0.0) or 0.0) if template else 0.0
        dishes = [] if (not event or menu_changed) else list(event.dishes)
        probe = SimpleNamespace(
            id=event.id if event else None,
            guest_count=data.guest_count,
            base_price_per_guest=base,
            real_dishes_extra_per_guest=real_extra,
            is_real_dishes=data.is_real_dishes,
            dishes=dishes,
            tray_selections=list(event.tray_selections) if event else [],
            is_morning_split=getattr(event, "is_morning_split", False) if event else False,
            split_extra_charge=getattr(event, "split_extra_charge", None) if event else None,
            menu_type=menu_type,
            final_price=event.final_price if event else None,
            status=event.status if event else EventStatus.DRAFT,
        )
        parts = self._price_parts(probe)
        min_g = (template.min_guests if template and template.min_guests else MIN_GUESTS.get(menu_type, 1)) if menu_type else None
        warning = self._min_guests_warning(data.guest_count, menu_type, template) if menu_type else None
        warnings = [warning] if warning else []
        unusual = guest_limits.warning(self._guest_limit, data.guest_count)
        if unusual:
            warnings.append(unusual)
        if not base and menu_type:
            warnings.append(f"לתפריט '{menu_type}' לא הוגדר מחיר לסועד.")
        return {
            "estimated_total": sum(part["amount"] for part in parts),
            "parts": parts,
            "min_guests": min_g,
            "below_minimum": bool(warning),
            "dishes_to_remove": len(event.dishes) if (event and menu_changed) else 0,
            "prices_frozen": approved,
            "warnings": warnings,
        }

    def _ensure_price_open(self, event: Event, final_price: float | None) -> None:
        """The final price of a completed event is locked (user 2026-12-27)."""
        if self._is_status(event, EventStatus.COMPLETED) and final_price != event.final_price:
            raise AppException(400, "אי אפשר לשנות את המחיר הסופי של אירוע שהסתיים.")

    def update_final_price(self, event_id: int, final_price: float) -> dict:
        """Update only the final price of an event and recalculate discount."""
        event = self._get_or_404(event_id)
        self._ensure_price_open(event, final_price)

        event.final_price = final_price
        self._recalc_total(event)
        
        self.audit.log("event", event_id, AuditAction.UPDATED.value, {"final_price": final_price})
        self.db.commit()
        
        logger.info(f"מחיר סופי לאירוע {event_id} עודכן: {final_price}₪")
        return self._build_response(self.repo.get_with_relations(event_id))

    def change_status(self, event_id: int, new_status: str) -> dict:
        event = self._get_or_404(event_id)
        current = event.status.value if hasattr(event.status, "value") else str(event.status)

        allowed = ALLOWED_STATUS_TRANSITIONS.get(current, [])
        if new_status not in allowed:
            raise AppException(
                400,
                f"לא ניתן לשנות סטטוס מ-'{current}' ל-'{new_status}'. "
                f"מעברים מותרים: {', '.join(allowed) if allowed else 'אין'}",
            )

        event.status = new_status

        # Price snapshot on APPROVED. Approval also confirms the dish selection:
        # the UI never calls /dishes/finalize, so wizard dishes stay is_draft until here.
        if new_status == EventStatus.APPROVED.value:
            for ed in event.dishes:
                ed.is_draft = False
            self._snapshot_prices(event)
            calc_settings = self.calculations.get_settings(event.id, create=False)
            if calc_settings and calc_settings.desserts_enabled:
                DessertService(self.db).freeze(event.id)  # later changes in Settings don't touch this event
            self.calculations.snapshot_event(event)
            self._freeze_stock_plan(event)

        # Leaving APPROVED without completing: stock taken early ("before" timing) comes back.
        if current == EventStatus.APPROVED.value and new_status in (EventStatus.DRAFT.value, EventStatus.CANCELLED.value):
            if event.stock_deducted_at is not None:
                self._restore_inventory(event)
                self._op_warnings.setdefault(event.id, []).append("המלאי שכבר ירד לאירוע הוחזר למלאי.")

        # APPROVED → DRAFT reopens the event for editing: drop the frozen calculation,
        # dish price snapshots and tool reservations; they are rebuilt on re-approval.
        if new_status == EventStatus.DRAFT.value and current == EventStatus.APPROVED.value:
            self._clear_approval_snapshot(event)
            DessertService(self.db).unfreeze(event.id)
            if self.calculations.get_settings(event.id).desserts_enabled:
                self._recalc_total(event)  # a draft follows the desserts of Settings again
        
        # Inventory deduction on COMPLETED (only if was APPROVED and not taken yet)
        if new_status == EventStatus.COMPLETED.value and current == EventStatus.APPROVED.value:
            self._deduct_inventory(event)
            self.calculations.release_reservations(event.id)
        if new_status == EventStatus.CANCELLED.value:
            self.calculations.release_reservations(event.id)

        self.audit.log("event", event_id, AuditAction.STATUS_CHANGED.value, {"from": current, "to": new_status})
        self.db.commit()

        logger.info(f"סטטוס אירוע {event_id} שונה: {current} → {new_status}")
        # An event whose stock time already came (past date, or "before" timing) takes its stock on
        # the next events read (complete_past_approved_events); the approval check warned about it.
        return self._build_response(self.repo.get_with_relations(event_id))

    # User decision 2026-11-23: recipe (DishIngredient) and Dish.base_price describe ONE
    # dish unit that serves Dish.serving_size guests. EventDish.quantity = number of units
    # (wizard: ceil(guests / serving_size)). Never multiply it by guest_count again.
    # User 2026-12-27: when an order quantity was decided for the dish (sweet table, the menu's units per
    # guest, or typed), the recipe is prepared for that quantity and not for the guests.
    def _dish_units(self, event: Event, ed: EventDish, orders: dict[int, dict]) -> float:
        order = orders.get(ed.id)
        if not order:
            return ed.quantity or 0
        if order["product_id"]:
            return 0  # the prepared dish itself is a stock product and is taken as such, not its recipe too
        serving = (ed.dish.serving_size if ed.dish else None) or 1
        return self._whole_units(order["quantity"], serving, self.calculations.config(event))

    @staticmethod
    def _whole_units(portions, serving, config: dict) -> int:
        """Whole units of a dish by the rounding of Settings; something to serve never rounds to nothing."""
        units = rounded(number(portions) / number(serving), config["rounding"]["dishes"])
        return max(1, units) if portions else 0

    def _units_for_guests(self, dish: Dish | None, guests: int | None) -> int:
        serving = (dish.serving_size if dish else None) or 1
        return self._whole_units(max(1, guests or 0), serving, self.calculations.config())

    def _rescale_dish_units(self, event: Event, old_guests: int | None) -> None:
        """Guest count changed: every dish quantity follows it (user decision Q011)."""
        for ed in event.dishes:
            ed.quantity = self._units_for_guests(ed.dish, event.guest_count)

    def _warn_missing_serving_size(self, event: Event, dish: Dish) -> None:
        """Item 20: a dish without "serves how many" is counted as 1 unit per guest — say so."""
        if not dish.serving_size:
            message = (f"למנה '{dish.name}' לא הוגדר לכמה סועדים מנה אחת מספיקה; "
                       f"הכמות חושבה כיחידה אחת לכל סועד. כדאי להשלים בכרטיס המנה.")
            bucket = self._op_warnings.setdefault(event.id, [])
            if message not in bucket:
                bucket.append(message)

    @staticmethod
    def _min_guests_warning(guest_count: int, menu_type: str, template) -> str | None:
        # User decisions 2026-11-23: the menu's own min_guests wins (constants list only
        # when no MenuTemplate row); below the minimum is a warning, not a block (Q015).
        min_g = template.min_guests if template and template.min_guests else MIN_GUESTS.get(menu_type, 1)
        if (guest_count or 0) < min_g:
            return f"מתחת למינימום: לתפריט '{menu_type}' נדרשים {min_g} סועדים, הוזנו {guest_count}."
        return None

    def _ensure_kosher_match(self, event: Event, dish: Dish) -> None:
        """User decision 2026-11-30: dairy menu → dairy/parve dishes; meat menu → meat/parve."""
        template = self._template_for(event.menu_type) if event.menu_type else None
        if template and not is_dish_allowed_in_menu(template.kosher_type, dish.kosher_type):
            raise AppException(400, kosher_conflict_message(dish.name, dish.kosher_type, template.name, template.kosher_type))

    def _template_for(self, menu_type: str):
        if menu_type not in self._template_cache:
            self._template_cache[menu_type] = self.menu_repo.get_template_by_type(menu_type)
        return self._template_cache[menu_type]

    @staticmethod
    def _is_status(event: Event, status: EventStatus) -> bool:
        value = event.status.value if hasattr(event.status, "value") else str(event.status)
        return value == status.value

    def _replace_dishes_after_menu_change(self, event: Event) -> None:
        """Q029: changing the menu removes dishes chosen from the previous menu (UI warns first)."""
        removed = len(event.dishes)
        if removed:
            self.db.query(EventDish).filter(EventDish.event_id == event.id).delete()
            self.db.query(EventTraySelection).filter(EventTraySelection.event_id == event.id).delete()
            self.db.flush()
            self.db.expire(event, ["dishes", "tray_selections"])
            self._op_warnings.setdefault(event.id, []).append(f"התפריט הוחלף: הוסרו {removed} מנות מהתפריט הקודם.")

    def _clear_approval_snapshot(self, event: Event) -> None:
        self.db.query(EventCalculationSnapshot).filter(EventCalculationSnapshot.event_id == event.id).delete()
        for ed in event.dishes:
            ed.snapshot_base_price = None
            ed.snapshot_client_price = None
            # Back to draft so the wizard's replace (draft_only) can drop de-selected dishes.
            ed.is_draft = True
        for ts in event.tray_selections:
            ts.cost_per_tray = None  # cost follows the menu again until re-approval
        self.calculations.release_reservations(event.id)
        if event.stock_deducted_at is None:
            event.stock_plan = None

    def _ensure_editable(self, event: Event) -> None:
        """Q045: approved events may be edited with a warning; quantities and reservations
        are recalculated, approved prices stay. Completed events are closed (stock deducted)."""
        if self._is_status(event, EventStatus.COMPLETED):
            raise AppException(400, "לא ניתן לשנות אירוע שהסתיים (המלאי כבר הורד).")
        if self._is_status(event, EventStatus.APPROVED) and event.id not in self._approved_changed:
            self._approved_changed.add(event.id)
            self._op_warnings.setdefault(event.id, []).append(
                "האירוע מאושר: הכמויות והשריונים עודכנו, המחירים נשארו כפי שאושרו."
            )

    def _refresh_approved_snapshot(self, event: Event) -> None:
        """Re-freeze quantities/reservations after an approved event changed; keep prices."""
        self.db.flush()
        self.db.expire(event, ["dishes", "tray_selections"])
        for ed in event.dishes:
            if ed.snapshot_base_price is None and ed.dish:  # dish added after approval
                ed.snapshot_base_price = ed.dish.base_price
                ed.snapshot_client_price = ed.dish.client_price
        for ts in event.tray_selections:
            if ts.cost_per_tray is None:
                ts.cost_per_tray = tray_value(ts, "tray_cost")  # tray added after approval
        self.calculations.snapshot_event(event)
        if event.stock_deducted_at is None or (event.stock_plan or {}).get("deducted"):
            self._freeze_stock_plan(event)
            self._op_warnings.setdefault(event.id, []).extend(self.stock_warning(event))
        else:  # older event: what it took was not recorded, so there is no difference to compute
            self._op_warnings.setdefault(event.id, []).append(
                "המלאי של האירוע כבר ירד לפי הנתונים הקודמים. כדי לעדכן: 'החזר מלאי' ואז 'הורד מלאי שוב'."
            )

    def _snapshot_prices(self, event: Event):
        """Freeze dish/tray prices at finalization time."""
        for ed in event.dishes:
            dish = self.db.query(Dish).filter(Dish.id == ed.dish_id).first()
            if dish:
                ed.snapshot_base_price = dish.base_price
                ed.snapshot_client_price = dish.client_price
        for ts in event.tray_selections:
            ts.price_per_tray = tray_value(ts, "tray_price") or ts.price_per_tray
            cost = tray_value(ts, "tray_cost")
            if cost is not None:
                ts.cost_per_tray = cost
        self.db.flush()

    def _stock_movements(self, event: Event, verb: str = "עודכן") -> dict[int, float]:
        """product_id → amount (in the product's unit) that completing this event uses.
        One computation for deduct AND restore, so a restore returns exactly what was taken."""
        from app.services.unit_conversion_service import UnitConversionService
        conversion_svc = UnitConversionService(self.db)
        movements: dict[int, float] = {}
        # A dish's own calculation rule already covers that product for that dish
        # (replacement or same product): don't take the recipe line as well.
        covered = self.calculations.rule_covered_ingredients(event)
        orders = self.calculations.dish_orders(event)

        for ed in event.dishes:
            dish = self.db.query(Dish).filter(Dish.id == ed.dish_id).first()
            if not dish:
                continue
            multiplier = self._dish_units(event, ed, orders)
            if not multiplier:
                continue
            for ing in dish.ingredients:
                if not ing.product_id or ing.quantity is None or ing.unit is None:
                    continue  # amount missing in the recipe — nothing to move
                if (dish.id, ing.product_id) in covered:
                    continue
                product = self.db.query(Product).filter(Product.id == ing.product_id).first()
                if not product:
                    continue
                try:
                    amount = conversion_svc.calculate_inventory_deduction(
                        ingredient_quantity=ing.quantity * multiplier,
                        ingredient_unit=ing.unit,
                        product_unit=product.unit,
                        package_quantity=product.package_quantity or 1,
                    )
                except Exception as e:
                    logger.warning(f"Stock movement: no conversion for product {ing.product_id}: {e}")
                    self._op_warnings.setdefault(event.id, []).append(
                        f"המלאי של '{product.name}' לא {verb} (מנה '{dish.name}'): "
                        f"אין המרה מ-{ing.unit.value if hasattr(ing.unit, 'value') else ing.unit} ל-"
                        f"{product.unit.value if hasattr(product.unit, 'value') else product.unit}."
                    )
                    continue
                movements[ing.product_id] = movements.get(ing.product_id, 0.0) + amount

        for req in self.calculations.summarize(event).product_requirements:
            if req.product_id:
                movements[req.product_id] = movements.get(req.product_id, 0.0) + req.quantity
        return movements

    def _tool_movements(self, event: Event) -> dict[int, int]:
        """tool_id → whole units of DISPOSABLE tools that completing this event uses (user 2026-12-09).
        Real tools come back after the event: they are reserved, never deducted."""
        movements: dict[int, int] = {}
        for req in self.calculations.summarize(event).tool_requirements:
            if req.tool_id and (req.details or {}).get("disposable_cost"):
                movements[req.tool_id] = movements.get(req.tool_id, 0) + math.ceil(req.quantity or 0)
        return movements

    def _freeze_stock_plan(self, event: Event) -> None:
        """Approval freezes what the event will take (recipe as it is now), so editing a recipe
        later does not change an approved event's deduction."""
        self.db.flush()
        previous = event.stock_plan or {}
        held = bool(previous.get("held"))
        bucket = self._op_warnings.setdefault(event.id, [])
        before = len(bucket)
        products = self._stock_movements(event, "עודכן")
        tools = self._tool_movements(event)
        event.stock_plan = {
            "products": {str(k): round(v, 6) for k, v in products.items()},
            "tools": {str(k): int(v) for k, v in tools.items()},
            "warnings": bucket[before:],  # e.g. no unit conversion: shown again when stock is taken
            "frozen_at": datetime.now().isoformat(timespec="seconds"),
            **({"held": True} if held else {}),
            # Stock already taken: the plan is what the event needs now, "deducted" is what it took.
            **({"deducted": previous["deducted"]} if previous.get("deducted") else {}),
        }

    def _stock_difference(self, event: Event) -> tuple[dict[int, float], dict[int, int]]:
        """What the event needs now minus what already went down for it (negative = to give back).
        Empty when the stock is up to date, not taken yet, or an older event without a record."""
        plan = event.stock_plan or {}
        if event.stock_deducted_at is None or "products" not in plan or "products" not in (plan.get("deducted") or {}):
            return {}, {}
        needed_products, needed_tools = self._planned_movements(event)
        taken_products, taken_tools = self._planned_movements(event, "deducted")
        products = {key: round(needed_products.get(key, 0) - taken_products.get(key, 0), 4)
                    for key in needed_products.keys() | taken_products.keys()}
        tools = {key: needed_tools.get(key, 0) - taken_tools.get(key, 0)
                 for key in needed_tools.keys() | taken_tools.keys()}
        return {k: v for k, v in products.items() if v}, {k: v for k, v in tools.items() if v}

    def _stock_difference_rows(self, event: Event) -> list[dict]:
        products, tools = self._stock_difference(event)
        if not products and not tools:
            return []
        product_by_id, tool_by_id = self._lookup_by_ids(Product, products), self._lookup_by_ids(Tool, tools)
        rows = [{"name": product_by_id[key].name, "amount": amount,
                 "unit": getattr(product_by_id[key].unit, "value", product_by_id[key].unit)}
                for key, amount in products.items() if key in product_by_id]
        rows += [{"name": tool_by_id[key].name, "amount": amount, "unit": "יחידות"}
                 for key, amount in tools.items() if key in tool_by_id]
        return sorted(rows, key=lambda row: (row["amount"] < 0, row["name"]))

    def stock_warning(self, event: Event) -> list[str]:
        return [STOCK_OUTDATED] if any(self._stock_difference(event)) else []

    def update_stock(self, event_id: int) -> dict:
        """Take (or give back) only the difference between what the event needs now and what it took."""
        event = self._get_or_404(event_id)
        products, tools = self._stock_difference(event)
        # Two clicks at once: only the first one still finds the deduction it is based on.
        if not (products or tools) or not self._claim(
                event, Event.stock_deducted_at == event.stock_deducted_at, stock_deducted_at=datetime.now()):
            raise AppException(400, "המלאי של האירוע כבר מעודכן.")
        for product_id, amount in products.items():
            self._move_stock(Product, product_id, -amount)
        for tool_id, amount in tools.items():
            self._move_stock(Tool, tool_id, -amount)
        plan = dict(event.stock_plan or {})
        event.stock_plan = {**plan, "deducted": {
            "products": plan["products"], "tools": plan.get("tools") or {},
            "at": event.stock_deducted_at.isoformat(timespec="seconds"),
        }}
        self.audit.log("event", event_id, AuditAction.UPDATED.value, {
            "stock_updated": {str(k): v for k, v in products.items()},
            "tools_updated": {str(k): v for k, v in tools.items()}})
        self.db.commit()
        return {"success": True, "message": "המלאי עודכן לפי השינויים באירוע"}

    def _planned_movements(self, event: Event, key: str | None = None) -> tuple[dict[int, float], dict[int, int]]:
        """(products, tools) from the frozen plan (or its 'deducted' record); live recipe for older events."""
        plan = event.stock_plan or {}
        source = plan.get(key) if key else plan
        if source and "products" in source:
            return ({int(k): float(v) for k, v in (source.get("products") or {}).items()},
                    {int(k): int(v) for k, v in (source.get("tools") or {}).items()})
        return self._stock_movements(event, "עודכן" if key != "deducted" else "הוחזר"), self._tool_movements(event)

    def _deduct_inventory(self, event: Event) -> bool:
        """Deduct the event's stock use. Idempotent, also between simultaneous requests: only the
        one that marks the event (stock_deducted_at) deducts. False when it was already deducted."""
        if event.stock_deducted_at is not None or not self._claim(
                event, Event.stock_deducted_at.is_(None), stock_deducted_at=datetime.now()):
            logger.warning(f"Event {event.id}: stock already deducted at {event.stock_deducted_at}; skipped")
            return False
        products, tools = self._planned_movements(event)
        bucket = self._op_warnings.setdefault(event.id, [])
        bucket.extend(w for w in (event.stock_plan or {}).get("warnings") or [] if w not in bucket)
        for product_id, amount in products.items():
            # Q055: stock may go negative (shows what is missing); warn, don't floor at 0.
            product = self._move_stock(Product, product_id, -amount)
            if product:
                if product.quantity_in_stock < 0:
                    logger.warning(f"Negative stock after event {event.id}: {product.name} = {product.quantity_in_stock}")
                logger.info(
                    f"Inventory deduction for event {event.id}: "
                    f"Product {product_id} ({product.name}): now {product.quantity_in_stock} "
                    f"(deducted {amount} {product.unit.value if hasattr(product.unit, 'value') else product.unit})"
                )
        for tool_id, amount in tools.items():
            tool = self._move_stock(Tool, tool_id, -amount)  # like products (Q055): may go below 0
            if tool:
                logger.info(f"Inventory deduction for event {event.id}: disposable tool {tool_id} ({tool.name}) -{amount}")
        # New dict: SQLAlchemy JSON columns only notice reassignment.
        plan = {**(event.stock_plan or {}), "deducted": {
            "products": {str(k): round(v, 6) for k, v in products.items()},
            "tools": {str(k): int(v) for k, v in tools.items()},
            "at": event.stock_deducted_at.isoformat(timespec="seconds"),
        }}
        plan.pop("held", None)
        event.stock_plan = plan
        self.db.flush()
        return True

    def _restore_inventory(self, event: Event) -> tuple[dict, dict]:
        """Give back exactly what was deducted (the 'deducted' record), once."""
        if not self._claim(event, Event.stock_deducted_at.isnot(None), stock_deducted_at=None):
            return {}, {}
        products, tools = self._planned_movements(event, "deducted")
        for product_id, amount in products.items():
            self._move_stock(Product, product_id, amount)
        for tool_id, amount in tools.items():
            self._move_stock(Tool, tool_id, amount)
        plan = dict(event.stock_plan or {})
        plan.pop("deducted", None)
        event.stock_plan = plan or None
        self.db.flush()
        return products, tools

    def delete_event(self, event_id: int, restore_stock: bool = False) -> dict:
        """Frees the event's tools for other events. Stock it already took comes back only when asked.
        Its other meals stay: the earliest one becomes the main event."""
        event = self._get_or_404(event_id)
        event_date = event.date
        message = "האירוע נמחק בהצלחה"
        if restore_stock and event.stock_deducted_at is not None:
            self._restore_inventory(event)
            message += ", והמלאי שלו הוחזר"
        self.calculations.release_reservations(event_id)
        meals = [m for m in self._meal_group(event) if m.id != event_id] if not event.parent_event_id else []
        if meals:
            for meal in meals:
                meal.parent_event_id = None if meal is meals[0] else meals[0].id
            message += f". הסעודות האחרות נשארו, והאירוע הראשי הוא עכשיו '{meals[0].name}'"
        self.repo.soft_delete(event)
        self._recalculate_day_sequences(event_date)
        self.audit.log("event", event_id, AuditAction.DELETED.value, {"restored_stock": bool(restore_stock)})
        self.db.commit()
        return {"success": True, "message": message}

    # ── dishes ────────────────────────────────────────────────────────

    def add_dish_to_event(self, event_id: int, data: EventDishCreate) -> dict:
        event = self._get_or_404(event_id)
        self._ensure_editable(event)
        dish = self.db.query(Dish).filter(Dish.id == data.dish_id).first()
        if not dish:
            raise AppException(404, "מנה לא נמצאה")
        self._ensure_kosher_match(event, dish)
        self._warn_missing_serving_size(event, dish)

        ed = EventDish(
            event_id=event_id,
            dish_id=data.dish_id,
            sub_meal_id=data.sub_meal_id,
            category_id=data.category_id,
            quantity=data.quantity or self._units_for_guests(dish, event.guest_count),
            is_upgrade=data.is_upgrade,
            is_gift=data.is_gift,
            serving_mode=data.serving_mode,
            extra_charge=data.extra_charge,
            notes=data.notes,
        )
        self.repo.add_dish(ed)
        self.db.flush()
        self.db.refresh(event)
        self._recalc_total(event)
        self.db.commit()
        return self.get_event(event_id)

    def update_event_dish(self, event_id: int, dish_id: int, data: EventDishUpdate, event_dish_id: int | None = None) -> dict:
        ed = (self.db.query(EventDish).filter_by(id=event_dish_id, event_id=event_id, dish_id=dish_id).first()
              if event_dish_id is not None else self.repo.get_event_dish(event_id, dish_id))
        if not ed:
            raise AppException(404, "המנה לא נמצאה באירוע")
        self._ensure_editable(self._get_or_404(event_id))
        for k, v in data.model_dump(exclude_unset=True).items():
            if hasattr(ed, k):
                setattr(ed, k, v)
        if 'serving_mode' in data.model_fields_set:
            from app.models.calculation import EventDishServingSelection
            self.db.query(EventDishServingSelection).filter(
                EventDishServingSelection.event_id == event_id,
                EventDishServingSelection.dish_id == dish_id,
                EventDishServingSelection.set_type == 'serving').delete()
        event = self._get_or_404(event_id)
        self._recalc_total(event)
        self.db.commit()
        return self.get_event(event_id)

    def remove_dish_from_event(self, event_id: int, dish_id: int) -> dict:
        ed = self.repo.get_event_dish(event_id, dish_id)
        if not ed:
            raise AppException(404, "המנה לא נמצאה באירוע")
        self._ensure_editable(self._get_or_404(event_id))
        self.repo.remove_dish(ed)
        self.db.query(EventTraySelection).filter_by(event_id=event_id, dish_id=dish_id).delete()  # its trays go with it
        event = self._get_or_404(event_id)
        self._recalc_total(event)
        self.db.commit()
        return {"success": True, "message": "המנה הוסרה מהאירוע"}

    def bulk_save_dishes(self, event_id: int, dishes_data: list[EventDishCreate], is_draft: bool = True, replace: bool = False) -> dict:
        event = self._get_or_404(event_id)
        self._ensure_editable(event)
        if replace:
            self.repo.bulk_delete_dishes(event_id, draft_only=is_draft)

        saved = []
        for dd in dishes_data:
            dish = self.db.query(Dish).filter(Dish.id == dd.dish_id).first()
            if not dish:
                continue
            # Item 22: the same dish may sit in two categories — each (dish, category) is its own row.
            existing = (self.db.query(EventDish)
                        .filter(EventDish.event_id == event_id, EventDish.dish_id == dd.dish_id,
                                EventDish.category_id.is_(None) if dd.category_id is None else EventDish.category_id == dd.category_id)
                        .first())
            if not existing:
                # Only new dishes are checked, so older drafts that already mix stay editable.
                self._ensure_kosher_match(event, dish)
            self._warn_missing_serving_size(event, dish)
            quantity = dd.quantity or self._units_for_guests(dish, event.guest_count)
            if existing:
                existing.quantity = quantity
                existing.notes = dd.notes
                existing.is_draft = is_draft
                existing.sub_meal_id = dd.sub_meal_id
                existing.category_id = dd.category_id
                existing.is_upgrade = dd.is_upgrade
                existing.is_gift = dd.is_gift
                existing.serving_mode = dd.serving_mode
                existing.extra_charge = dd.extra_charge
                saved.append(existing)
            else:
                ed = EventDish(
                    event_id=event_id, dish_id=dd.dish_id,
                    sub_meal_id=dd.sub_meal_id, category_id=dd.category_id,
                    quantity=quantity, is_upgrade=dd.is_upgrade,
                    is_gift=dd.is_gift,
                    serving_mode=dd.serving_mode,
                    extra_charge=dd.extra_charge, notes=dd.notes,
                    is_draft=is_draft,
                )
                self.repo.add_dish(ed)
                saved.append(ed)

        self._recalc_total(event)
        self.db.commit()
        self.db.expire(event, ["dishes"])
        self._op_warnings.setdefault(event.id, []).extend(self._quota_warnings(event))
        return {"success": True, "message": f"נשמרו {len(saved)} מנות", "count": len(saved),
                "warnings": self._op_warnings.pop(event.id, [])}

    def finalize_drafts(self, event_id: int) -> dict:
        event = self._get_or_404(event_id)
        drafts = self.repo.get_event_dishes(event_id, draft_only=True)
        for d in drafts:
            d.is_draft = False
        self._recalc_total(event)
        self.db.commit()
        return {"success": True, "message": f"אושרו {len(drafts)} מנות"}

    # ── trays ─────────────────────────────────────────────────────────

    def add_tray(self, event_id: int, data: EventTrayCreate) -> dict:
        event = self._get_or_404(event_id)
        self._ensure_editable(event)
        dish = self.db.query(Dish).filter(Dish.id == data.dish_id).first()
        if not dish:
            raise AppException(404, "מנה לא נמצאה")
        self._ensure_kosher_match(event, dish)

        tray = EventTraySelection(
            event_id=event_id, dish_id=data.dish_id,
            category_id=data.category_id, tray_count=data.tray_count,
            notes=data.notes,
        )
        self.repo.add_tray(tray)
        self.db.flush()
        self.db.expire(event, ["tray_selections"])
        tray.price_per_tray = tray_value(tray, "tray_price")
        self._recalc_total(event)
        self.db.commit()
        return self.get_event(event_id)

    def set_dish_trays(self, event_id: int, dish_id: int, tray_count: int) -> dict:
        """How many trays of a dish that was chosen for the event; 0 = not counted in trays."""
        event = self._get_or_404(event_id)
        ed = next((d for d in event.dishes if d.dish_id == dish_id), None)
        if not ed:
            raise AppException(404, "המנה לא נבחרה באירוע")
        tray = next((t for t in event.tray_selections if t.dish_id == dish_id), None)
        if tray and not tray_count:
            self.remove_tray(event_id, tray.id)
            return self.get_event(event_id)
        if tray:
            return self.update_tray(event_id, tray.id, EventTrayUpdate(tray_count=tray_count))
        if not tray_count:
            return self.get_event(event_id)
        return self.add_tray(event_id, EventTrayCreate(dish_id=dish_id, category_id=ed.category_id, tray_count=tray_count))

    def update_tray(self, event_id: int, tray_id: int, data: EventTrayUpdate) -> dict:
        tray = self.repo.get_tray(tray_id)
        if not tray or tray.event_id != event_id:
            raise AppException(404, "מגש לא נמצא באירוע")
        self._ensure_editable(self._get_or_404(event_id))
        for k, v in data.model_dump(exclude_unset=True).items():
            if hasattr(tray, k):
                setattr(tray, k, v)
        event = self._get_or_404(event_id)
        self._recalc_total(event)
        self.db.commit()
        return self.get_event(event_id)

    def remove_tray(self, event_id: int, tray_id: int) -> dict:
        tray = self.repo.get_tray(tray_id)
        if not tray or tray.event_id != event_id:
            raise AppException(404, "מגש לא נמצא באירוע")
        self._ensure_editable(self._get_or_404(event_id))
        self.repo.remove_tray(tray)
        event = self._get_or_404(event_id)
        self._recalc_total(event)
        self.db.commit()
        return {"success": True, "message": "המגש הוסר"}

    # ── morning split ────────────────────────────────────────────────

    def approval_check(self, event_id: int) -> dict:
        """Shown before approving (user 2026-12-10): real-tool shortages on the date, food/drink
        shortages, and whether approving will take the stock (and close the event) right away.
        Warnings only — the caterer may still approve (renting, buying later)."""
        event = self._get_or_404(event_id)
        summary = self.calculations.summarize(event, use_snapshot=False)
        # Food and disposables that other approved events will still take are not free for this one.
        promised_products, promised_tools = self._promised_stock(event)
        tool_shortages = []
        for row in summary.tool_requirements:
            if not row.tool_id:
                continue
            available = max(0, (row.available_after_reservations or 0) - (0 if row.is_reusable else promised_tools.get(row.tool_id, 0)))
            shortage = max(0, row.quantity - available)
            if shortage <= 0:
                continue
            tool_shortages.append({
                "name": row.name, "needed": row.quantity, "available": available,
                "shortage": shortage, "kind": "אמיתי (משוריין לתאריך)" if row.is_reusable else "חד פעמי",
            })
        food_shortages = []
        for item in self.get_shopping_list(event_id)["items"]:
            available = max(0.0, (item.get("quantity_in_stock") or 0) - promised_products.get(item.get("product_id"), 0))
            shortage = round(item["quantity"] - available, 4)
            if shortage > 0:
                food_shortages.append({"name": item["name"], "needed": item["quantity"], "available": round(available, 4),
                                       "shortage": shortage, "unit": item["unit"]})
        timing = stock_timing.get_timing(self.db)
        now = datetime.now()
        messages = []
        if not event.dishes and not event.tray_selections:
            messages.append("לא נבחרו מנות לאירוע.")
        start = stock_timing.event_start(event)
        due = stock_timing.deduction_due_at(event, timing)
        close = stock_timing.completion_due_at(event, timing)
        if start and start < now:
            messages.append("תאריך ושעת האירוע כבר עברו.")
        if due and due <= now:
            messages.append("מועד הורדת המלאי כבר הגיע: באישור המלאי של האירוע יירד מיד"
                            + (" והאירוע ייסגר ('הסתיים')." if close and close <= now else "."))
        no_recipe = sorted({ed.dish.name for ed in event.dishes if ed.dish and not ed.dish.ingredients})
        quota_warnings = self._quota_warnings(event)
        return {
            "event_id": event_id,
            "tool_shortages": tool_shortages,
            "food_shortages": food_shortages,
            "timing_messages": messages,
            "dishes_without_recipe": no_recipe,
            "quota_warnings": quota_warnings,
            "stock_rule": stock_timing.describe(timing),
            "has_issues": bool(tool_shortages or food_shortages or messages or quota_warnings),
        }

    def _promised_stock(self, event: Event) -> tuple[dict[int, float], dict[int, int]]:
        """What other approved events are going to take and have not taken yet."""
        products: dict[int, float] = {}
        tools: dict[int, int] = {}
        others = self.db.query(Event).filter(
            Event.is_deleted == False, Event.status == EventStatus.APPROVED,  # noqa: E712
            Event.stock_deducted_at.is_(None), Event.id != event.id).all()
        for other in others:
            other_products, other_tools = self._planned_movements(other)
            for key, amount in other_products.items():
                products[key] = products.get(key, 0) + amount
            for key, amount in other_tools.items():
                tools[key] = tools.get(key, 0) + amount
        return products, tools

    def restore_stock(self, event_id: int) -> dict:
        """Return stock taken by the event — once, and only what was taken."""
        event = self._get_or_404(event_id)
        if event.stock_deducted_at is None:
            raise AppException(400, "לא ירד מלאי לאירוע הזה, או שהמלאי כבר הוחזר.")
        restorations, tool_restorations = self._restore_inventory(event)
        message = "המלאי הוחזר"
        if self._is_status(event, EventStatus.APPROVED):
            event.stock_plan = {**(event.stock_plan or {}), "held": True}
            message = "המלאי הוחזר. הוא לא יירד שוב לבד; כשמוכנים, לוחצים 'הורד מלאי'."
        self.audit.log("event", event_id, AuditAction.UPDATED.value,
                       {"restored_stock": {str(k): v for k, v in restorations.items()},
                        "restored_tools": {str(k): v for k, v in tool_restorations.items()}})
        self.db.commit()
        return {"success": True, "message": message}

    def deduct_stock(self, event_id: int) -> dict:
        """'הורד מלאי שוב': take the stock of an approved/completed event whose stock is not taken."""
        event = self._get_or_404(event_id)
        if not (self._is_status(event, EventStatus.APPROVED) or self._is_status(event, EventStatus.COMPLETED)):
            raise AppException(400, "אפשר להוריד מלאי רק לאירוע מאושר או שהסתיים.")
        if event.stock_deducted_at is not None:
            raise AppException(400, "המלאי של האירוע כבר ירד.")
        # Manual "הורד מלאי" (usually after a restore and a recipe fix): use the dishes and recipes as they are now.
        self._freeze_stock_plan(event)
        if not self._deduct_inventory(event):
            raise AppException(400, "המלאי של האירוע כבר ירד.")
        self.audit.log("event", event_id, AuditAction.UPDATED.value, {"stock_deducted": True, "manual": True})
        self.db.commit()
        return {"success": True, "message": "המלאי ירד"}

    def toggle_morning_split(self, event_id: int, split: bool) -> dict:
        event = self._get_or_404(event_id)
        if bool(event.is_morning_split) != bool(split):
            self._ensure_editable(event)
        event.is_morning_split = split
        if split:
            # Find split charge from Shabbat morning sub-meal
            from app.models.menu import MenuSubMeal
            sm = (
                self.db.query(MenuSubMeal)
                .filter(MenuSubMeal.is_splittable == True)  # noqa: E712
                .first()
            )
            event.split_extra_charge = sm.split_extra_charge if sm else 0
        else:
            event.split_extra_charge = None

        self._recalc_total(event)
        self.db.commit()
        return self.get_event(event_id)

    # ── price calculation ─────────────────────────────────────────────

    def _price_parts(self, event) -> list[dict]:
        """Pricing lines of an event (also used for the form's live preview on a stand-in object)."""
        guests = event.guest_count or 0
        parts: list[dict] = []

        # Base price per guest
        if event.base_price_per_guest:
            parts.append({"label": "מחיר תפריט", "per_guest": event.base_price_per_guest, "quantity": guests,
                          "amount": event.base_price_per_guest * guests})

        # Upgrade charges from dishes (e.g., salmon, steak)
        upgrades = sum(ed.extra_charge for ed in event.dishes if not ed.is_gift and ed.is_upgrade and ed.extra_charge)
        if upgrades:
            parts.append({"label": "תוספות שדרוג", "per_guest": upgrades, "quantity": guests, "amount": upgrades * guests})

        # Real dishes extra charge (תוספת כלים אמיתיים)
        real_dishes_extra = getattr(event, 'real_dishes_extra_per_guest', 0.0) or 0.0
        if getattr(event, 'is_real_dishes', False) and real_dishes_extra:
            parts.append({"label": "כלים אמיתיים", "per_guest": real_dishes_extra, "quantity": guests,
                          "amount": real_dishes_extra * guests})

        setting = self.calculations.setting_charge(event) if event.menu_type else None
        if setting:
            parts.append(setting)

        # Tray costs
        trays = sum(ts.price_per_tray * ts.tray_count for ts in event.tray_selections if ts.price_per_tray)
        if trays:
            parts.append({"label": "מגשים", "amount": trays})

        # Morning split charge
        if getattr(event, 'is_morning_split', False) and getattr(event, 'split_extra_charge', None):
            parts.append({"label": "פיצול בוקר", "per_guest": event.split_extra_charge, "quantity": guests,
                          "amount": event.split_extra_charge * guests})

        calculation_settings = self.calculations.get_settings(event.id, create=False) if event.id else None
        # Desserts, priced as chosen in Settings (user 2026-12-26)
        desserts = DessertService(self.db).charge(event.id, calculation_settings, guests)
        if desserts and desserts["amount"]:
            part = {"label": "קינוחים", "amount": desserts["amount"]}
            if desserts["per_guest"]:
                part.update(per_guest=desserts["per_guest"], quantity=guests)
            parts.append(part)

        # Credit-card clearing is a client charge. It is calculated once on the
        # explicit credit amount; when "all price" is selected, on the agreed final price
        # (user 2026-12-28) or on the event base total.
        if calculation_settings and calculation_settings.credit_card_enabled:
            credit_base = calculation_settings.credit_card_amount
            if credit_base is None:
                credit_base = event.final_price
            if credit_base is None:
                credit_base = sum(part["amount"] for part in parts)
            parts.append({"label": "עמלת אשראי", "kind": "credit_fee",
                          "amount": self.calculations.clearing_fee(event, credit_base, calculation_settings)})
        return parts

    def _recalc_total(self, event: Event):
        """Recalculate all pricing fields for an event."""
        parts = self._price_parts(event)
        total = sum(part["amount"] for part in parts)
        # User 2026-12-07: the credit-card fee is ADDED on top of the price, so the agreed
        # final price is compared with the price before the fee.
        before_fee = sum(part["amount"] for part in parts if part.get("kind") != "credit_fee")

        # Update calculated price
        event.calculated_price = total
        event.total_price = total  # legacy field

        # Calculate discount if final_price is set
        final_price = getattr(event, 'final_price', None)
        if final_price is not None and before_fee > 0:
            discount_amount = before_fee - final_price
            discount_percent = (discount_amount / before_fee) * 100
            event.discount_amount = max(0.0, discount_amount)  # No negative discount
            event.discount_percent = max(0.0, discount_percent)
        else:
            event.discount_amount = 0.0
            event.discount_percent = 0.0

        if event.id in self._approved_changed:
            self._refresh_approved_snapshot(event)

    # ── desserts (user 2026-12-26) ────────────────────────────────────

    def set_desserts(self, event_id: int, data):
        """The event's desserts: on/off, which ones, and typed quantities. Returns the calculation summary."""
        event = self._get_or_404(event_id)
        self._ensure_editable(event)
        settings = self.calculations.get_settings(event.id)
        if data.enabled and not settings.desserts_enabled:
            self.calculations.enable_desserts(event.id)
        settings.desserts_enabled = data.enabled
        service = DessertService(self.db)
        stored = service.choice(event.id)
        service.set_choice(
            event.id,
            data.selected_ids if "selected_ids" in data.model_fields_set else stored.get("selected"),
            data.quantities if "quantities" in data.model_fields_set
            else {int(key): value for key, value in (stored.get("quantities") or {}).items()},
            data.enabled,
            data.set_id if "set_id" in data.model_fields_set else stored.get("set_id"))
        old_total = event.calculated_price or 0
        self._recalc_total(event)  # an approved event is re-frozen here
        self.db.commit()
        summary = self.calculations.summarize(event, use_snapshot=False)
        if self._is_status(event, EventStatus.APPROVED):
            new_total = event.calculated_price or 0
            changed = round(new_total, 2) != round(old_total, 2)
            summary.warnings = [
                f"האירוע מאושר: הסכום עודכן מ־₪{old_total:,.0f} ל־₪{new_total:,.0f} והכמויות חושבו מחדש." if changed
                else "האירוע מאושר: הכמויות עודכנו, המחיר לא השתנה.", *self.stock_warning(event), *summary.warnings]
        return summary

    def save_dessert_config(self, data) -> dict:
        """Settings: the new rules reach every draft with desserts; approved events keep theirs."""
        service = DessertService(self.db)
        config = service.save_config(data)
        drafts = service.draft_events_with_desserts()
        for event in drafts:
            self._recalc_total(event)
        self.db.commit()
        return {**config, "updated_drafts": len(drafts)}

    # ── the numbers of the calculations (user 2026-12-27) ─────────────

    def save_calculation_config(self, payload: dict | None, menu_links: dict[int, str] | None = None) -> dict:
        """Settings: the new numbers reach every draft; approved events keep the numbers of their approval.
        payload None = back to the defaults."""
        service = CalculationConfigService(self.db)
        before = service.get()
        old_vat = vat_multiplier(before)
        links = LinkResolver(self.db)
        for row in [*(payload or {}).get("fixed_items", []), *(payload or {}).get("garnishes", []),
                    *((payload or {}).get("drinks") or {}).get("items", []),
                    *({"name": name, **((payload or {}).get(section) or {})} for section, name in (("rolls", "לחמניות"), ("crackers", "מציות")))]:
            links.check(row)
        if payload is not None:
            alive = {row.id for row in self.db.query(Dish.id).filter(Dish.is_deleted == False)}  # noqa: E712
            for row in payload["sweet_dishes"]:
                row["dish_ids"] = [dish_id for dish_id in row["dish_ids"] if dish_id in alive]
        config = service.save(payload) if payload is not None else service.reset()
        service.link_menus(menu_links or {})
        TableSettingService(self.db).drop_missing_rows()
        self.calculations = EventCalculationService(self.db)
        new_vat = vat_multiplier(config)
        drafts = self.db.query(Event).filter(Event.is_deleted == False, Event.status == EventStatus.DRAFT).all()  # noqa: E712
        for event in drafts:
            if config["rounding"]["dishes"] != before["rounding"]["dishes"]:
                for ed in event.dishes:  # a quantity typed by hand stays
                    serving, portions = (ed.dish.serving_size if ed.dish else None) or 1, max(1, event.guest_count or 0)
                    if ed.quantity == self._whole_units(portions, serving, before):
                        ed.quantity = self._whole_units(portions, serving, config)
            settings = self.calculations.get_settings(event.id, create=False)
            if settings and new_vat != old_vat and round(settings.credit_card_vat_multiplier or 0, 6) == old_vat:
                settings.credit_card_vat_multiplier = new_vat  # a rate typed in one event stays
            self._recalc_total(event)
        self.db.commit()
        return {**service.view(), "updated_drafts": len(drafts)}

    # ── shopping list ─────────────────────────────────────────────────

    def get_shopping_list(self, event_id: int) -> dict:
        """
        חישוב רשימת קניות לאירוע.

        1. סוכם את כל הכמויות הנדרשות לפי מוצר
        2. ממיר ליחידות של המוצר (למשל כפיות → ליטר)
        3. מחסיר מהמלאי הקיים
        4. מחשב כמה חבילות צריך לקנות
        """
        from app.services.unit_conversion_service import UnitConversionService
        from app.utils.app_logging import logger

        event = self._get_or_404(event_id)
        conv_svc = UnitConversionService(self.db)

        # שלב 1: אגירת כמויות גולמיות לפי מוצר
        # key = product_id or name
        # value = { product, raw_quantities: [(ing_qty * multiplier, ing_unit)], ... }
        raw_items: dict[str, dict] = {}
        covered = self.calculations.rule_covered_ingredients(event)
        orders = self.calculations.dish_orders(event)

        for ed in event.dishes:
            dish = self.db.query(Dish).filter(Dish.id == ed.dish_id).first()
            if not dish:
                continue
            multiplier = self._dish_units(event, ed, orders)
            if not multiplier:
                continue
            for ing in dish.ingredients:
                if ing.product_id and (dish.id, ing.product_id) in covered:
                    continue
                if ing.quantity is None or ing.unit is None:
                    continue  # amount missing in the recipe (flagged in Dish.notes)
                # Group by product when linked (ingredient rows usually have no free-text name).
                key = f"product:{ing.product_id}" if ing.product_id else (ing.name or "ללא שם")
                if key not in raw_items:
                    prod = None
                    if ing.product_id:
                        prod = self.db.query(Product).filter(Product.id == ing.product_id).first()
                    raw_items[key] = {
                        "product_id": ing.product_id,
                        "name": (prod.name if prod else None) or ing.name or "רכיב ללא שם",
                        "product": prod,
                        "quantities": [],  # [(total_qty, unit_enum)]
                    }
                ing_unit = ing.unit if hasattr(ing.unit, "value") else ing.unit
                raw_items[key]["quantities"].append(
                    (ing.quantity * multiplier, ing_unit)
                )

        # שלב 2: לכל מוצר — המרה ליחידת המוצר, חישוב מלאי וחבילות
        items: list[ShoppingListItem] = []
        total_price = 0.0

        for key, data in raw_items.items():
            prod = data["product"]
            product_id = data["product_id"]
            name = data["name"]

            # יחידת היעד = יחידת המוצר (אם קיים), אחרת יחידת המרכיב
            if prod:
                target_unit = prod.unit  # UnitType enum
                target_unit_str = target_unit.value if hasattr(target_unit, "value") else str(target_unit)
                cat = prod.category.value if hasattr(prod.category, "value") else str(prod.category)
                pkg_qty = prod.package_quantity if prod.package_quantity and prod.package_quantity > 0 else None
                stock = prod.quantity_in_stock or 0.0
                price_per_unit = product_unit_price(prod) or 0.0
            else:
                # אין מוצר מקושר — נשתמש ביחידת המרכיב הראשון
                first_unit = data["quantities"][0][1]
                target_unit = first_unit
                target_unit_str = first_unit.value if hasattr(first_unit, "value") else str(first_unit)
                cat = None
                pkg_qty = None
                stock = 0.0
                price_per_unit = 0.0

            # סיכום הכמויות — המרה ליחידת היעד
            total_qty = 0.0
            unconverted: dict[str, float] = {}
            for qty, unit in data["quantities"]:
                if unit == target_unit:
                    total_qty += qty
                else:
                    try:
                        converted, _ = conv_svc.convert(qty, unit, target_unit)
                        total_qty += converted
                    except Exception as e:
                        # Never add e.g. 3 cloves as 3 kg: keep the amount in its own unit on a separate line.
                        logger.warning(
                            f"Shopping list: failed to convert {qty} {unit} → {target_unit} for '{name}': {e}"
                        )
                        unit_str = unit.value if hasattr(unit, "value") else str(unit)
                        unconverted[unit_str] = unconverted.get(unit_str, 0.0) + qty

            for unit_str, qty in unconverted.items():
                items.append(ShoppingListItem(
                    product_id=None,
                    name=name,
                    quantity=round(qty, 4),
                    unit=unit_str,
                    category=cat,
                    estimated_price=0.0,
                    need_to_buy_quantity=round(qty, 4),
                    packages_to_buy=math.ceil(qty),
                    source_type="unconverted",
                    formula_label=f"אין המרה מ-{unit_str} ל-{target_unit_str}; יש להגדיר המרה בהגדרות",
                ))
            if not total_qty and unconverted:
                continue

            # חישוב כמות לקניה (חיסור מלאי)
            need_to_buy = max(0.0, total_qty - stock)

            # חישוב חבילות לקניה
            if pkg_qty and pkg_qty > 0 and need_to_buy > 0:
                packages = math.ceil(need_to_buy / pkg_qty)
            elif need_to_buy > 0:
                packages = math.ceil(need_to_buy)  # אם אין גודל אריזה
            else:
                packages = 0

            # מחיר משוער — מבוסס על כמות לקניה
            est_price = price_per_unit * need_to_buy
            total_price += est_price

            items.append(ShoppingListItem(
                product_id=product_id,
                name=name,
                quantity=round(total_qty, 4),
                unit=target_unit_str,
                category=cat,
                estimated_price=round(est_price, 2),
                package_quantity=pkg_qty,
                quantity_in_stock=round(stock, 4),
                need_to_buy_quantity=round(need_to_buy, 4),
                packages_to_buy=packages,
            ))

        calc_summary = self.calculations.summarize(event)
        for req in calc_summary.product_requirements:
            items.append(ShoppingListItem(
                product_id=req.product_id,
                name=req.name,
                quantity=req.quantity,
                unit=req.unit,
                category=req.category or product_categories.heading(req.source_type, bool((req.details or {}).get("order_quantity"))),
                estimated_price=req.estimated_price,
                package_quantity=req.package_quantity,
                quantity_in_stock=req.available_in_stock,
                need_to_buy_quantity=req.need_to_buy_quantity,
                packages_to_buy=req.packages_to_buy,
                source_type=req.source_type,
                formula_label=req.formula_label,
                raw_quantity=req.raw_quantity,
            ))

        items = self._merge_shopping_items(items)
        self._add_reserve(event, items)
        # Price follows the MERGED need-to-buy. Each part used to subtract the whole stock on
        # its own, so a merged item could need 10 units yet cost 0.
        products = self._lookup_by_ids(Product, [item.product_id for item in items])
        for item in items:
            prod = products.get(item.product_id)
            prod_unit = (prod.unit.value if hasattr(prod.unit, "value") else str(prod.unit)) if prod else None
            if prod and item.unit == prod_unit:
                item.estimated_price = round((product_unit_price(prod) or 0) * item.need_to_buy_quantity, 2)
        total_price = sum(item.estimated_price for item in items)

        return ShoppingListResponse(
            event_id=event_id,
            event_name=event.name,
            items=items,
            total_estimated_price=round(total_price, 2),
        ).model_dump()

    # ── serving dishes list ───────────────────────────────────────────

    def _add_reserve(self, event: Event, items: list[ShoppingListItem]) -> None:
        """The spare percent of Settings: only what to buy grows, never what leaves the stock."""
        percent = float(self.calculations.config(event)["shopping"]["reserve_percent"] or 0)
        if not percent:
            return
        for item in items:
            wanted = item.quantity * (1 + percent / 100)
            if float(item.quantity).is_integer():
                wanted = math.ceil(round(wanted, 6))
            item.need_to_buy_quantity = max(0, round(wanted - item.quantity_in_stock, 4))
            item.packages_to_buy = math.ceil(item.need_to_buy_quantity / (item.package_quantity or 1))

    def _merge_shopping_items(self, items: list[ShoppingListItem]) -> list[ShoppingListItem]:
        """Merge regular ingredients and calculated requirements for the same product."""
        merged: dict[tuple, ShoppingListItem] = {}
        for item in items:
            key = (item.product_id or 0, item.name.strip().lower(), item.unit)
            if key not in merged:
                merged[key] = item.model_copy(deep=True)
                continue
            current = merged[key]
            current.quantity = round(current.quantity + item.quantity, 4)
            current.raw_quantity = round(
                (current.raw_quantity if current.raw_quantity is not None else current.quantity - item.quantity)
                + (item.raw_quantity if item.raw_quantity is not None else item.quantity),
                4,
            )
            current.need_to_buy_quantity = max(0, round(current.quantity - current.quantity_in_stock, 4))
            if current.package_quantity and current.package_quantity > 0:
                current.packages_to_buy = math.ceil(current.need_to_buy_quantity / current.package_quantity)
            elif current.need_to_buy_quantity > 0:
                current.packages_to_buy = math.ceil(current.need_to_buy_quantity)
            current.estimated_price = round(current.estimated_price + item.estimated_price, 2)
            sources = [part for part in [current.source_type, item.source_type] if part]
            current.source_type = ",".join(dict.fromkeys(sources)) or "dish_ingredient"
            formulas = [part for part in [current.formula_label, item.formula_label] if part]
            current.formula_label = " + ".join(dict.fromkeys(formulas)) or None
        return list(merged.values())

    def get_equipment_list(self, event_id: int) -> dict:
        """Get calculated serving, packaging, tablecloth and manual tool requirements."""
        event = self._get_or_404(event_id)
        summary = self.calculations.summarize(event)
        items = [
            EquipmentListItem(
                tool_id=req.tool_id,
                name=req.name,
                quantity=req.quantity,
                category=req.category or "כלי הגשה",
                available_in_stock=req.available_in_stock,
                need_to_buy=req.need_to_buy_quantity,
                source_type=req.source_type,
                formula_label=req.formula_label,
                raw_quantity=req.raw_quantity,
                is_reusable=req.is_reusable,
                reserved_quantity=req.reserved_quantity,
                available_after_reservations=req.available_after_reservations,
                shortage=req.shortage,
            )
            for req in summary.tool_requirements
        ]
        return EquipmentListResponse(
            event_id=event_id,
            event_name=event.name,
            items=items,
        ).model_dump()

