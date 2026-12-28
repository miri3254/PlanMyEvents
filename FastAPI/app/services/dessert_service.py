"""Desserts: the list and rules edited in Settings, and what each event chose (user 2026-12-26)."""
from __future__ import annotations

from copy import deepcopy

from sqlalchemy.orm import Session

from app.core.enums import EventStatus
from app.models.calculation import EventCalculationSettings
from app.models.dessert import DessertConfig, EventDessertChoice
from app.models.event import Event
from app.models.product import Product
from app.services import dessert_rules
from app.services.settings_links import LinkResolver
from app.utils.errors import AppException

FROZEN_STATUSES = {EventStatus.APPROVED.value, EventStatus.COMPLETED.value}


class DessertService:
    def __init__(self, db: Session):
        self.db = db

    # ── Settings ──────────────────────────────────────────────────────
    def _config_row(self) -> DessertConfig | None:
        return self.db.query(DessertConfig).order_by(DessertConfig.id).first()

    def get_config(self) -> dict:
        row = self._config_row()
        config = deepcopy(row.payload if row else dessert_rules.EMPTY_CONFIG)
        if not config.get("sets"):
            config["sets"] = [dessert_rules.default_set(config)]
        LinkResolver(self.db).desserts(config)
        return {**config, **dessert_rules.PERCENT_OF_TOTAL}

    def save_config(self, data) -> dict:
        """Replaces the whole list. An existing dessert or set keeps its id; ids of deleted ones are never reused.
        A set may point at a dessert of the same save by the temporary (negative) id the screen gave it."""
        row = self._config_row()
        current = row.payload if row else dessert_rules.EMPTY_CONFIG
        known = {item["id"] for item in current["items"]}
        next_id = max([current.get("next_id", 1), *(i + 1 for i in known)])
        names, used, items, saved_ids = set(), set(), [], {}
        for item in data.items:
            values = item.model_dump()
            if values["product_id"]:
                product = self.db.get(Product, values["product_id"])
                if not product or product.is_deleted:
                    raise AppException(422, f"המוצר שמקושר לקינוח '{values['name']}' כבר לא קיים במלאי")
                values["name"] = product.name  # a dessert is a stock product (user 2026-12-28)
            if values["name"] in names:
                raise AppException(422, f"הקינוח '{values['name']}' מופיע פעמיים ברשימה")
            names.add(values["name"])
            if values["id"] not in known or values["id"] in used:
                values["id"], next_id = next_id, next_id + 1
            used.add(values["id"])
            items.append(values)
            if item.id is not None:
                saved_ids.setdefault(item.id, values["id"])
        payload = {"per_guest": data.per_guest, "pricing_mode": data.pricing_mode, "price": data.price,
                   "items": items, "next_id": next_id}
        payload["sets"], payload["next_set_id"] = self._saved_sets(data.sets, current, payload, saved_ids)
        in_default = {entry["dessert_id"] for s in payload["sets"] if s["is_default"] for entry in s["items"]}
        for values in items:
            values["is_default"] = values["id"] in in_default
        if row:
            row.payload = payload
        else:
            self.db.add(DessertConfig(payload=payload))
        self.db.flush()
        return deepcopy(payload)

    @staticmethod
    def _saved_sets(sets, current: dict, payload: dict, saved_ids: dict[int, int]) -> tuple[list[dict], int]:
        if not sets:
            return [dessert_rules.default_set(payload)], current.get("next_set_id", 2)
        known = {s["id"] for s in current.get("sets") or [dessert_rules.default_set(current)]}
        next_id = max([current.get("next_set_id", 2), *(i + 1 for i in known)])
        names, used, saved = set(), set(), []
        default = next((index for index, s in enumerate(sets) if s.is_default), 0)
        for index, item in enumerate(sets):
            if item.name in names:
                raise AppException(422, f"הסט '{item.name}' מופיע פעמיים")
            names.add(item.name)
            set_id = item.id
            if set_id not in known or set_id in used:
                set_id, next_id = next_id, next_id + 1
            used.add(set_id)
            # A dessert that was deleted from the list leaves its sets too.
            entries = {saved_ids[e.dessert_id]: e.percent for e in item.items if e.dessert_id in saved_ids}
            saved.append({"id": set_id, "name": item.name, "is_default": index == default,
                          "items": [{"dessert_id": key, "percent": value} for key, value in entries.items()]})
        return saved, next_id

    @staticmethod
    def preview(data, guests: int) -> list[dict]:
        """What each set of the (not yet saved) settings gives for a number of guests."""
        config = {**data.model_dump(), **dessert_rules.PERCENT_OF_TOTAL}
        config["items"] = [item for item in config["items"] if item["id"] is not None]
        result = []
        for entry in config["sets"] or []:
            rows = dessert_rules.quantities({**config, "sets": [entry]}, None, guests)
            result.append({"set_id": entry["id"], "total": sum(row["quantity"] for row in rows),
                           "quantities": {row["item"]["id"]: row["quantity"] for row in rows}})
        return result

    # ── one event ─────────────────────────────────────────────────────
    def _choice_row(self, event_id: int | None) -> EventDessertChoice | None:
        if not event_id:
            return None
        return self.db.query(EventDessertChoice).filter(EventDessertChoice.event_id == event_id).first()

    def choice(self, event_id: int | None) -> dict:
        row = self._choice_row(event_id)
        return dict(row.payload or {}) if row else {}

    def _write(self, event_id: int, payload: dict) -> None:
        row = self._choice_row(event_id)
        if row:
            row.payload = payload  # new dict: JSON columns only notice reassignment
        else:
            self.db.add(EventDessertChoice(event_id=event_id, payload=payload))
        self.db.flush()

    def config_for(self, event_id: int | None, enabled: bool = True) -> dict:
        """Settings as they are now for a draft (or an event without desserts); as they were at approval
        for an approved event."""
        frozen = self.choice(event_id).get("config")
        if frozen and enabled:
            return frozen
        if event_id and enabled:
            status = self.db.query(Event.status).filter(Event.id == event_id).scalar()
            if getattr(status, "value", status) in FROZEN_STATUSES:
                return dessert_rules.DEFAULT_CONFIG  # approved before desserts were editable
        return self.get_config()

    def freeze(self, event_id: int) -> None:
        self._write(event_id, {**self.choice(event_id), "config": self.get_config()})

    def unfreeze(self, event_id: int) -> None:
        choice = self.choice(event_id)
        if choice.pop("config", None):
            self._write(event_id, choice)

    def set_choice(self, event_id: int, selected: list[int] | None, quantities: dict[int, int | None], enabled: bool,
                   set_id: int | None = None) -> None:
        config = self.config_for(event_id, enabled)
        known = {item["id"] for item in config["items"]}
        if set_id is not None and set_id not in {s["id"] for s in config.get("sets") or []}:
            set_id = None  # the set was deleted meanwhile: the default one
        chosen = None if selected is None else [i for i in dict.fromkeys(selected) if i in known]
        typed = {str(key): value for key, value in quantities.items()
                 if value is not None and key in known and (chosen is None or key in chosen)}
        self._write(event_id, {**self.choice(event_id), "set_id": set_id, "selected": chosen, "quantities": typed})

    def charge(self, event_id: int | None, settings: EventCalculationSettings | None, guests: int) -> dict | None:
        if not settings or not settings.desserts_enabled:
            return None
        return dessert_rules.client_charge(self.config_for(event_id), self.choice(event_id), guests)

    def draft_events_with_desserts(self) -> list[Event]:
        return (self.db.query(Event)
                .join(EventCalculationSettings, EventCalculationSettings.event_id == Event.id)
                .filter(Event.is_deleted == False, Event.status == EventStatus.DRAFT,  # noqa: E712
                        EventCalculationSettings.desserts_enabled == True).all())  # noqa: E712

    def event_summary(self, event: Event, settings: EventCalculationSettings | None) -> dict:
        """The event screen's dessert panel: every dessert, what is chosen, quantities and the charge."""
        enabled = bool(settings and settings.desserts_enabled)
        config, choice = self.config_for(event.id, enabled), self.choice(event.id)
        guests = event.guest_count or 0
        rows = {row["item"]["id"]: row for row in dessert_rules.quantities(config, choice, guests)}
        charge = dessert_rules.client_charge(config, choice, guests)
        active = dessert_rules.active_set(config, choice)
        percents = dessert_rules.percents(config, choice)
        return {
            "enabled": enabled,
            "per_guest": config["per_guest"],
            "set_id": active["id"] if active else None,
            "sets": [{"id": s["id"], "name": s["name"]} for s in config.get("sets") or []],
            "pricing_mode": config["pricing_mode"],
            "pricing_label": dessert_rules.PRICING_LABELS[config["pricing_mode"]],
            "total_quantity": sum(row["quantity"] for row in rows.values()) if enabled else 0,
            "client_charge": charge["amount"] if enabled else 0,
            "charge_formula": charge["formula"] if enabled else "",
            "options": [{
                "id": item["id"], "name": item["name"], "selected": item["id"] in rows,
                "quantity": rows[item["id"]]["quantity"] if item["id"] in rows else 0,
                "manual": item["id"] in rows and rows[item["id"]]["manual"],
                "percent": percents.get(item["id"]),
                "client_price": item.get("client_price") or 0,
            } for item in config["items"]],
        }
