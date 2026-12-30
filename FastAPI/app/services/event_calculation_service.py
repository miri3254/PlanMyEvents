"""Central event calculation engine."""

from __future__ import annotations

import math
from types import SimpleNamespace
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.enums import EventStatus, ToolSubCategory
from app.models.calculation import (
    DishCalculationRule,
    DishServingSet,
    DishTypeServingTemplate,
    EventCalculationSettings,
    EventCalculationSnapshot,
    EventDishServingSelection,
    EventManualToolRow,
    ServingTemplate,
    ToolReservation,
)
from app.models.dish import Dish
from app.models.event import Event, EventDish, EventTraySelection
from app.models.product import Product
from app.core.enums import UnitType
from app.services.cost_rules import product_unit_price
from app.services import dessert_rules
from app.services.calculation_config import (
    CalculationConfigService, LEGACY, ROUND_LABELS, SWEET_LIST_PORTIONS, fixed_quantity,
    matches, menu_row, merged, number, per_guest, rounded, text,
)
from app.services.dessert_service import DessertService
from app.services.drink_rules import drink_quantity
from app.services.plain_words import SET_PLACE, amount, every, sweet_part, with_old_labels
from app.services.unit_conversion_service import UnitConversionService
from app.services.table_setting_rules import GROUP_LABELS, group_for, item_quantity, profile_keys
from app.services.table_setting_service import TableSettingService
from app.core.dish_types import TRAY
from app.services import tray_tablecloths
from app.services.tablecloth_rules import calculate_tablecloths, LEGACY_PROFILES
from app.services.roll_rules import calculate_rolls
from app.services.workbook_rules import calculate_preset, clearing_fee, clearing_rate, presets, vat_multiplier
from app.repositories.menu_repo import MenuRepository
from app.models.tool import Tool
from app.utils.errors import AppException
from app.schemas.calculation import (
    CalculationCharge,
    CalculationRequirement,
    EventCalculationSettingsUpdate,
    EventCalculationSummary,
    FixedItemRow,
)


# Rows counted in a unit of their own, converted to the stock unit of their product. Drinks and crackers are
# linked only to a product of the right unit.
CONVERTED_SOURCES = ("workbook", "salad_garnish", "dessert", "fixed_item", "extra_product", "meat", "custom_product",
                     "rolls", "sweet_hot", "dish_order")

TABLE_SHAPE_LABELS = {"square": "מרובע", "round": "עגול", "rectangle": "מלבן"}


def tablecloth_rows(split: dict | None, main_shape: str) -> list[dict]:
    """Rows {shape, quantity, mode: add|replace, name?}. Converts the pre-2026-11-30 format
    {"rectangle": n, "square": m, "extra": [...]} (a full split of the total) to rows."""
    split = split or {}
    if "rows" in split:
        rows = []
        for row in split.get("rows") or []:
            shape = row.get("shape") if row.get("shape") in TABLE_SHAPE_LABELS else main_shape
            rows.append({"shape": shape, "quantity": int(row.get("quantity") or 0),
                         "mode": "replace" if row.get("mode") == "replace" else "add", "name": (row.get("name") or "").strip()})
        return rows
    rows = [{"shape": key, "quantity": int(split.get(key) or 0), "mode": "replace", "name": ""}
            for key in ("rectangle", "square") if key != main_shape and int(split.get(key) or 0) > 0]
    rows += [{"shape": main_shape, "quantity": int(row.get("quantity") or 0), "mode": "add",
              "name": str(row.get("name") or "מפה נוספת").strip()} for row in split.get("extra") or []]
    return rows
BASIS_LABELS = {"table": "לכל שולחן", "event": "לאירוע", "guest": "לכל סועד", "dish_unit": "לכל יחידה של המנה",
                "place_setting": "לכל סועד", "serving_group": "לכל שולחן"}


def is_tray_dish(dish) -> bool:
    return bool(dish) and dish.dish_type == TRAY


def tray_value(tray: EventTraySelection, field: str):
    """tray_price / tray_cost / tray_quantity / tray_packaging: the dish's own in the menu, else its category's."""
    category = tray.category
    if category is None:
        return None
    mapping = next((m for m in category.dish_mappings if m.dish_id == tray.dish_id and not m.is_deleted), None)
    value = getattr(mapping, field, None) if mapping else None
    return value if value is not None else getattr(category, field, None)


class EventCalculationService:
    def __init__(self, db: Session):
        self.db = db
        self._live_config: dict | None = None
        self.conversions = UnitConversionService(db)
        self._templates: dict[str, Any] | None = None  # the menus already read, while one event is summarized

    def _template(self, event: Event):
        """The event's menu. One summary asks for it dozens of times, so it is read once."""
        if self._templates is None:
            return MenuRepository(self.db).get_template_by_type(event.menu_type)
        if event.menu_type not in self._templates:
            self._templates[event.menu_type] = MenuRepository(self.db).get_template_by_type(event.menu_type)
        return self._templates[event.menu_type]

    # ── the numbers ───────────────────────────────────────────────────

    def config(self, event: Event | None = None) -> dict:
        """The calculation numbers of this event: Settings as they are now for a draft, as they were at
        approval for an approved event (calculation_config.py)."""
        if event is not None and getattr(event, "id", None) and self._is_approved_or_later(event):
            rows = dict(self.db.query(EventCalculationSnapshot.calculation_type, EventCalculationSnapshot.payload).filter(
                EventCalculationSnapshot.event_id == event.id,
                EventCalculationSnapshot.calculation_type.in_(("config", "formula_trace"))).all())
            if rows.get("config"):
                return {**merged(rows["config"]), "setting_charged": rows["config"].get("setting_charged"),
                        "table_setting_view": rows["config"].get("table_setting_view"),
                        "menu_link": rows["config"].get("menu_link") or self._traced_link(rows.get("formula_trace"))}
            if rows:  # approved before the numbers were editable
                return {**LEGACY, "menu_link": self._traced_link(rows.get("formula_trace"))}
        if self._live_config is None:
            self._live_config = CalculationConfigService(self.db).get()
        return self._live_config

    def convert(self, quantity: float, source_unit: str, target_unit: str) -> float | None:
        """By the conversions of Settings; None when no conversion leads from one unit to the other."""
        if source_unit == target_unit:
            return quantity
        if self.conversions.is_free_counted(source_unit, target_unit):
            return quantity
        try:
            return self.conversions.convert(float(quantity), source_unit, target_unit)[0]
        except AppException:
            return None

    @staticmethod
    def _traced_link(trace) -> dict | None:
        """The row an event was approved with, for approvals that did not keep it: from the saved formulas."""
        row = next((row for row in trace or [] if row.get("profile") and row.get("menu_template_id")), None)
        # A split Shabbat was reached from the Shabbat row, so its own key does not say what the menu was linked to.
        return {"menu_id": row["menu_template_id"], "row": row["profile"]} if row and row["profile"] != "shabbat_split" else None

    def typed_quantity(self, event: Event, key: str) -> float | None:
        settings = self.get_settings(event.id, create=False) if getattr(event, "id", None) else None
        return ((settings.quantity_overrides if settings else None) or {}).get(key)

    def get_settings(self, event_id: int, create: bool = True) -> EventCalculationSettings | None:
        settings = (
            self.db.query(EventCalculationSettings)
            .filter(EventCalculationSettings.event_id == event_id)
            .first()
        )
        if not settings and create:
            settings = EventCalculationSettings(
                event_id=event_id,
                drink_types={item["key"]: True for item in self.config()["drinks"]["items"]},
                credit_card_vat_multiplier=vat_multiplier(self.config()),
                # User 2026-12-10: desserts are added only when "קינוחים לאירוע" is ticked.
                desserts_enabled=False,
            )
            self.db.add(settings)
            self.db.flush()
        return settings

    def update_settings(self, event_id: int, data: EventCalculationSettingsUpdate) -> EventCalculationSettings:
        settings = self.get_settings(event_id, create=True)
        payload = data.model_dump(exclude_unset=True)
        if payload.get("desserts_enabled") and not settings.desserts_enabled:
            self.enable_desserts(event_id)
        if payload.get("credit_card_installments"):
            limit = self.config(self.db.get(Event, event_id))["fees"]["max_installments"]
            payload["credit_card_installments"] = min(payload["credit_card_installments"], limit)
        if "table_setting" in payload and payload["table_setting"] == settings.table_setting:
            payload.pop("table_setting")  # the screen sends everything; a set deleted since then is no reason to refuse
        if "table_setting" in payload:
            payload["table_setting"] = TableSettingService(self.db).clean_event_setting(payload["table_setting"])
            if payload["table_setting"]:
                payload["event_tool_set_items"] = None  # the older way to do the same; only one of them counts
        for name in ("quantity_overrides", "dish_order_quantities"):
            if payload.get(name):  # an emptied field goes back to the calculation
                payload[name] = {key: value for key, value in payload[name].items() if value is not None}
        for key, value in payload.items():
            if hasattr(settings, key):
                setattr(settings, key, value)
        self.db.flush()
        return settings

    def enable_desserts(self, event_id: int) -> None:
        """Desserts added to an already approved event use, and keep, the Settings of that moment."""
        event = self.db.get(Event, event_id)
        if event and getattr(event.status, "value", event.status) == EventStatus.APPROVED.value:
            DessertService(self.db).freeze(event_id)

    def replace_manual_tools(self, event_id: int, rows: list[Any]) -> None:
        payloads = []
        for row in rows:
            payload = row.model_dump() if hasattr(row, "model_dump") else dict(row)
            if payload.get('tool_id'):
                tool = self.db.get(Tool, payload['tool_id'])
                if not tool or tool.is_deleted:
                    raise AppException(422, 'הכלי אינו קיים במלאי')
                payload['is_reusable'] = self._tool_is_reusable(tool)
                payload['name'] = tool.name
            elif not (payload.get('name') or '').strip():
                raise AppException(422, 'יש לבחור כלי או להזין שם')
            payloads.append(payload)
        self.db.query(EventManualToolRow).filter(EventManualToolRow.event_id == event_id).delete()
        for payload in payloads:
            self.db.add(EventManualToolRow(event_id=event_id, **payload))
        self.db.flush()

    def replace_serving_selections(self, event_id: int, selections: list[Any]) -> None:
        for selection in selections:
            payload = selection.model_dump() if hasattr(selection, "model_dump") else dict(selection)
            if payload.get("set_id") and not self.db.query(DishServingSet).filter(
                DishServingSet.id == payload["set_id"], DishServingSet.dish_id == payload["dish_id"],
                DishServingSet.set_type == payload.get("set_type", "serving")
            ).first():
                raise AppException(422, "אפשרות ההגשה אינה שייכת למנה")
        self.db.query(EventDishServingSelection).filter(EventDishServingSelection.event_id == event_id).delete()
        for selection in selections:
            payload = selection.model_dump() if hasattr(selection, "model_dump") else dict(selection)
            self.db.add(EventDishServingSelection(event_id=event_id, **payload))
        self.db.flush()

    def summarize(self, event: Event, use_snapshot: bool = True) -> EventCalculationSummary:
        outer, self._templates = self._templates, {} if self._templates is None else self._templates
        try:
            return self._summarize(event, use_snapshot)
        finally:
            self._templates = outer

    def _summarize(self, event: Event, use_snapshot: bool) -> EventCalculationSummary:
        settings = self.get_settings(event.id, create=True)
        snapshots = self._snapshots(event.id)
        frozen = use_snapshot and self._is_approved_or_later(event) and snapshots
        order_rows = [CalculationRequirement(**row) for row in snapshots.get("product_requirements", [])] if frozen else self._calculate_dish_orders(event, settings, [])
        operational_summary = self._operational_summary(event, settings, self.orders_in(event, order_rows))
        if use_snapshot and self._is_approved_or_later(event) and snapshots:
            status = event.status.value if hasattr(event.status, "value") else str(event.status)
            live = status == EventStatus.APPROVED.value
            # Quantities stay frozen. While the event is still upcoming (approved), stock and
            # shortage figures are live; after completion they stay as frozen (stock already taken).
            # Disposable cost stays as approved (the snapshot's estimated_price).
            frozen_tools = self._price_disposable_tools(
                self._refresh_tool_stock(event, with_old_labels(snapshots.get("tool_requirements", [])), live), reprice=False)
            self._add_disposable_cost(operational_summary, frozen_tools)
            self._add_dessert_cost(operational_summary, snapshots.get("formula_trace", []))
            return EventCalculationSummary(
                event_id=event.id,
                event_name=event.name,
                settings=settings,
                has_approved_snapshot=True,
                fixed_items=self.fixed_items(event),
                table_setting=self._table_setting_view(event),
                desserts=DessertService(self.db).event_summary(event, settings),
                **operational_summary,
                product_requirements=self._refresh_product_stock(with_old_labels(snapshots.get("product_requirements", []), self.config(event)["garnishes"]), live),
                tool_requirements=frozen_tools,
                charge_requirements=with_old_labels(snapshots.get("charge_requirements", [])),
                warnings=snapshots.get("warnings", []),
                formula_trace=snapshots.get("formula_trace", []),
            )

        product_requirements: list[CalculationRequirement] = []
        tool_requirements: list[CalculationRequirement] = []
        charges: list[CalculationCharge] = []
        warnings: list[str] = []
        trace: list[dict[str, Any]] = []

        product_requirements.extend(self._calculate_drinks(event, settings, trace, warnings))
        product_requirements.extend(self._calculate_crackers(event, warnings))
        product_requirements.extend(self._calculate_fixed_items(event))
        product_requirements.extend(self._calculate_extra_products(settings))
        product_requirements.extend(self._calculate_desserts(event, settings, trace, warnings))
        product_requirements.extend(self._calculate_other_drinks(settings))
        product_requirements.extend(self._calculate_rolls(event, settings, trace, warnings))
        product_requirements.extend(self._calculate_dish_rules(event, settings, trace, warnings))
        tool_requirements.extend(self._calculate_table_settings(event, warnings))
        tool_requirements.extend(self._calculate_serving_sets(event, settings, trace, warnings))
        tool_requirements.extend(self._tray_leftovers(event))
        tool_requirements.extend(self._calculate_tablecloths(event, settings, trace, warnings))
        tool_requirements.extend(self._calculate_event_tool_set_tools(event, settings, trace))
        tool_requirements.extend(self._manual_tools(event, trace))
        tool_requirements.extend(self._calculate_fixed_tools(event, warnings))
        charges.extend(self._calculate_credit_card_fee(event, settings, trace))

        product_requirements.extend(self._calculate_dish_orders(event, settings, trace, warnings))

        product_requirements = self._apply_overrides(self._enrich_product_requirements(product_requirements), settings)
        warnings.extend(row.details["unit_warning"] for row in product_requirements if (row.details or {}).get("unit_warning"))
        tool_requirements = self._price_disposable_tools(
            self._apply_overrides(self._enrich_tool_requirements(event, tool_requirements), settings))
        self._add_disposable_cost(operational_summary, tool_requirements)
        self._add_dessert_cost(operational_summary, trace)

        return EventCalculationSummary(
            event_id=event.id,
            event_name=event.name,
            settings=settings,
            has_approved_snapshot=False,
            fixed_items=self.fixed_items(event),
                table_setting=self._table_setting_view(event),
            desserts=DessertService(self.db).event_summary(event, settings),
            **operational_summary,
            product_requirements=product_requirements,
            tool_requirements=tool_requirements,
            charge_requirements=charges,
            warnings=warnings,
            formula_trace=trace,
        )

    def _price_disposable_tools(self, rows: list[CalculationRequirement], reprice: bool = True) -> list[CalculationRequirement]:
        """User 2026-12-09: disposable tools are a production cost (whole units × unit price, the unit
        price coming from the package price) and are bought in whole packages. Real tools cost nothing
        here: the client pays a per-guest surcharge for them."""
        ids = {row.tool_id for row in rows if row.tool_id}
        tools = {t.id: t for t in self.db.query(Tool).filter(Tool.id.in_(ids)).all()} if ids else {}
        for row in rows:
            tool = tools.get(row.tool_id)
            if not tool or row.is_reusable or tool.sub_category != ToolSubCategory.DISPOSABLE:
                continue
            package = max(1, tool.package_quantity or 1)
            row.package_quantity = package
            row.packages_to_buy = math.ceil((row.shortage or 0) / package) if row.shortage else 0
            if reprice:
                row.estimated_price = round(math.ceil(row.quantity or 0) * (tool.price_per_unit or 0), 2)
            row.details = {**(row.details or {}), "disposable_cost": True}
        return rows

    @classmethod
    def _add_dessert_cost(cls, summary: dict[str, Any], trace: list[dict[str, Any]]) -> None:
        """User 2026-12-27: what the desserts cost the caterer is a production cost, also when the client
        pays for them inside the menu price. Read from the trace, so an approved event keeps its cost."""
        cost = round(sum(row.get("cost") or 0 for row in trace if row.get("type") == "desserts"), 2)
        summary["desserts_cost"] = cost
        cls._add_to_production_cost(summary, cost)

    @staticmethod
    def _add_to_production_cost(summary: dict[str, Any], cost: float) -> None:
        if cost:
            summary["production_cost"] = round((summary.get("production_cost") or 0) + cost, 2)
            revenue = summary.get("revenue")
            summary["estimated_profit"] = round(revenue - summary["production_cost"], 2) if revenue else None

    @classmethod
    def _add_disposable_cost(cls, summary: dict[str, Any], rows: list[CalculationRequirement]) -> None:
        cost = round(sum(row.estimated_price or 0 for row in rows if (row.details or {}).get("disposable_cost")), 2)
        summary["disposable_tools_cost"] = cost
        cls._add_to_production_cost(summary, cost)

    def _operational_summary(self, event: Event, settings: EventCalculationSettings | None, orders: dict[int, dict[str, Any]]) -> dict[str, Any]:
        waiter_count = self.waiter_count(event)
        table_count = self.table_count(event)
        production_cost = self._calculate_production_cost(event, orders)
        revenue = self.revenue_before_fee(event, settings)
        estimated_profit = round(revenue - production_cost, 2) if production_cost is not None and revenue else None
        config = self.config(event)
        return {
            "menu_row": self.menu_row_view(event),
            "waiter_count": waiter_count,
            "table_count": table_count,
            "computed_waiter_count": self.waiter_count(event, typed=False),
            "computed_table_count": self.table_count(event, typed=False),
            "max_installments": config["fees"]["max_installments"],
            "fee_percent": config["fees"]["percent"],
            "portions_per_guest": self.portions_per_guest(event, settings),
            "drink_options": [{"key": item["key"], "name": item["name"]} for item in config["drinks"]["items"]],
            "production_cost": production_cost,
            "estimated_profit": estimated_profit,
            "revenue": revenue,
            "waiter_formula_label": self.waiter_formula(event),
            "table_formula_label": self.table_formula(event),
        }

    def _calculate_production_cost(self, event: Event, orders: dict[int, dict[str, Any]] | None = None) -> float | None:
        total = 0.0
        has_cost = False

        # Dish cost is PER PERSON (user decision Q008) → cost × guests. Gifts are not
        # charged to the client but are still produced, so they count as cost (Q009).
        # A dish whose order quantity was decided (the sweet table, the menu, or typed) costs only the
        # portions that are really prepared, like its stock (user 2026-12-28).
        guests = event.guest_count or 0
        on_trays = self.dishes_costed_by_tray(event)
        for event_dish in event.dishes:
            dish = event_dish.dish
            if event_dish.dish_id in on_trays or self.has_no_guest_cost(event_dish, orders):
                continue
            base_price = event_dish.snapshot_base_price
            if base_price is None and dish:
                base_price = dish.base_price
            if base_price is None:
                continue
            total += float(base_price) * self.portions(event_dish, guests, orders)
            has_cost = True

        for tray in event.tray_selections:
            cost = self.tray_cost(tray)
            if cost is None:
                continue
            total += cost * (tray.tray_count or 1)
            has_cost = True

        return round(total, 2) if has_cost else None

    @staticmethod
    def has_no_guest_cost(event_dish, orders: dict[int, dict[str, Any]] | None) -> bool:
        """Whole trays cost only by "עלות למגש": the cost of a dish is for one guest, and says nothing of a tray."""
        return bool((orders or {}).get(event_dish.id, {}).get("whole_trays"))

    @staticmethod
    def portions(event_dish, guests: int, orders: dict[int, dict[str, Any]] | None) -> float:
        order = (orders or {}).get(event_dish.id)
        return order["quantity"] if order else guests

    @staticmethod
    def tray_cost(tray: EventTraySelection) -> float | None:
        """User 2026-12-07: tray menus cost PER TRAY (not dish cost per guest × trays).
        Approved snapshot first, then the menu category's tray cost; unknown → None."""
        if tray.cost_per_tray is not None:
            return float(tray.cost_per_tray)
        cost = tray_value(tray, "tray_cost")
        return None if cost is None else float(cost)

    @classmethod
    def dishes_costed_by_tray(cls, event: Event) -> set[int]:
        """A dish ordered in trays costs per tray, and not per guest as well."""
        return {tray.dish_id for tray in event.tray_selections if cls.tray_cost(tray) is not None}

    def credit_fee_in_price(self, event: Event, settings: EventCalculationSettings | None = None) -> float:
        """The clearing fee that calculated_price already contains (added on top of the price)."""
        settings = settings or self.get_settings(event.id, create=False)
        if not settings or not settings.credit_card_enabled:
            return 0.0
        return self.clearing_fee(event, self._fee_base(event, settings), settings)

    def _fee_base(self, event: Event, settings) -> float:
        """What the card is charged for: the typed amount, else the agreed final price (user 2026-12-28), else the price."""
        if settings.credit_card_amount is not None:
            return settings.credit_card_amount
        return float(event.final_price) if event.final_price is not None else self._price_without_fee(event, settings)

    def clearing_fee(self, event: Event, amount: float, settings) -> float:
        return clearing_fee(amount, settings, self.config(event))

    def _price_without_fee(self, event: Event, settings) -> float:
        """calculated_price already includes the fee after pricing is recalculated."""
        config = self.config(event)
        vat = settings.credit_card_vat_multiplier or vat_multiplier(config)
        return (event.calculated_price or 0) / (1 + clearing_rate(settings, config) / 100 * vat)

    def revenue_before_fee(self, event: Event, settings: EventCalculationSettings | None = None) -> float:
        """Caterer's income: the agreed final price, else the calculated price WITHOUT the
        credit-card fee (the fee is passed on to the clearing company, not income)."""
        if event.final_price is not None:
            return float(event.final_price)
        total = float(event.calculated_price or event.total_price or 0)
        return round(max(0.0, total - self.credit_fee_in_price(event, settings)), 2)

    def snapshot_event(self, event: Event) -> None:
        config = self.config(event)  # an approved event keeps the numbers of its approval
        config = {**config, "setting_charged": self.setting_charged(event), "menu_link": self._menu_link(event)}
        config.pop("table_setting_view", None)  # of the approval before; the event may have changed since
        self.db.query(EventCalculationSnapshot).filter(EventCalculationSnapshot.event_id == event.id).delete()
        self.db.add(EventCalculationSnapshot(event_id=event.id, calculation_type="config", payload=config))
        self.db.flush()
        config = {**config, "table_setting_view": self._table_setting_view(event)}
        self.db.query(EventCalculationSnapshot).filter(EventCalculationSnapshot.event_id == event.id).delete()
        self.db.add(EventCalculationSnapshot(event_id=event.id, calculation_type="config", payload=config))
        self.db.flush()
        summary = self.summarize(event, use_snapshot=False)
        payload = summary.model_dump(mode="json")
        for key in [
            "product_requirements",
            "tool_requirements",
            "charge_requirements",
            "warnings",
            "formula_trace",
        ]:
            self.db.add(
                EventCalculationSnapshot(
                    event_id=event.id,
                    calculation_type=key,
                    payload=payload.get(key, []),
                )
            )
        self._replace_reservations(event, summary.tool_requirements)
        self.db.flush()

    def release_reservations(self, event_id: int) -> None:
        self.db.query(ToolReservation).filter(ToolReservation.event_id == event_id).delete()
        self.db.flush()

    def move_reservations(self, event: Event) -> None:
        """The event moved to another date: its reservations go with it, same quantities."""
        self.db.query(ToolReservation).filter(ToolReservation.event_id == event.id).update(
            {ToolReservation.reserved_for_date: event.date}, synchronize_session=False)
        self.db.flush()

    def rule_covered_ingredients(self, event: Event) -> set[tuple[int, int]]:
        """(dish_id, product_id) recipe lines that the dish's own active calculation rule
        already supplies — either the product it replaces or the product it computes.
        Per dish: a rule on one dish never hides another dish's recipe line."""
        dish_ids = [ed.dish_id for ed in event.dishes]
        if not dish_ids:
            return set()
        rows = (
            self.db.query(DishCalculationRule.dish_id, DishCalculationRule.product_id,
                          DishCalculationRule.replaces_ingredient_product_id, DishCalculationRule.params)
            .filter(DishCalculationRule.dish_id.in_(dish_ids))
            .filter(DishCalculationRule.is_active == True)  # noqa: E712
            .all()
        )
        covered: set[tuple[int, int]] = set()
        catalogue = presets(self.config(event))
        for dish_id, product_id, replaced_id, params in rows:
            from_settings = catalogue.get((params or {}).get("formula_key")) or {}
            for pid in (product_id or from_settings.get("product_id"), replaced_id):
                if pid:
                    covered.add((int(dish_id), int(pid)))
        return covered

    def _snapshots(self, event_id: int) -> dict[str, Any]:
        rows = (
            self.db.query(EventCalculationSnapshot)
            .filter(EventCalculationSnapshot.event_id == event_id)
            .all()
        )
        return {row.calculation_type: row.payload for row in rows}

    def _is_approved_or_later(self, event: Event) -> bool:
        status = event.status.value if hasattr(event.status, "value") else str(event.status)
        return status in {
            EventStatus.APPROVED.value,
            EventStatus.COMPLETED.value,
            EventStatus.CANCELLED.value,
        }

    def _guest_count(self, event: Event, settings: EventCalculationSettings | None = None) -> int:
        return event.guest_count or 1

    # Single source for operational counts (event response, PDFs, calc engine).
    def setting_charged(self, event) -> bool:
        """Does the menu charge for the table setting (user 2026-12-27: a tray menu always, unless switched off)."""
        frozen = self.config(event).get("setting_charged")
        if frozen is not None:
            return frozen
        _, template = self._menu_calculation_profile(event)
        if not template:
            return False
        return template.is_tray_menu if template.setting_surcharge is None else template.setting_surcharge

    def setting_charge(self, event) -> dict[str, Any] | None:
        """The price line of the table setting, or None."""
        prices = self.config(event)["setting_prices"]
        profile, template = self._menu_calculation_profile(event)
        settings = self.get_settings(event.id, create=False) if getattr(event, "id", None) else None
        if profile == "sweet" and settings and settings.full_setting:
            tables, price = self.table_count(event), float(prices["sweet_full_table"])
            return {"label": "עריכה מלאה בשולחן מתוק", "amount": tables * price} if tables * price else None
        if not self.setting_charged(event):
            return None
        rule = prices["tray" if template and template.is_tray_menu else "regular"]
        guests = max(0, event.guest_count or 0)
        amount = float(math.ceil(number(guests) / number(rule["per"])) * number(rule["price"]))
        if not amount:
            return None
        part = {"label": "תוספת עריכה", "amount": round(amount, 2)}
        if rule["per"] == 1:
            part.update(per_guest=rule["price"], quantity=guests)
        return part

    def _waiter_rule(self, event: Event) -> tuple[float, float]:
        rule = self.config(event)["waiters"][self.menu_row(event)[0]["key"]]
        return rule["guests"], rule["real" if event.is_real_dishes else "disposable"]

    def waiter_count(self, event: Event, typed: bool = True) -> int:
        value = self.typed_quantity(event, "waiters") if typed else None
        if value is not None:
            return math.ceil(value)
        guests, waiters = self._waiter_rule(event)
        groups = max(1, rounded(number(max(1, event.guest_count or 0)) / number(guests), self.config(event)["rounding"]["waiters"]))
        return math.ceil(groups * number(waiters))

    def set_tables(self, event: Event) -> int:
        """Groups of one set table: the shared tools, one for each. A number of tables typed in the event counts here too."""
        typed = self.typed_quantity(event, "tables")
        if typed is not None:
            return math.ceil(typed)
        return math.ceil(self._place_setting_count(event) / number(self.config(event)["tables"]["guests_per_table"]))

    def waiter_formula(self, event: Event) -> str:
        if self.typed_quantity(event, "waiters") is not None:
            return "הוזן באירוע"
        guests, waiters = self._waiter_rule(event)
        return f"{text(waiters)} מלצרים לכל {text(guests)} סועדים"

    def table_count(self, event: Event, typed: bool = True) -> int:
        # Per workbook: guests ÷ 8 rounded up; a sweet table seats half. The table shape does not change it.
        value = self.typed_quantity(event, "tables") if typed else None
        if value is not None:
            return math.ceil(value)
        return max(1, math.ceil(self._place_setting_count(event) / number(self.config(event)["tables"]["guests_per_table"])))

    def table_formula(self, event: Event) -> str:
        if self.typed_quantity(event, "tables") is not None:
            return "הוזן באירוע"
        tables = self.config(event)["tables"]
        label = f"שולחן לכל {text(tables['guests_per_table'])} סועדים"
        if self._menu_calculation_profile(event)[0] == "sweet" and tables["sweet_share"] != 1:
            label += f"; בשולחן מתוק עורכים ל־{float(tables['sweet_share']) * 100:g}% מהסועדים"
        return label

    def _calculate_drinks(self, event, settings, trace, warnings) -> list[CalculationRequirement]:
        if settings and not settings.drinks_enabled:
            return []

        active_map = settings.drink_types if settings and settings.drink_types else {}
        config = self.config(event)
        active = [item for item in config["drinks"]["items"] if active_map.get(item["key"], True)]
        if not active:
            warnings.append("לא נבחר אף סוג שתיה פעיל")
            return []

        guests = max(0, event.guest_count or 0)
        requirements: list[CalculationRequirement] = []
        # Menu profile from MenuTemplate (not name text), same as rolls/tablecloths.
        profile = self.menu_row(event)[0]["key"]
        products = self.db.query(Product).filter(Product.is_deleted == False).all()  # noqa: E712

        typed = (settings.quantity_overrides if settings else None) or {}
        for info in active:
            key = info["key"]
            raw_qty, formula, source_cell = drink_quantity(info, profile, guests, config)
            qty = math.ceil(raw_qty) if info["round"] == "up" else math.floor(raw_qty)
            if qty <= 0 and typed.get(f"drink:{key}") is None:
                continue
            found = [p for p in products if p.id == info.get("product_id")] if info.get("product_id") else [p for p in products if p.drink_type == key]
            product = found[0] if len(found) == 1 and found[0].unit == UnitType.UNIT else None
            if not product:
                warnings.append(f"שתייה: ל{info['name']} עוד לא נבחר מוצר מהמלאי שנספר ביחידות, ולכן הכמות לא תרד מהמלאי. בוחרים אותו בהגדרות, בנושא 'שתייה, לחמניות ומפות'")
            req = self._product_req("drink", info["name"], qty, "יחידות", formula, float(raw_qty), product.id if product else None)
            req.details = {"drink_type": key, "profile": profile, "source_sheet": "חישוב שתיה", "source_cell": source_cell, "rule_version": "settings"}
            requirements.append(req)
            trace.append({"type": "drink", "formula": formula, "guests": guests, **req.details})
        return requirements

    def _calculate_rolls(self, event, settings, trace, warnings) -> list[CalculationRequirement]:
        if settings and settings.rolls_enabled is False:
            return []  # item 23 (2026-12-10): "לכלול לחמניות" is off for this event
        row, template = self.menu_row(event)
        profile = row["key"]
        raw, total, cell, formula = calculate_rolls(event.guest_count, profile, self.config(event))
        details = {'profile': profile, 'source_sheet': 'חישוב לחמניות', 'source_cell': cell,
                   'rule_version': 'settings', 'menu_template_id': template.id if template else None, 'total': total}

        splits = settings.roll_splits if settings and settings.roll_splits else None
        if not splits:
            trace.append({"type": "rolls", "formula": formula, **details})
            product_id = self.config(event)["rolls"].get("product_id")
            product = self._linked_product(product_id)  # one that is kept in packages is converted with the stock
            if product_id and not product:
                warnings.append("לחמניות: המוצר שנבחר בהגדרות נמחק, ולכן הכמות לא תרד מהמלאי")
            req = self._product_req("rolls", product.name if product else "לחמניות", total, "יחידות", formula, float(raw), product.id if product else None)
            req.details = details
            return [req]

        allocations = self._allocate_by_percent(total, splits)
        trace.append({"type": "rolls", "formula": formula, "splits": splits, **details})
        requirements: list[CalculationRequirement] = []
        for row, qty in allocations:
            if qty <= 0:
                continue
            product_id = row.get("product_id")
            product = self.db.query(Product).filter(Product.id == product_id).first() if product_id else None
            name = product.name if product else (row.get("name") or "לחמניות")
            req = self._product_req("rolls", name, qty, "יחידות", formula, total, product_id)
            if not product:
                price = float(row.get("price_per_unit") or 0)
                req.details = {**details, "source": "manual", "price_per_unit": price}
                req.estimated_price = round(price * req.quantity, 2)
            else:
                req.details = {**details, "source": "product"}
            requirements.append(req)
        return requirements

    def _linked_product(self, product_id: int | None, unit: UnitType | None = None) -> Product | None:
        """The product chosen in Settings, when it still exists (and is counted in this unit)."""
        product = self.db.get(Product, product_id) if product_id else None
        return product if product and not product.is_deleted and unit in (None, product.unit) else None

    def _allocate_by_percent(self, total: int, rows: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
        """Each kind gets its percent of the total. 100% is divided exactly; more than 100% (user 2026-12-30: 50 + 50 +
        20) sends more than the total, each kind rounded up by itself."""
        if round(sum(float(row.get("percent") or 0) for row in rows), 4) > 100:
            return [(row, math.ceil(total * number(row.get("percent")) / 100)) for row in rows]
        raw = [(row, total * (float(row.get("percent") or 0) / 100.0)) for row in rows]
        floors = [(row, int(math.floor(value)), value - math.floor(value)) for row, value in raw]
        remaining = total - sum(value for _, value, _ in floors)
        ordered = sorted(enumerate(floors), key=lambda item: item[1][2], reverse=True)
        result = [(row, value) for row, value, _ in floors]
        for idx, _ in ordered[:remaining]:
            row, value = result[idx]
            result[idx] = (row, value + 1)
        return result

    def _menu_calculation_profile(self, event):
        """(kind of menu, menu). The kind comes from the calculation row, never from the name of the menu."""
        row, template = self.menu_row(event)
        return row["kind"], template

    def _menu_link(self, event, config: dict | None = None) -> dict | None:
        """Which calculation row the menu is linked to. An approved event keeps the link of its approval, as
        long as its menu was not replaced."""
        template = self._template(event)
        if not template:
            return None
        frozen = (config or self.config(event)).get("menu_link")
        if frozen and frozen["menu_id"] == template.id:
            return frozen
        return {"menu_id": template.id, "row": template.tablecloth_profile or ""}

    def menu_row(self, event) -> tuple[dict, Any]:
        """(category of Settings, menu): the category the menu belongs to, else the default one."""
        config = self.config(event)
        link = self._menu_link(event, config)
        return menu_row(config, link["row"] if link else LEGACY_PROFILES.get(event.menu_type)), self._template(event)

    def menu_row_view(self, event) -> dict[str, Any]:
        """Shown in the event: the row its drinks, rolls, tablecloths, matzot and waiters are counted by."""
        row, template = self.menu_row(event)
        config, link = self.config(event), self._menu_link(event)
        linked = bool(link and any(item["key"] == link["row"] for item in config["menu_rows"]))
        return {"key": row["key"], "name": row["name"], "linked": linked}

    def _calculate_tablecloths(self, event, settings, trace, warnings) -> list[CalculationRequirement]:
        if not settings:
            return []
        shape = settings.table_shape or "rectangle"
        shape_label = TABLE_SHAPE_LABELS.get(shape, shape)
        row, template = self.menu_row(event)
        profile = row["key"]
        is_tray = bool(template and template.is_tray_menu)
        if is_tray:
            # User 2026-12-28: the event's own number, else the number of the menu, else the Settings default.
            if settings.tray_tablecloths is not None:
                base, origin = settings.tray_tablecloths, "כמות שהוזנה באירוע"
            elif template.tray_tablecloths is not None:
                base, origin = template.tray_tablecloths, "לפי התפריט"
            else:
                base, origin = tray_tablecloths.get_default(self.db), "לפי ברירת המחדל בהגדרות"
            spare, cell = 0, None
            raw = quantity = base
        else:
            raw, base, spare, cell, expression = calculate_tablecloths(
                event.guest_count, profile, self.config(event), full_setting=bool(settings.full_setting),
                tables=self.set_tables(event) if self.typed_quantity(event, "tables") is not None else None)
            quantity = base + spare
        tool = self.db.query(Tool).filter(Tool.id == settings.tablecloth_tool_id).first() if settings.tablecloth_tool_id else None
        name = f"{tool.name} {shape_label}" if tool else f"מפות {shape_label}"
        formula = (f"תפריט מגשים: {base} מפות לאירוע, {origin}" if is_tray else
                   f"{expression}{f', ועוד {spare} ספייר' if spare else ''}; שולחן {shape_label}")
        details = {'profile': profile, 'base_quantity': base, 'spare_quantity': spare,
                   'source_sheet': 'חישוב מפות', 'source_cell': cell, 'reserve_cell': 'A8',
                   'rule_version': 'settings', 'menu_template_id': template.id if template else None}
        if is_tray:
            details = {'profile': profile, 'base_quantity': base, 'spare_quantity': 0, 'tray': True, 'menu_template_id': template.id}
        trace.append({"type": "tablecloths", "shape": shape, "formula": formula, **details})
        # User 2026-11-30: one main table type gets the whole computed total; other types are rows,
        # either "add" (on top) or "replace" (taken out of the main type's count).
        counts: dict[str, int] = {shape: quantity}
        named: list[tuple[str, int]] = []
        # A tray event has one kind of tablecloth (user 2026-12-28), so rows of other kinds do not count in it.
        for row in [] if is_tray else tablecloth_rows(settings.tablecloth_split, shape):
            row_shape, count, mode = row["shape"], row["quantity"], row["mode"]
            if count <= 0:
                continue
            if row.get("name"):
                named.append((row["name"], count))
                continue
            if mode == "replace":
                if row_shape == shape:
                    continue
                counts[shape] -= count
            counts[row_shape] = counts.get(row_shape, 0) + count
        if counts[shape] < 0:
            warnings.append(f"מפות: הורדו מהסוג העיקרי ({shape_label}) יותר מהסה\"כ לפי החישוב ({quantity}).")
            counts[shape] = 0
        base_name = tool.name if tool else "מפות"
        # A disposable tablecloth is used up: costed and deducted like other disposables, never
        # reserved. Real (cloth) tablecloths come back and are reserved for the date.
        reusable = not (tool and tool.sub_category == ToolSubCategory.DISPOSABLE)
        result = []
        for key, count in counts.items():
            if count <= 0 and key != shape:
                continue
            is_main = key == shape
            result.append(CalculationRequirement(
                source_type="tablecloths", item_type="tool", tool_id=tool.id if tool else None,
                name=f"{base_name} {TABLE_SHAPE_LABELS.get(key, key)}", quantity=count,
                raw_quantity=float(raw if is_main and count == quantity else count), unit="יחידות",
                formula_label=formula if is_main and count == quantity else (
                    f"{formula}; אחרי שינוי סוגי שולחנות: {count}" if is_main else "סוג שולחן נוסף – הוזן ידנית"),
                details={**details, "split_shape": key} if is_main else {"split_shape": key, "extra": True},
                category="מפות", is_reusable=reusable,
            ))
        result += [
            CalculationRequirement(
                source_type="tablecloths", item_type="tool", tool_id=None, name=name_, quantity=count,
                raw_quantity=float(count), unit="יחידות", formula_label="מפות נוספות – הוזן ידנית",
                details={"extra": True}, category="מפות",
                is_reusable=not any(word in name_ for word in ("ניילון", "חד פעמי", "חד-פעמי", "חד\"פ")),
            )
            for name_, count in named
        ]
        return result

    def table_setting(self, event) -> dict[str, Any] | None:
        """The per-guest set of this event (TableSettingService.for_event), or None without a menu."""
        row, template = self.menu_row(event)
        if not template:
            return None
        settings = self.get_settings(event.id, create=False)
        return TableSettingService(self.db).for_event(
            template, group_for(template.is_tray_menu, event.is_real_dishes), profile_keys(row),
            settings.table_setting if settings else None)

    def _table_setting_view(self, event) -> dict[str, Any] | None:
        frozen = self.config(event).get("table_setting_view")
        if frozen:
            return frozen  # approved: a set edited later in Settings did not change this event
        chosen = self.table_setting(event)
        if not chosen:
            return None
        return {**{key: chosen[key] for key in ("group", "source", "name", "menu_name", "edited")},
                "kind_id": chosen["kind"].id if chosen["kind"] else None, "items": TableSettingService.plain_rows(chosen["rows"])}

    def _calculate_table_settings(self, event, warnings):
        """The per-guest tools of the menu's set: a set table, or the spare disposables of a tray menu."""
        settings = self.get_settings(event.id, create=False)
        if settings and settings.event_tool_set_items:
            warnings.append("עריכת השולחן באירוע הזה נקבעה ידנית, והיא יוצאת במקום העריכה של התפריט")
            return []
        chosen = self.table_setting(event)
        if not chosen:
            return []
        group = chosen["group"]
        prefix = "חד פעמי למגשים" if group == "tray" else "עריכת שולחן"
        if settings and settings.table_setting and settings.table_setting["group"] != group:
            warnings.append(f"{prefix}: סוג הכלים באירוע השתנה, ולכן יוצא הסט של התפריט")
        if chosen["source"] == "default" and not chosen["rows"]:
            warnings.append(f"{prefix}: עוד לא נבחרו כלים ב{GROUP_LABELS[group]}, ולכן הם לא נספרו")
            return []
        places = max(0, event.guest_count or 0) if group == "tray" else self._place_setting_count(event)
        source = "tray_spare" if group == "tray" else "table_setting"
        result = []
        for item in chosen["rows"]:
            quantity, formula = item_quantity(
                item, places, group, float(self.config(event)["tables"]["guests_per_table"]),
                None if group == "tray" else self.set_tables(event), part=places < (event.guest_count or 0))
            if quantity <= 0:
                continue
            tool = item["tool"]
            if not tool:
                warnings.append(f"{prefix}: יש לבחור כלי מהמלאי עבור {item['name']} בסט \"{chosen['name']}\"")
            result.append(self._tool_req(source, tool.name if tool else item["name"], quantity, "יחידות", formula,
                                         tool.id if tool else None, self._tool_is_reusable(tool)))
        return result

    def _calculate_event_tool_set_tools(self, event, settings, trace) -> list[CalculationRequirement]:
        if not settings or not settings.event_tool_set_items:
            return []

        guests = event.guest_count or 1
        result: list[CalculationRequirement] = []
        for row in settings.event_tool_set_items:
            per_guest = float(row.get("quantity_per_guest") or 0)
            tool_id = row.get("tool_id")
            if per_guest <= 0 or not tool_id:
                continue

            tool = self.db.query(Tool).filter(Tool.id == tool_id).first()
            name = tool.name if tool else row.get("name") or "כלי אירוע"
            result.append(self._tool_req(
                "event_tool_set",
                name,
                guests * per_guest,
                "יחידות",
                f"סט כלים לאירוע: {per_guest:g} לכל סועד",
                tool_id,
                self._tool_is_reusable(tool, row.get("is_reusable")),
            ))

        trace.append({"type": "event_tool_set", "guests": guests, "items": settings.event_tool_set_items})
        return result

    def _calculate_desserts(self, event, settings, trace, warnings=None) -> list[CalculationRequirement]:
        """The desserts this event chose, by the Settings rules (dessert_rules.py; user 2026-12-26).
        Shortages show as need-to-buy, never block."""
        if settings and not settings.desserts_enabled:
            return []
        service = DessertService(self.db)
        config, choice = service.config_for(event.id), service.choice(event.id)
        chosen = [row for row in dessert_rules.quantities(config, choice, event.guest_count or 0) if row["quantity"]]
        if not chosen:
            return []
        rows = [self._product_req("dessert", row["item"]["name"], row["quantity"], "יחידות", row["formula"],
                                  row["quantity"], row["item"].get("product_id")) for row in chosen]
        # Item 17: a dessert takes stock only through its linked product, or a product of the same name.
        unlinked = [r["item"]["name"] for r in chosen if not r["item"].get("product_id")]
        by_name = {p.name: p for p in self.db.query(Product).filter(Product.name.in_(unlinked), Product.is_deleted == False)}  # noqa: E712
        missing = [n for n in unlinked if n not in by_name]
        cost, no_cost = 0.0, []
        for row in chosen:
            item = row["item"]
            product = self.db.get(Product, item["product_id"]) if item.get("product_id") else by_name.get(item["name"])
            if product is None:
                continue  # said below, together with the stock
            price = product_unit_price(product) if product.unit == UnitType.UNIT else None
            if price is None:
                no_cost.append(item["name"])
            else:
                cost += row["quantity"] * price
        trace.append({"type": "desserts", "guests": event.guest_count or 0, "total": sum(r["quantity"] for r in chosen),
                      "types": [r["item"]["name"] for r in chosen], "cost": round(cost, 2)})
        if no_cost and warnings is not None:
            warnings.append(f"קינוחים שהעלות שלהם לא נכנסה לרווח, כי למוצר במלאי אין מחיר או שהוא לא נמדד ביחידות: {', '.join(no_cost)}")
        if missing and warnings is not None:
            warnings.append(f"קינוחים בלי מוצר מקושר במלאי (לא ירד מלאי ולא מחושבת עלות): {', '.join(missing)}")
        return rows

    def _calculate_other_drinks(self, settings) -> list[CalculationRequirement]:
        """Free 'other' drinks (caterer: flavored water etc.) – quantity entered by hand, notes kept."""
        rows = []
        for row in (settings.other_drinks if settings else None) or []:
            name = str(row.get("name") or "").strip()
            qty = float(row.get("quantity") or 0)
            if not name or qty <= 0:
                continue
            item = self._product_req("drink_other", name, qty, row.get("unit") or "יחידות", row.get("notes") or "שתייה אחרת – כמות ידנית", qty)
            item.details = {"notes": row.get("notes") or ""}
            rows.append(item)
        return rows

    def _calculate_crackers(self, event, warnings):
        portions = number(self.config(event)["crackers"]["portions_per_pack"].get(self.menu_row(event)[0]["key"]))
        if portions <= 0:
            return []
        raw = max(0, event.guest_count or 0) / portions
        product_id = self.config(event)["crackers"].get("product_id")
        linked = self._linked_product(product_id, UnitType.BUNDLE)
        if not linked:
            warnings.append('מציות: המוצר שנבחר בהגדרות נמחק או לא נספר בחבילות, ולכן הכמות לא תרד מהמלאי' if product_id
                            else 'מציות: עוד לא נבחר בהגדרות מוצר שנספר בחבילות, ולכן הכמות לא תרד מהמלאי')
        how = self.config(event)["rounding"]["crackers"]
        row = self._product_req('workbook_crackers', 'מציות', rounded(raw, how), 'חבילה',
            f'חבילה {every(portions)}', raw, linked.id if linked else None)
        row.details = {'source_sheet': 'חישוב מציות', 'source_cell': 'C4:C5'}
        return [row]

    def _calculate_credit_card_fee(self, event, settings, trace) -> list[CalculationCharge]:
        if not settings or not settings.credit_card_enabled:
            return []
        base_amount = self._fee_base(event, settings)
        fee = self.clearing_fee(event, base_amount, settings)
        formula = f"{clearing_rate(settings, self.config(event)):g}% מסכום העסקה (₪{base_amount:,.2f}), ועוד מע״מ; {settings.credit_card_installments} תשלומים"
        trace.append({"type": "credit_card_fee", "base_amount": base_amount, "fee": fee, "formula": formula})
        return [CalculationCharge(source_type="credit_card_fee", name="עמלת סליקה", amount=fee, formula_label=formula)]

    def _calculate_dish_rules(self, event, settings, trace, warnings) -> list[CalculationRequirement]:
        result: list[CalculationRequirement] = []
        config = self.config(event)
        catalogue = presets(config)
        for ed in event.dishes:
            dish = self.db.query(Dish).filter(Dish.id == ed.dish_id).first()
            if not dish:
                continue
            rules = (
                self.db.query(DishCalculationRule)
                .filter(DishCalculationRule.dish_id == dish.id)
                .filter(DishCalculationRule.is_active == True)  # noqa: E712
                .all()
            )
            for rule in rules:
                params = rule.params or {}
                guests = self._dish_guest_count(event, ed, settings)
                if rule.rule_type == "workbook":
                    key = params.get("formula_key")
                    if key not in catalogue:
                        warnings.append(f"{dish.name}: יש תוספת שלא חושבה. כדאי לבחור אותה מחדש בכרטיס המנה")
                        continue
                    qty, raw, unit, formula = calculate_preset(key, max(0, event.guest_count or 0), self._menu_calculation_profile(event)[0], params, config)
                    if not unit:
                        warnings.append(f"{dish.name} — {rule.name}: חסרה יחידת מידה. בוחרים אותה בכרטיס המנה, בלשונית הכמויות")
                        continue
                    item = self._product_req('workbook', rule.name or catalogue[key]['name'], qty, unit, formula, raw,
                                             rule.product_id or catalogue[key].get('product_id'))
                    item.details = {'source_sheet': catalogue[key]['sheet'], 'source_cell': catalogue[key]['cell'], 'formula_key': key, 'dish_id': dish.id}
                    result.append(item)
                elif rule.rule_type == "salad_garnish":
                    # User 2026-12-27, per the workbook: one bowl for 8 set places, part of a bowl stays a part.
                    share = number(config["tables"]["sweet_share"]) if self._menu_calculation_profile(event)[0] == "sweet" else 1
                    bowls = max(0, event.guest_count or 0) * share / number(config["tables"]["guests_per_table"])
                    raw = number(params.get("quantity_per_bowl") or params.get("quantity")) * bowls
                    qty = rounded(raw, config["rounding"]["garnishes"])
                    unit = params.get("unit") or "גרם"
                    formula = f"{amount(params.get('quantity_per_bowl') or params.get('quantity') or 0, unit)} לכל קערה, קערה {every(config['tables']['guests_per_table'])}{sweet_part(share)}"
                    result.append(self._product_req("salad_garnish", rule.name or "תוספת לסלט", qty, unit, formula, float(raw), rule.product_id))
                elif rule.rule_type == "meat":
                    key = params.get("formula")
                    if key and all(row["key"] != key for row in config["meat"]):
                        warnings.append(f"{dish.name} — {rule.name or 'בשר'}: סוג הבשר נמחק מההגדרות, ולכן הכמות לא מחושבת")
                        continue
                    qty, unit, formula = self._calculate_meat_rule(params, guests, config)
                    result.append(self._product_req("meat", rule.name or "בשר", qty, unit, formula, qty, rule.product_id))
                elif rule.rule_type == "custom_product":
                    basis = params.get("basis") or "guest"
                    factor = float(params.get("factor") or 1)
                    base = guests if basis == "guest" else ed.quantity
                    qty = math.ceil(base * factor) if params.get("round") == "up" else base * factor
                    formula = params.get("formula_label") or f"{amount(factor, params.get('unit') or 'יחידות')} {'לכל סועד' if basis == 'guest' else 'לכל יחידה של המנה'}"
                    result.append(self._product_req("custom_product", rule.name or "חישוב מנה", qty, params.get("unit") or "יחידות", formula, qty, rule.product_id))
        return result

    def _dish_guest_count(self, event: Event, ed: EventDish, settings: EventCalculationSettings | None) -> int:
        return event.guest_count or 1

    def _calculate_meat_rule(self, params: dict[str, Any], guests: int, config: dict) -> tuple[float, str, str]:
        formula_key = params.get("formula")
        kind = next((row for row in config["meat"] if row["key"] == formula_key), None)
        if kind:
            portions, unit = kind["portions_per_unit"], kind["unit"]
            raw, formula = guests / number(portions), f"{amount(1, unit)} {every(portions)}"
            if self.conversions.is_measured(unit):
                return float(raw), unit, formula  # weight and volume may be a part of a unit
            how = config["rounding"].get("meat", "up")
            return rounded(raw, how), unit, formula
        factor = float(params.get("kg_per_guest") or params.get("factor") or 1)
        unit = params.get("unit") or 'ק"ג'
        return guests * factor, unit, f"{amount(factor, unit)} לכל סועד"


    # ── order quantity of a dish (user 2026-12-27: flexible in Settings, in the menu and in the event) ──

    def _menu_mapping(self, event, ed):
        """How the event's menu holds this dish (serving mode, units per guest), or None."""
        from app.models.menu import DishMenuMapping, MenuCategory, MenuSubMeal
        from sqlalchemy import or_
        if not ed or not ed.category_id:
            return None
        template = self._template(event)
        if not template:
            return None
        return self.db.query(DishMenuMapping).join(MenuCategory).outerjoin(
            MenuSubMeal, MenuCategory.sub_meal_id == MenuSubMeal.id).filter(
            DishMenuMapping.dish_id == ed.dish_id, DishMenuMapping.category_id == ed.category_id,
            DishMenuMapping.is_deleted == False, MenuCategory.is_deleted == False,  # noqa: E712
            or_(MenuCategory.template_id == template.id, MenuSubMeal.template_id == template.id)).first()

    def portions_per_guest(self, event: Event, settings) -> dict[str, Any] | None:
        """How many portions one guest gets on a sweet table: typed in the event, else Settings."""
        profile, template = self._menu_calculation_profile(event)
        if profile != "sweet" or (template and template.is_tray_menu):
            return None  # trays are never counted by the guests (user 2026-12-30)
        default = self.config(event)["portions"]["sweet"]
        typed = settings.portions_per_guest if settings else None
        return {"kind": "sweet", "value": typed if typed is not None else default, "default": default, "typed": typed is not None}

    def _calculate_dish_orders(self, event: Event, settings, trace, warnings=None) -> list[CalculationRequirement]:
        """How many units of each dish to prepare, when somebody decided it. First answer wins:
        typed in the event → the dish's units per guest in the menu (shared with the dishes that are linked to it
        there) → the category's units per guest, shared by the dishes chosen from it.
        Trays: a dish of the type "מגש אירוח", and every dish of a tray menu, is counted only by the number of
        trays typed in the event (user 2026-12-30).
        A dish without any of these keeps its usual quantity (guests ÷ how many one unit serves); on a sweet
        table that is usually a mistake, so it is said in the warnings."""
        guests = max(0, event.guest_count or 0)
        config = self.config(event)
        typed_quantities = (settings.dish_order_quantities if settings else None) or {}
        sweet = self._menu_calculation_profile(event)[0] == "sweet"
        portions_rule = self.portions_per_guest(event, settings)
        template = self._template(event)
        tray_menu = bool(template and template.is_tray_menu)
        first_choice = {ed.dish_id: ed.id for ed in reversed(event.dishes)}
        times = Counter(ed.dish_id for ed in event.dishes)  # one dish may be chosen in two meals of the menu
        trays = defaultdict(list)  # a dish may be chosen in two categories, with trays in each
        for tray in event.tray_selections:
            if tray.tray_count:
                trays[tray.dish_id].append(tray)
        plans, per_category, per_group, missing, sheet_rows, no_trays = [], Counter(), Counter(), [], {}, []
        for ed in event.dishes:
            dish = self.db.get(Dish, ed.dish_id)
            if not dish:
                continue
            typed, mapping = typed_quantities.get(str(dish.id)), self._menu_mapping(event, ed)
            if mapping is None and sweet:  # added to the event outside the categories of the menu
                mapping = self._dish_in_menu(event, dish.id) or None
            category = mapping.category if mapping else None
            counted = sweet and mapping is not None and (mapping.units_per_guest is not None or category.units_per_guest is not None)
            sheet_rows[ed.id] = counted
            if typed is not None:
                plans.append((ed, dish, "typed", typed))
            elif tray_menu or is_tray_dish(dish) or dish.id in trays:
                ordered = trays.get(dish.id, [])
                plans.append((ed, dish, "trays", ordered if ed.id == first_choice[dish.id] else []))
                if not ordered:
                    no_trays.append(dish.name)
            elif mapping is not None and mapping.units_per_guest is not None:
                leader = self._amount_leader(mapping)
                per_group[leader.id] += 1
                plans.append((ed, dish, "menu_dish", leader))
            elif category is not None and category.units_per_guest is not None:
                per_category[category.id] += 1
                plans.append((ed, dish, "menu_category", category))
            elif sweet:
                missing.append((dish.name, category or ed.category))

        result: list[CalculationRequirement] = []
        for ed, dish, source, value in plans:
            shared, whole_trays = 1, False
            if source == "typed":
                raw, formula = number(value) / times[dish.id], "כמות שהוזנה באירוע"
            elif source == "trays":
                count = sum(tray.tray_count for tray in value)
                # A dish that is not a tray by itself is kept in the stock in units, so they are counted when known.
                units = None if is_tray_dish(dish) or not value else tray_value(value[0], "tray_quantity")
                whole_trays = is_tray_dish(dish) or bool(count and not units)
                raw = number(count * (units or 1))
                formula = (f"{amount(count, 'מגשים')}, {amount(units, 'יחידות')} בכל מגש" if units
                           else "לפי מספר המגשים שנכתב באירוע" if count else "עוד לא נכתב כמה מגשים")
            elif source == "menu_dish":
                shared, units = per_group[value.id], value.units_per_guest
                raw = guests * per_guest(units) / shared
                # A menu of a sweet table is typed as "one unit for every X guests"; 0 = typed in every event.
                formula = ("מקלידים את הכמות באירוע" if sweet and not units
                           else f"יחידה אחת {every(round(1 / units, 4))}, לפי התפריט" if sweet and units < 1
                           else f"{amount(units, 'יחידות')} לכל סועד, לפי התפריט")
            elif source == "menu_category":
                shared = per_category[value.id]
                raw = guests * per_guest(value.units_per_guest) / shared
                formula = f"{amount(value.units_per_guest, 'יחידות')} לכל סועד מכל המנות של {value.name_hebrew}, לפי התפריט"
            sheet_row = sheet_rows[ed.id]
            by_menu = sweet and source in ("menu_dish", "menu_category")
            if raw and by_menu and portions_rule["value"] != SWEET_LIST_PORTIONS:
                raw = raw * number(portions_rule["value"]) / SWEET_LIST_PORTIONS
                formula += f", מותאם ל־{text(portions_rule['value'])} מנות לאדם במקום {SWEET_LIST_PORTIONS}"
            if shared > 1 and raw:
                formula += f"; מתחלק בין {shared} מנות שנבחרו"
            result.append(CalculationRequirement(
                source_type="sweet_hot" if sheet_row else "dish_order", item_type="product", name=dish.name,
                quantity=rounded(raw, config["rounding"]["dishes"]), raw_quantity=float(raw), unit="מגש" if whole_trays else "יחידות", formula_label=formula,
                details={"dish_id": dish.id, "event_dish_id": ed.id, "order_quantity": True, "order_source": source,
                         "whole_trays": whole_trays,
                         "manual": source == "typed", "source_sheet": "חישוב מנות שולחן מתוק" if sheet_row else None}))
        if result:
            trace.append({"type": "dish_orders", "guests": guests,
                          "dishes": {row.name: row.quantity for row in result}})
        if no_trays and warnings is not None:
            warnings.append(f"לא נכתב כמה מגשים להזמין מ{', '.join(sorted(set(no_trays)))}. כותבים את המספר בבחירת המנות")
        if missing and warnings is not None:
            self._warn_missing_amounts(event, missing, warnings)
        return result

    def _dish_in_menu(self, event, dish_id: int):
        from app.models.menu import DishMenuMapping, MenuCategory, MenuSubMeal
        from sqlalchemy import or_
        template = self._template(event)
        return template and self.db.query(DishMenuMapping).join(MenuCategory).outerjoin(
            MenuSubMeal, MenuCategory.sub_meal_id == MenuSubMeal.id).filter(
            DishMenuMapping.dish_id == dish_id, DishMenuMapping.is_deleted == False, MenuCategory.is_deleted == False,  # noqa: E712
            or_(MenuCategory.template_id == template.id, MenuSubMeal.template_id == template.id)).order_by(DishMenuMapping.id).first()

    def _amount_leader(self, mapping):
        """The menu dish whose amount this one shares; itself when it shares with nobody."""
        from app.models.menu import DishMenuMapping
        leader = self.db.get(DishMenuMapping, mapping.shares_with_id) if mapping.shares_with_id else None
        return leader if leader and not leader.is_deleted and leader.units_per_guest is not None else mapping

    def _warn_missing_amounts(self, event, missing, warnings) -> None:
        """Dishes of a sweet table without an amount. A category where no dish has one (the salads, which are made
        by the bowl) is not a mistake; a menu without any amount is one warning."""
        template = self._template(event)
        categories = [*template.categories, *(cat for meal in template.sub_meals for cat in meal.categories)] if template else []
        counted = {cat.id for cat in categories if not cat.is_deleted
                   and any(m.units_per_guest is not None and not m.is_deleted for m in cat.dish_mappings)}
        if not counted and not any(cat.units_per_guest is not None and not cat.is_deleted for cat in categories):
            warnings.append("שולחן מתוק: עוד לא נקבעו כמויות למנות של התפריט. קובעים אותן במסך התפריטים, ליד כל מנה")
            return
        names = sorted({name for name, category in missing if category is None or category.id in counted})
        if names:
            warnings.append(f"שולחן מתוק: לא נקבעה כמות ל{', '.join(names)}, ולכן הכמות באירוע יכולה להיות קטנה מדי. "
                            "קובעים אותה בתפריט, ליד המנה, או מקלידים באירוע")

    def dish_orders(self, event: Event) -> dict[int, dict[str, Any]]:
        """{event dish id: {"quantity", "product_id"}} of the dishes whose order quantity was decided."""
        return self.orders_in(event, self.summarize(event).product_requirements)

    @staticmethod
    def orders_in(event: Event, rows) -> dict[int, dict[str, Any]]:
        orders: dict[int, dict[str, Any]] = {}
        by_dish = defaultdict(list)
        for ed in event.dishes:
            by_dish[ed.dish_id].append(ed.id)
        for row in rows:
            details = row.details or {}
            if not details.get("order_quantity"):
                continue
            # A snapshot from before event_dish_id was kept names only the dish.
            ed_id = details.get("event_dish_id") or next(iter(by_dish.get(details.get("dish_id"), [])), None)
            if ed_id:
                orders[ed_id] = {"quantity": row.quantity, "product_id": row.product_id, "whole_trays": bool(details.get("whole_trays"))}
        return orders

    # ── equipment that always goes along, and products added by hand ──

    def fixed_items(self, event: Event) -> list[FixedItemRow]:
        """The "פריטים קבועים" of Settings that belong to this event, counted for it."""
        return [FixedItemRow(group=item["group"], name=item["name"], quantity=quantity, unit=item.get("unit") or "יחידות",
                             formula_label=label, notes=item.get("notes") or "")
                for item, quantity, label in self._fixed_rows(event)]

    def _fixed_rows(self, event: Event) -> list[tuple[dict, float, str]]:
        category, template = self.menu_row(event)
        if template and template.is_tray_menu and category["kind"] != "tray":  # approved before trays had a category
            category = {"key": "tray", "kind": "tray"}
        kosher = (template.kosher_type if template else "") or ""
        names = [ed.dish.name for ed in event.dishes if ed.dish]
        dish_ids = {ed.dish_id for ed in event.dishes}
        guests = max(0, event.guest_count or 0)
        counts = {"event": 1, "table": self.table_count(event), "waiter": self.waiter_count(event), "guest": guests,
                  "beyond_setting": max(0, guests - self._place_setting_count(event))}
        rows = []
        for item in self.config(event)["fixed_items"]:
            if item.get("menu_ids"):
                if not template or template.id not in item["menu_ids"]:
                    continue
            elif item.get("menus") and category["key"] not in item["menus"] and (
                    "with_dishes" in item or category["kind"] not in item["menus"]):  # approved earlier: by the kind
                continue
            if item.get("kosher") and kosher not in item["kosher"]:
                continue
            words = item.get("keywords") or ""  # only in events that were approved before the dishes were chosen
            if (words or item.get("dish_ids") or item.get("with_dishes")) and not (
                    dish_ids & set(item.get("dish_ids") or []) or any(matches(words, name) for name in names)):
                continue
            basis, per = item.get("basis") or "event", float(item.get("per") or 1)
            quantity = fixed_quantity(item, counts[basis])
            if quantity <= 0:
                continue
            label = "לאירוע"
            if basis != "event":
                who = {"table": "שולחנות", "waiter": "מלצרים"}.get(basis, "סועדים")
                label = f"{float(item['quantity']):g} {every(per, who)}" + (" מעבר למקומות הערוכים" if basis == "beyond_setting" else "")
            rows.append((item, quantity, label))
        return rows

    def _calculate_fixed_items(self, event) -> list[CalculationRequirement]:
        """The extras are supplies that are used up, so they are always listed. The waiters' tools and the
        spare are listed here only when they are linked to a stock product; an item that is linked to a tool
        is counted with the tools (_calculate_fixed_tools)."""
        result = []
        for item, quantity, label in self._fixed_rows(event):
            if item.get("tool_id"):
                continue
            if item["group"] != "extras" and not item.get("product_id"):
                continue
            unit = item.get("unit") or "יחידות"
            product = self.db.get(Product, item["product_id"]) if item.get("product_id") else None
            if product and unit == UnitType.BUNDLE.value and product.unit == UnitType.UNIT and (product.package_quantity or 0) > 1:
                quantity, unit = quantity * product.package_quantity, UnitType.UNIT.value
                label = f"{label}, {product.package_quantity:g} בחבילה"
            row = self._product_req("fixed_item", item["name"], quantity, unit, label, quantity, item.get("product_id"))
            row.details = {"fixed_group": item["group"], "notes": item.get("notes") or ""}
            result.append(row)
        return result

    def _calculate_fixed_tools(self, event, warnings) -> list[CalculationRequirement]:
        """Fixed items that are tools (user 2026-12-28): a real one is reserved for the date and comes back,
        a disposable one costs money and leaves the stock. A quantity in packages becomes single units."""
        rows = [row for row in self._fixed_rows(event) if row[0].get("tool_id")]
        tools = {t.id: t for t in self.db.query(Tool).filter(Tool.id.in_([item["tool_id"] for item, _, _ in rows]))} if rows else {}
        result = []
        for item, quantity, label in rows:
            tool = tools.get(item["tool_id"])
            if not tool:
                continue
            if item.get("unit") == UnitType.BUNDLE.value:
                if (tool.package_quantity or 1) > 1:
                    quantity, label = quantity * tool.package_quantity, f"{label}, {tool.package_quantity} בחבילה"
                else:
                    warnings.append(f"{tool.name}: לא הוגדר בכרטיס הכלי כמה יחידות יש בחבילה, ולכן חבילה נספרה כיחידה אחת")
            result.append(self._tool_req("fixed_item", tool.name, quantity, "יחידות", f"פריט קבוע: {label}", tool.id,
                                         self._tool_is_reusable(tool)))
        return result

    def _calculate_extra_products(self, settings) -> list[CalculationRequirement]:
        result = []
        for item in (settings.extra_products if settings else None) or []:
            quantity = float(item.get("quantity") or 0)
            if quantity <= 0:
                continue
            row = self._product_req("extra_product", item.get("name") or "מוצר", quantity, item.get("unit") or "יחידות",
                                    item.get("notes") or "מוצר שנוסף לאירוע", quantity, item.get("product_id"))
            row.details = {"notes": item.get("notes") or ""}
            result.append(row)
        return result

    # ── quantities typed in the event instead of the computed ones ────

    @staticmethod
    def _override_key(row: CalculationRequirement) -> str | None:
        """A stable name for the row, or None when its quantity is decided elsewhere (Settings only, the
        desserts panel, or already typed by hand)."""
        details = row.details or {}
        if row.source_type in ("fixed_item", "extra_product", "drink_other", "manual_tool", "manual", "dessert"):
            return None
        if details.get("order_quantity"):
            return f"dish:{details['dish_id']}"  # saved in dish_order_quantities
        if row.source_type == "drink":
            return f"drink:{details.get('drink_type')}"
        if row.source_type == "tablecloths":
            return None if details.get("extra") else f"tablecloths:{details.get('split_shape')}"
        if row.source_type == "workbook_crackers":
            return "crackers"
        if row.source_type == "rolls" and not row.product_id:
            return "rolls" if row.name == "לחמניות" else f"rolls:{row.name}"
        ident = row.tool_id if row.item_type == "tool" else row.product_id
        return f"{row.item_type}:{ident}" if ident else f"{row.item_type}:{row.name}"

    def _apply_overrides(self, rows: list[CalculationRequirement], settings) -> list[CalculationRequirement]:
        typed = (settings.quantity_overrides if settings else None) or {}
        for row in rows:
            row.override_key = self._override_key(row)
            value = typed.get(row.override_key) if row.override_key else None
            if value is None:
                continue
            row.computed_quantity = row.quantity
            delta = float(value) - row.quantity
            row.quantity = float(value)
            row.formula_label = f"הוזן באירוע {float(value):g} במקום {row.computed_quantity:g} לפי החישוב"
            # The documents print each purpose of a tool separately, so the typed total is divided between them.
            for part in (row.details or {}).get("contributions") or []:
                changed = max(0, (part.get("quantity") or 0) + delta)
                delta -= changed - (part.get("quantity") or 0)
                part["quantity"] = changed
                if not delta:
                    break
            if row.item_type == "product":
                row.need_to_buy_quantity = max(0, row.quantity - row.available_in_stock)
                product = self.db.get(Product, row.product_id) if row.product_id else None
                row.packages_to_buy = math.ceil(row.need_to_buy_quantity / (row.package_quantity or 1))
                price = (product_unit_price(product) or 0) if product else float((row.details or {}).get("price_per_unit") or 0)
                row.estimated_price = round(price * row.need_to_buy_quantity, 2)
            else:
                row.shortage = max(0, row.quantity - row.available_after_reservations) if row.tool_id else 0
                row.need_to_buy_quantity = row.shortage
        return rows

    def _basis_words(self, event, basis: str) -> str:
        if basis == "place_setting" and self._place_setting_count(event) < (event.guest_count or 0):
            return f"לכל {SET_PLACE}"
        return BASIS_LABELS.get(basis, "לאירוע")

    def _calculate_serving_sets(self, event, settings, trace, warnings) -> list[CalculationRequirement]:
        result: list[CalculationRequirement] = []
        selections = self._selection_map(event.id, "serving")
        for ed in event.dishes:
            selected_set_id = selections.get(("dish", ed.id)) or selections.get(("dish_id", ed.dish_id))
            serving_set = self._resolve_serving_set(event, ed.dish_id, selected_set_id, ed)
            if getattr(serving_set, "fallback_note", None):
                warnings.append(serving_set.fallback_note)
            if not serving_set:
                if ed.serving_mode or self._menu_serving_mode(event, ed) or self.db.query(DishServingSet).filter(DishServingSet.dish_id == ed.dish_id, DishServingSet.set_type == "serving", DishServingSet.serving_mode.isnot(None)).first():
                    dish = self.db.get(Dish, ed.dish_id)
                    warnings.append(f"{dish.name if dish else ed.dish_id}: אין כלי הגשה למנה. יש לבחור ערכה במנה (לשונית הכלים) או ברירת מחדל לסוג המנה")
                    continue
                # Backward compatibility: old serving_dishes behave as one default set.
                dish = self.db.query(Dish).filter(Dish.id == ed.dish_id).first()
                if dish:
                    for sd in dish.serving_dishes:
                        tool = self.db.query(Tool).filter(Tool.id == sd.tool_id).first() if sd.tool_id else None
                        result.append(self._tool_req("serving", sd.name or (tool.name if tool else "כלי הגשה"), sd.quantity * ed.quantity, "יחידות", "לפי כמות המנה", sd.tool_id, self._tool_is_reusable(tool)))
                continue
            for item in self.serving_set_items(serving_set):
                if item.quantity is not None and item.quantity <= 0:
                    continue  # 0 = this tool does not go out
                basis = self._effective_basis(item.quantity_basis, serving_set.serving_mode)
                qty = self._quantity_by_basis(item.quantity, basis, event, ed.quantity, settings)
                tool = item.tool or (self.db.query(Tool).filter(Tool.id == item.tool_id).first() if item.tool_id else None)
                requirement = self._tool_req("serving", (tool.name if tool else item.name) or "כלי הגשה", qty, "יחידות", f"{item.quantity:g} {self._basis_words(event, basis)}", item.tool_id, self._tool_is_reusable(tool, item.is_reusable if not serving_set.serving_mode else None))
                dish_row = ed.dish if getattr(ed, "dish", None) is not None else self.db.get(Dish, ed.dish_id)
                requirement.details = {"event_dish_id": ed.id, "dish_id": ed.dish_id, "dish_name": dish_row.name if dish_row else None,
                                       "set_id": serving_set.id, "serving_mode": serving_set.serving_mode,
                                       "template_id": getattr(serving_set, "template_id", None)}
                result.append(requirement)
        return result

    def serving_tools_for_document(self, event):
        summary = self.summarize(event)
        result = defaultdict(list)
        if not (self._is_approved_or_later(event) and self._snapshots(event.id)):
            for ed in event.dishes:
                if ed.serving_mode or self._menu_serving_mode(event, ed) or self.db.query(DishServingSet).filter(DishServingSet.dish_id == ed.dish_id, DishServingSet.set_type == "serving", DishServingSet.serving_mode.isnot(None)).first():
                    result[ed.id] = []
        for row in summary.tool_requirements:
            for part in (row.details or {}).get("contributions", []):
                if part.get("event_dish_id"):
                    result[part["event_dish_id"]].append({"name": row.name, "quantity": part["quantity"]})
        return result

    def _menu_serving_mode(self, event, ed):
        mapping = self._menu_mapping(event, ed)
        return mapping.default_serving_mode if mapping else None

    def serving_set_items(self, serving_set) -> list:
        """A set's tools: its own items, or live from its linked Settings template (same dishware)."""
        template_id = getattr(serving_set, "template_id", None)
        if not template_id:
            return list(serving_set.items)
        template = self.db.get(ServingTemplate, template_id)
        if not template or template.is_deleted:
            return []
        return [item for item in template.items if item.dishware_type == serving_set.dishware_type]

    @staticmethod
    def _effective_basis(basis: str | None, serving_mode: str | None) -> str:
        """User 2026-12-07: quantities follow the serving mode (workbook: central = 1 per 8 set places)."""
        if basis in (None, "", "auto"):
            return {"personal": "place_setting", "central": "serving_group"}.get(serving_mode or "", "dish_unit")
        return basis

    def _dish_type_default_set(self, event, dish, mode):
        """The Settings default template of the dish's type for one serving mode, as a virtual set."""
        from app.services.serving_template_service import ServingTemplateService
        template = ServingTemplateService(self.db).type_default(getattr(dish, "dish_type", None), mode) if dish else None
        if not template:
            return None
        kind = "real" if event.is_real_dishes else "disposable"
        return SimpleNamespace(id=None, name=template.name, serving_mode=mode, dishware_type=kind, is_default=True,
                               template_id=template.id, items=[], fallback_note=None)

    def _resolve_serving_set(self, event, dish_id, selected_id=None, event_dish=None):
        """Which tools serve this dish at this event (user 2026-12-09, one clear order):
        the serving mode is the event's choice, else the chosen set's, else the menu's. For that mode:
        the dish's own choice → its dish type's default → the other mode (dish, then type) with a note.
        With no mode anywhere: the dish's default set, else its type's default (central first)."""
        sets = self.db.query(DishServingSet).filter(
            DishServingSet.dish_id == dish_id, DishServingSet.set_type == "serving"
        ).order_by(DishServingSet.id).all()
        ed = event_dish or next((d for d in event.dishes if d.dish_id == dish_id), None)
        dish = self.db.get(Dish, dish_id)
        kind = "real" if event.is_real_dishes else "disposable"
        variants = [row for row in sets if row.serving_mode]
        available = [row for row in variants if row.dishware_type == kind]
        selected = next((row for row in sets if row.id == selected_id), None)
        wanted = (ed.serving_mode if ed else None) or (selected.serving_mode if selected else None) or self._menu_serving_mode(event, ed)

        def own(mode):
            return next((row for row in available if row.serving_mode == mode), None)

        if wanted:
            other = "central" if wanted == "personal" else "personal"
            found = own(wanted) or self._dish_type_default_set(event, dish, wanted)
            if found:
                return found
            fallback = own(other) or self._dish_type_default_set(event, dish, other)
            if fallback is not None:
                label = {"personal": "אישית", "central": "מרכזית"}
                note = (f"{dish.name if dish else dish_id}: אין כלים להגשה {label[wanted]}, ולכן נספרו הכלים של הגשה "
                        f"{label[other]}. אפשר לקבוע במנה או בברירות המחדל לפי סוג מנה")
                if isinstance(fallback, SimpleNamespace):
                    fallback.fallback_note = note
                else:
                    fallback = SimpleNamespace(id=fallback.id, name=fallback.name, serving_mode=fallback.serving_mode,
                                               dishware_type=fallback.dishware_type, is_default=fallback.is_default,
                                               template_id=fallback.template_id, items=list(fallback.items), fallback_note=note)
                return fallback
            return None
        if available:
            return next((row for row in available if row.is_default), None) or available[0]
        if not variants:
            legacy = self._resolve_set(dish_id, "serving", selected_id)
            if legacy:
                return legacy
        return self._dish_type_default_set(event, dish, "central") or self._dish_type_default_set(event, dish, "personal")

    def _place_setting_count(self, event):
        guests = max(0, event.guest_count or 0)
        if self._menu_calculation_profile(event)[0] != "sweet":
            return guests
        settings = self.get_settings(event.id, create=False)
        if settings and settings.full_setting:
            return guests
        return math.ceil(guests * number(self.config(event)["tables"]["sweet_share"]))

    def _tray_leftovers(self, event) -> list[CalculationRequirement]:
        return [self._tool_req("tray_leftovers", "קופסת שאריות 1 ליטר", tray.tray_count, "יחידות", "קופסת שאריות אחת לכל מגש", None, False)
                for tray in event.tray_selections]

    def _manual_tools(self, event, trace) -> list[CalculationRequirement]:
        rows = self.db.query(EventManualToolRow).filter(EventManualToolRow.event_id == event.id).all()
        result = []
        for row in rows:
            tool = self.db.query(Tool).filter(Tool.id == row.tool_id).first() if row.tool_id else None
            result.append(self._tool_req("manual_tool", row.name or (tool.name if tool else "כלי ידני"), row.quantity, "יחידות", "שורה ידנית באירוע", row.tool_id, row.is_reusable))
        return result

    def _selection_map(self, event_id: int, set_type: str) -> dict[tuple[str, int], int]:
        rows = (
            self.db.query(EventDishServingSelection)
            .filter(EventDishServingSelection.event_id == event_id)
            .filter(EventDishServingSelection.set_type == set_type)
            .all()
        )
        result = {}
        for row in rows:
            if row.event_dish_id:
                result[("dish", row.event_dish_id)] = row.set_id
            if row.event_tray_selection_id:
                result[("tray", row.event_tray_selection_id)] = row.set_id
            result[("dish_id", row.dish_id)] = row.set_id
        return result

    def _resolve_set(self, dish_id: int, set_type: str, selected_set_id: int | None) -> DishServingSet | None:
        if selected_set_id:
            row = self.db.query(DishServingSet).filter(DishServingSet.id == selected_set_id, DishServingSet.dish_id == dish_id, DishServingSet.set_type == set_type).first()
            if row:
                return row
        return (
            self.db.query(DishServingSet)
            .filter(DishServingSet.dish_id == dish_id)
            .filter(DishServingSet.set_type == set_type)
            .filter(DishServingSet.is_default == True)  # noqa: E712
            .first()
        )

    def _quantity_by_basis(self, quantity: float, basis: str, event: Event, unit_count: int, settings) -> float:
        if basis == "place_setting":
            return quantity * self._place_setting_count(event)
        if basis == "serving_group":
            return quantity * self.set_tables(event)
        if basis == "event":
            return quantity
        if basis == "table":
            return quantity * self.table_count(event)
        if basis == "guest":
            return quantity * (event.guest_count or 1)
        return quantity * unit_count

    def _product_req(self, source, name, qty, unit, formula, raw, product_id=None) -> CalculationRequirement:
        return CalculationRequirement(
            source_type=source,
            item_type="product",
            product_id=product_id,
            name=name,
            quantity=round(float(qty), 4),
            raw_quantity=round(float(raw), 4),
            unit=unit,
            formula_label=formula,
        )

    def _tool_req(self, source, name, qty, unit, formula, tool_id=None, is_reusable=False) -> CalculationRequirement:
        return CalculationRequirement(
            source_type=source,
            item_type="tool",
            tool_id=tool_id,
            name=name,
            quantity=math.ceil(float(qty)),
            raw_quantity=round(float(qty), 4),
            unit=unit,
            formula_label=formula,
            is_reusable=is_reusable,
        )

    def _tool_is_reusable(self, tool: Tool | None, override: bool | None = None) -> bool:
        if override is not None:
            return bool(override)
        if not tool:
            return False
        return tool.sub_category == ToolSubCategory.REAL

    def _enrich_product_requirements(self, rows: list[CalculationRequirement]) -> list[CalculationRequirement]:
        grouped: dict[tuple[Any, str, str], CalculationRequirement] = {}
        all_products = self.db.query(Product).all()
        product_by_name = {p.name: p for p in all_products if not p.is_deleted}
        product_by_id = {p.id: p for p in all_products}
        for row in rows:
            product = product_by_id.get(row.product_id) if row.product_id else (None if row.source_type in ("drink", "rolls") or row.source_type.startswith("workbook") else product_by_name.get(row.name))
            if product and row.source_type in CONVERTED_SOURCES:
                target_unit = product.unit.value if hasattr(product.unit, 'value') else str(product.unit)
                if (row.details or {}).get("whole_trays") and target_unit == UnitType.UNIT.value:
                    row.unit = target_unit  # the trays are kept in the stock by the piece
                converted = self.convert(row.quantity, row.unit, target_unit)
                if converted is None:
                    row.details = {**(row.details or {}), 'unit_warning': (f'{row.name}: ' if row.source_type not in ('workbook', 'salad_garnish') else '') + f'אין המרה מ{row.unit} ל{target_unit}, ולכן הכמות לא תרד מהמלאי. מוסיפים המרה בהגדרות, בנושא "יחידות מידה"'}
                    row.product_id = None
                    product = None
                else:
                    row.details = {**(row.details or {}), 'source_quantity': row.quantity, 'source_unit': row.unit}
                    row.quantity = round(converted, 6)
                    row.raw_quantity = self.convert(row.raw_quantity or 0, row.unit, target_unit)
                    row.unit = target_unit
            if product:
                row.product_id = product.id
                row.name = product.name
                row.category = product.category.value if hasattr(product.category, "value") else str(product.category)
                row.package_quantity = product.package_quantity
                row.available_in_stock = product.quantity_in_stock or 0
                row.need_to_buy_quantity = max(0, row.quantity - row.available_in_stock)
                row.packages_to_buy = math.ceil(row.need_to_buy_quantity / product.package_quantity) if product.package_quantity and row.need_to_buy_quantity > 0 else math.ceil(row.need_to_buy_quantity)
                row.estimated_price = round((product_unit_price(product) or 0) * row.need_to_buy_quantity, 2)
            else:
                row.available_in_stock = 0
                row.need_to_buy_quantity = row.quantity
                row.packages_to_buy = math.ceil(row.quantity)
                manual_price = (row.details or {}).get("price_per_unit")
                if manual_price is not None:
                    row.estimated_price = round(float(manual_price or 0) * row.need_to_buy_quantity, 2)
            details = row.details or {}
            key = (row.product_id, row.name, row.unit, details.get("event_dish_id") if details.get("order_quantity") else None)
            if key not in grouped:
                grouped[key] = row
            else:
                existing = grouped[key]
                existing.quantity = round(existing.quantity + row.quantity, 4)
                existing.raw_quantity = round((existing.raw_quantity or 0) + (row.raw_quantity or 0), 4)
                existing.need_to_buy_quantity = max(0, existing.quantity - existing.available_in_stock)
                if existing.package_quantity and existing.need_to_buy_quantity > 0:
                    existing.packages_to_buy = math.ceil(existing.need_to_buy_quantity / existing.package_quantity)
                else:
                    existing.packages_to_buy = math.ceil(existing.need_to_buy_quantity)
                if product:
                    existing.estimated_price = round((product_unit_price(product) or 0) * existing.need_to_buy_quantity, 2)
        return list(grouped.values())

    def _refresh_product_stock(self, rows: list[dict[str, Any]], live: bool = True) -> list[CalculationRequirement]:
        result = [CalculationRequirement(**row) for row in rows]
        if not live:
            return result
        ids = {row.product_id for row in result if row.product_id}
        products = {p.id: p for p in self.db.query(Product).filter(Product.id.in_(ids)).all()} if ids else {}
        for row in result:
            product = products.get(row.product_id)
            if not product:
                continue
            row.available_in_stock = product.quantity_in_stock or 0
            row.need_to_buy_quantity = max(0, row.quantity - row.available_in_stock)
            row.packages_to_buy = (math.ceil(row.need_to_buy_quantity / product.package_quantity)
                                   if product.package_quantity and row.need_to_buy_quantity > 0
                                   else math.ceil(row.need_to_buy_quantity))
            row.estimated_price = round((product_unit_price(product) or 0) * row.need_to_buy_quantity, 2)
        return result

    def _refresh_tool_stock(self, event: Event, rows: list[dict[str, Any]], live: bool = True) -> list[CalculationRequirement]:
        result = [CalculationRequirement(**row) for row in rows]
        if not live:
            return result
        ids = {row.tool_id for row in result if row.tool_id}
        tools = {t.id: t for t in self.db.query(Tool).filter(Tool.id.in_(ids)).all()} if ids else {}
        reserved = self._reserved_by_tool(event)
        for row in result:
            tool = tools.get(row.tool_id)
            if not tool:
                continue
            row.available_in_stock = tool.quantity_in_stock or 0
            row.reserved_quantity = reserved.get(tool.id, 0)
            row.available_after_reservations = (max(0, row.available_in_stock - row.reserved_quantity)
                                                if row.is_reusable else row.available_in_stock)
            row.shortage = max(0, row.quantity - row.available_after_reservations)
            row.need_to_buy_quantity = row.shortage
        return result

    def _enrich_tool_requirements(self, event: Event, rows: list[CalculationRequirement]) -> list[CalculationRequirement]:
        grouped: dict[tuple[Any, str], CalculationRequirement] = {}
        all_tools = self.db.query(Tool).all()
        tool_by_name = {t.name: t for t in all_tools}
        tool_by_id = {t.id: t for t in all_tools}
        reserved = self._reserved_by_tool(event)
        for row in rows:
            row.details = {**(row.details or {}), "contributions": [{"source_type": row.source_type, "quantity": row.quantity, "formula_label": row.formula_label, **(row.details or {})}]}
            tool = tool_by_id.get(row.tool_id) if row.tool_id else (None if row.source_type in ("table_setting", "tray_spare", "serving") else tool_by_name.get(row.name))
            if tool:
                row.tool_id = tool.id
                if row.source_type != "tablecloths":
                    row.name = tool.name
                row.category = tool.category.value if hasattr(tool.category, "value") else str(tool.category)
                row.is_reusable = bool(row.is_reusable or self._tool_is_reusable(tool))
                row.available_in_stock = tool.quantity_in_stock or 0
                row.reserved_quantity = reserved.get(tool.id, 0)
                row.available_after_reservations = max(0, row.available_in_stock - row.reserved_quantity) if row.is_reusable else row.available_in_stock
                row.shortage = max(0, row.quantity - row.available_after_reservations)
                row.need_to_buy_quantity = row.shortage
            key = (row.tool_id, row.name)
            if key not in grouped:
                grouped[key] = row
            else:
                existing = grouped[key]
                existing.quantity += row.quantity
                existing.details["contributions"].extend(row.details["contributions"])
                existing.raw_quantity = (existing.raw_quantity or 0) + (row.raw_quantity or 0)
                existing.shortage = max(0, existing.quantity - existing.available_after_reservations)
                existing.need_to_buy_quantity = existing.shortage
        return list(grouped.values())

    def _reserved_by_tool(self, event: Event) -> dict[int, int]:
        if not event.date:
            return {}
        day_start = datetime.combine(event.date.date(), time.min)
        day_end = day_start + timedelta(days=1)
        rows = (
            self.db.query(ToolReservation)
            .filter(ToolReservation.status == "active")
            .filter(ToolReservation.reserved_for_date >= day_start)
            .filter(ToolReservation.reserved_for_date < day_end)
            .filter(ToolReservation.event_id != event.id)
            .all()
        )
        result: dict[int, int] = defaultdict(int)
        for row in rows:
            result[row.tool_id] += row.quantity
        return result

    def _replace_reservations(self, event: Event, tool_requirements: list[CalculationRequirement]) -> None:
        self.release_reservations(event.id)
        for req in tool_requirements:
            if req.is_reusable and req.tool_id and req.quantity > 0 and event.date:
                self.db.add(
                    ToolReservation(
                        event_id=event.id,
                        tool_id=req.tool_id,
                        quantity=math.ceil(req.quantity),
                        reserved_for_date=event.date,
                        status="active",
                    )
                )

