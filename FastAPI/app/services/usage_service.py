"""Where a product / dish / tool / menu is still used, checked before it is deleted (item 11, 2026-12-26).

Deleting something that is in use left recipes, kits and open events pointing at a missing row, so it is
refused with a message that says where it is used. Completed and cancelled events never block a delete.
"""
from __future__ import annotations

from typing import Iterable

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.enums import EventStatus
from app.models.calculation import (
    DishCalculationRule, DishServingSet, DishServingSetItem, EventCalculationSettings, EventManualToolRow,
    ServingTemplate, ServingTemplateItem,
)
from app.models.dish import Dish, DishIngredient, ServingDish
from app.models.event import Event, EventDish, EventTraySelection
from app.models.menu import MenuCategory, MenuTemplate
from app.services.calculation_config import CalculationConfigService
from app.services.dessert_service import DessertService
from app.services.table_setting_service import TableSettingService
from app.utils.errors import ConflictError

OPEN_STATUSES = (EventStatus.DRAFT, EventStatus.APPROVED)
SHOWN_NAMES = 4


class UsageService:
    def __init__(self, db: Session):
        self.db = db

    # ── helpers ───────────────────────────────────────────────────────
    @staticmethod
    def _part(names: Iterable[str], one: str, many: str) -> str | None:
        """'5 מנות (א, ב, ג, ד ועוד 1)'; None when nothing uses it."""
        unique = sorted({(n or "ללא שם").strip() for n in names})
        if not unique:
            return None
        shown = ", ".join(unique[:SHOWN_NAMES])
        more = f" ועוד {len(unique) - SHOWN_NAMES}" if len(unique) > SHOWN_NAMES else ""
        return f"{one if len(unique) == 1 else f'{len(unique)} {many}'} ({shown}{more})"

    def _open_events(self):
        return self.db.query(Event).filter(Event.is_deleted == False, Event.status.in_(OPEN_STATUSES))  # noqa: E712

    def _event_part(self, events: Iterable[Event]) -> str | None:
        return self._part([e.name for e in events], "אירוע פתוח", "אירועים פתוחים")

    def _dish_names(self, dish_ids: Iterable[int]) -> list[str]:
        ids = set(dish_ids)
        if not ids:
            return []
        return [d.name for d in self.db.query(Dish).filter(Dish.id.in_(ids), Dish.is_deleted == False)]  # noqa: E712

    def has_open_events(self) -> bool:
        return self._open_events().first() is not None

    # ── usage per kind (with_settings=False leaves out the rows of Settings) ─────────────────────────────────────────────────
    def product(self, product_id: int, with_settings: bool = True) -> list[str]:
        ids = {r.dish_id for r in self.db.query(DishIngredient.dish_id).filter(DishIngredient.product_id == product_id)}
        ids |= {r.dish_id for r in self.db.query(DishCalculationRule.dish_id).filter(
            DishCalculationRule.is_active == True,  # noqa: E712
            or_(DishCalculationRule.product_id == product_id,
                DishCalculationRule.replaces_ingredient_product_id == product_id))}
        rolls = []
        for settings in self.db.query(EventCalculationSettings).filter(EventCalculationSettings.roll_splits.isnot(None)):
            if any(isinstance(row, dict) and row.get("product_id") == product_id for row in settings.roll_splits or []):
                rolls.append(settings.event_id)
        events = self._open_events().filter(Event.id.in_(rolls)).all() if rolls else []
        desserts = [i["name"] for i in DessertService(self.db).get_config()["items"]
                    if i.get("product_id") == product_id] if with_settings else []
        return [p for p in (self._part(self._dish_names(ids), "מנה", "מנות"), self._event_part(events),
                            self._part(desserts, "קינוח בהגדרות", "קינוחים בהגדרות"),
                            *(self._settings_parts("product_id", product_id) if with_settings else [])) if p]

    def _settings_parts(self, field: str, value: int) -> list[str | None]:
        """The rows of Settings (services/settings_links.py) that point at this product, tool, dish or menu."""
        config = CalculationConfigService(self.db).get()

        def names(rows) -> list[str]:
            return [row["name"] for row in rows if row.get(field) == value or value in (row.get(field + "s") or [])]

        breads = [{"name": name, **config[section]} for section, name in (("rolls", "לחמניות"), ("crackers", "מציות"))]
        return [self._part(names(config["fixed_items"]), "פריט קבוע בהגדרות", "פריטים קבועים בהגדרות"),
                self._part(names(config["garnishes"]), "תוספת בהגדרות", "תוספות וסלטים בהגדרות"),
                self._part(names(config["drinks"]["items"]), "משקה בהגדרות", "משקאות בהגדרות"),
                self._part(names(breads), "שורה בהגדרות", "שורות בהגדרות")]

    def dish(self, dish_id: int, with_settings: bool = True) -> list[str]:
        events = self._open_events().filter(or_(
            Event.id.in_(self.db.query(EventDish.event_id).filter(EventDish.dish_id == dish_id)),
            Event.id.in_(self.db.query(EventTraySelection.event_id).filter(EventTraySelection.dish_id == dish_id)),
        )).all()
        return [p for p in (self._event_part(events), *(self._settings_parts("dish_id", dish_id) if with_settings else [])) if p]

    def tool(self, tool_id: int, with_settings: bool = True) -> list[str]:
        kits = [t.name for t in self.db.query(ServingTemplate).join(ServingTemplateItem).filter(
            ServingTemplateItem.tool_id == tool_id, ServingTemplate.is_deleted == False)]  # noqa: E712
        # A set linked to a kit reads its tools from the kit, so its own rows do not count.
        dish_ids = {r.dish_id for r in self.db.query(DishServingSet.dish_id).join(DishServingSetItem).filter(
            DishServingSetItem.tool_id == tool_id, DishServingSet.template_id.is_(None))}
        dish_ids |= {r.dish_id for r in self.db.query(ServingDish.dish_id).filter(ServingDish.tool_id == tool_id)}
        table_settings = TableSettingService(self.db)
        settings_sets = table_settings.names_using_tool(tool_id)
        event_ids = table_settings.events_using_tool(tool_id) | {r.event_id for r in self.db.query(EventManualToolRow.event_id).filter(EventManualToolRow.tool_id == tool_id)}
        for settings in self.db.query(EventCalculationSettings).filter(or_(
                EventCalculationSettings.tablecloth_tool_id == tool_id,
                EventCalculationSettings.event_tool_set_items.isnot(None))):
            if settings.tablecloth_tool_id == tool_id or any(
                    isinstance(row, dict) and row.get("tool_id") == tool_id for row in settings.event_tool_set_items or []):
                event_ids.add(settings.event_id)
        events = self._open_events().filter(Event.id.in_(event_ids)).all() if event_ids else []
        return [p for p in (
            self._part(kits, "ערכת הגשה", "ערכות הגשה"),
            self._part(self._dish_names(dish_ids), "מנה", "מנות"),
            self._part(settings_sets, "סט כלים לסועד", "סטים של כלים לסועד"),
            self._event_part(events),
            *(self._settings_parts("tool_id", tool_id) if with_settings else []),
        ) if p]

    def menu(self, template: MenuTemplate, with_settings: bool = True) -> list[str]:
        # events.menu_type holds the menu's name (or its older menu_type key)
        events = self._open_events().filter(Event.menu_type.in_([template.name, template.menu_type])).all()
        return [p for p in (self._event_part(events), *(self._settings_parts("menu_id", template.id) if with_settings else [])) if p]

    def categories(self, category_ids: Iterable[int]) -> list[str]:
        ids = list(category_ids)
        if not ids:
            return []
        events = self._open_events().filter(or_(
            Event.id.in_(self.db.query(EventDish.event_id).filter(EventDish.category_id.in_(ids))),
            Event.id.in_(self.db.query(EventTraySelection.event_id).filter(EventTraySelection.category_id.in_(ids))),
        )).all()
        return [p for p in (self._event_part(events),) if p]

    def sub_meal(self, sub_meal_id: int) -> list[str]:
        return self.categories(r.id for r in self.db.query(MenuCategory.id).filter(MenuCategory.sub_meal_id == sub_meal_id))


def ensure_unused(name: str, usage: list[str], hint: str) -> None:
    """409 with the places that still use it, e.g. 'אי אפשר למחוק את "קמח": בשימוש ב־3 מנות (…)'."""
    if usage:
        raise ConflictError(f'אי אפשר למחוק את "{name}". בשימוש: {"; ".join(usage)}. {hint}')


def bulk_delete_message(deleted: int, blocked: list[str]) -> str:
    message = f"נמחקו {deleted} פריטים"
    if blocked:
        shown = ", ".join(blocked[:SHOWN_NAMES]) + (f" ועוד {len(blocked) - SHOWN_NAMES}" if len(blocked) > SHOWN_NAMES else "")
        message += f". {len(blocked)} לא נמחקו כי הם בשימוש: {shown}"
    return message
