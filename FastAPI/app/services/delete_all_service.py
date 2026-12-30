"""Emptying one table, or the whole system (user 2026-12-30). A backup is always made first; without it nothing
is deleted.

One table keeps the rule of a single delete: what dishes, kits or open events still use stays, and the
screen says where it is used. The whole system is really emptied; the settings stay unless asked otherwise.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.enums import AuditAction, EventStatus
from app.db import upgrade
from app.db.base import Base
from app.models.calculation import DishServingSet, DishTypeServingTemplate, ServingTemplate
from app.models.calculation_config import CalculationConfig
from app.models.dessert import DessertConfig
from app.models.dish import Dish
from app.models.document_text import DocumentText
from app.models.event import Event
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.models.table_setting import TableSettingKind
from app.models.tool import Tool
from app.repositories.audit_repo import AuditRepository
from app.repositories.base_repo import BaseRepository
from app.services.event_service import EventService
from app.services.table_setting_rules import MENU_FIELDS
from app.services.table_setting_service import TableSettingService
from app.services.unit_conversion_service import UnitConversionService
from app.services.usage_service import UsageService
from app.utils.app_logging import logger
from app.utils.errors import AppException

BACKUP_PREFIX = "before_delete"
CATALOG = {"products": Product, "tools": Tool, "dishes": Dish, "menus": MenuTemplate}
KINDS = {**CATALOG, "events": Event, "serving_templates": ServingTemplate, "table_settings": TableSettingKind}
# How the rows of Settings point at each table.
LINKS = {"products": "product_id", "tools": "tool_id", "dishes": "dish_id", "menus": "menu_id"}
# What stays when the whole system is emptied without the settings.
SETTINGS_TABLES = {"calculation_config", "dessert_config", "lookup_data", "document_texts", "delivery_note_templates",
                   "unit_conversions"}


def _without_links(value, field: str, ids: set[int] | None):
    """A copy of a Settings payload that no longer points at these rows (ids None = at any row)."""
    if isinstance(value, list):
        return [_without_links(item, field, ids) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == field:
            result[key] = None if ids is None or item in ids else item
        elif key == f"{field}s":
            result[key] = [i for i in item or [] if ids is not None and i not in ids]
        else:
            result[key] = _without_links(item, field, ids)
    return result


class DeleteAllService:
    def __init__(self, db: Session):
        self.db = db

    # ── before deleting ───────────────────────────────────────────────
    def _rows(self, kind: str) -> list:
        if kind not in KINDS:
            raise AppException(404, "הטבלה לא מוכרת")
        model = KINDS[kind]
        rows = self.db.query(model).filter(model.is_deleted == False).order_by(model.id).all()  # noqa: E712
        if kind == "table_settings":  # every group always has a default set; an empty one is nothing to delete
            rows = [row for row in rows if not row.is_default or row.items]
        return rows

    def _split(self, kind: str) -> tuple[list, list[dict]]:
        """(what can be deleted, what stays and where it is used)"""
        rows = self._rows(kind)
        if kind not in CATALOG:
            return rows, []
        usage = UsageService(self.db)
        # A row of Settings alone holds nothing back, unless open events are calculated by it.
        with_settings = usage.has_open_events()
        check = {"products": lambda r: usage.product(r.id, with_settings), "tools": lambda r: usage.tool(r.id, with_settings),
                 "dishes": lambda r: usage.dish(r.id, with_settings), "menus": lambda r: usage.menu(r, with_settings)}[kind]
        free, kept = [], []
        for row in rows:
            used = check(row)
            if used:
                kept.append({"name": row.name, "used_in": "; ".join(used)})
            else:
                free.append(row)
        return free, kept

    @staticmethod
    def _took_stock(row: Event) -> bool:
        """Its stock went down before the event took place, so the goods are still there."""
        return row.stock_deducted_at is not None and row.status != EventStatus.COMPLETED

    def preview(self, kind: str) -> dict:
        free, kept = self._split(kind)
        return {"count": len(free), "kept": kept,
                "took_stock": sum(map(self._took_stock, free)) if kind == "events" else 0}

    # ── one table ─────────────────────────────────────────────────────
    def delete_kind(self, kind: str, restore_stock: bool = False) -> dict:
        rows, kept = self._split(kind)
        if not rows:
            return {"deleted": 0, "kept": kept, "backup": None}
        backup = self._backup()
        ids = {row.id for row in rows}
        if kind == "events":
            self._delete_events(rows, restore_stock)
        elif kind == "serving_templates":
            self.db.query(DishServingSet).filter(DishServingSet.template_id.in_(ids)).delete(synchronize_session=False)
            self.db.query(DishTypeServingTemplate).filter(DishTypeServingTemplate.template_id.in_(ids)).delete(synchronize_session=False)
            for row in rows:
                self.db.delete(row)
        elif kind == "table_settings":
            for field in MENU_FIELDS.values():
                self.db.query(MenuTemplate).update({getattr(MenuTemplate, field): None}, synchronize_session=False)
            for row in rows:
                row.is_deleted = True
            self.db.flush()
            TableSettingService(self.db).ensure_defaults()
        else:
            repo = BaseRepository(CATALOG[kind], self.db)
            for row in rows:
                repo.soft_delete(row)
            self._unlink(kind, ids)
        AuditRepository(self.db).log(kind, 0, AuditAction.DELETED.value, {"all": len(rows)})
        self.db.commit()
        logger.info(f"Delete all {kind}: {len(rows)} deleted, {len(kept)} kept, backup {backup}")
        return {"deleted": len(rows), "kept": kept, "backup": backup}

    def _delete_events(self, rows: list[Event], restore_stock: bool) -> None:
        service = EventService(self.db)
        for row in rows:
            if restore_stock and self._took_stock(row):
                service._restore_inventory(row)
            service.calculations.release_reservations(row.id)
            service.repo.soft_delete(row)

    def _unlink(self, kind: str, ids: set[int] | None = None) -> None:
        for model in (CalculationConfig, DessertConfig):
            for row in self.db.query(model):
                row.payload = _without_links(row.payload, LINKS[kind], ids)

    # ── everything ────────────────────────────────────────────────────
    def delete_everything(self, reset_settings: bool = False) -> dict:
        backup = self._backup()
        self.db.query(DocumentText).filter(DocumentText.event_id.isnot(None)).delete(synchronize_session=False)
        for table in reversed(Base.metadata.sorted_tables):
            if reset_settings or table.name not in SETTINGS_TABLES:
                self.db.execute(delete(table))
        self.db.expire_all()
        if not reset_settings:
            for kind in LINKS:  # ids start again from 1, so an old link would point at something else
                self._unlink(kind)
        self.db.commit()
        if reset_settings:
            UnitConversionService(self.db).seed_system_conversions()
            self.db.commit()
        logger.info(f"Everything was deleted (settings too: {reset_settings}), backup {backup}")
        return {"backup": backup}

    def _backup(self) -> str | None:
        """None only for a database that is not a file (tests)."""
        path = self.db.get_bind().url.database
        if not path or path == ":memory:":
            return None
        try:
            return upgrade.backup_beside(Path(path), BACKUP_PREFIX).name
        except Exception as exc:
            logger.error(f"Delete all: the backup failed: {exc}", exc_info=True)
            raise AppException(500, "לא נמחק כלום, כי הגיבוי שלפני המחיקה לא נשמר. כדאי לבדוק שיש מקום פנוי במחשב ולנסות שוב.") from exc
