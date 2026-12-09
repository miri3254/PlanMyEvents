"""
Tool service — CRUD + bulk operations for kitchen/serving tools.
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.repositories.tool_repo import ToolRepository
from app.repositories.audit_repo import AuditRepository
from app.models.tool import Tool
from app.core.enums import AuditAction
from app.schemas.tool import ToolCreate, ToolUpdate, ToolResponse
from app.utils.errors import AppException
from app.utils.app_logging import logger


class ToolService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ToolRepository(db)
        self.audit = AuditRepository(db)

    def _get_or_404(self, tool_id: int) -> Tool:
        tool = self.repo.get_by_id(tool_id)
        if not tool:
            raise AppException(404, "כלי לא נמצא")
        return tool

    @staticmethod
    def _sync_unit_price(tool: Tool) -> None:
        """A package price sets the unit price: package price / units in the package."""
        if tool.package_price is not None:
            tool.price_per_unit = round(tool.package_price / max(1, tool.package_quantity or 1), 4)

    def _response(self, tool: Tool) -> dict:
        return ToolResponse.from_model(tool).model_dump()

    # ── LIST / GET ────────────────────────────────────────────────────

    def get_tools(self, **kwargs) -> tuple[list[dict], int]:
        tools, total = self.repo.get_list(**kwargs)
        return [self._response(t) for t in tools], total

    def get_tool(self, tool_id: int) -> dict:
        tool = self._get_or_404(tool_id)
        return self._response(tool)

    def get_low_stock(self) -> list[dict]:
        tools = self.repo.get_low_stock()
        return [self._response(t) for t in tools]

    # ── CREATE / UPDATE / DELETE ──────────────────────────────────────

    def create_tool(self, data: ToolCreate) -> dict:
        db_tool = Tool(**data.model_dump())
        self._sync_unit_price(db_tool)
        self.repo.create(db_tool)
        self.audit.log("tool", db_tool.id, AuditAction.CREATED.value)
        self.db.commit()
        self.db.refresh(db_tool)
        logger.info(f"כלי נוצר: {db_tool.name} (ID={db_tool.id})")
        return self._response(db_tool)

    def update_tool(self, tool_id: int, data: ToolUpdate) -> dict:
        tool = self._get_or_404(tool_id)
        update_data = data.model_dump(exclude_unset=True)
        self.repo.update(tool, update_data)
        self._sync_unit_price(tool)
        self.audit.log("tool", tool_id, AuditAction.UPDATED.value)
        self.db.commit()
        return self._response(self.repo.get_by_id(tool_id))

    def delete_tool(self, tool_id: int) -> dict:
        tool = self._get_or_404(tool_id)
        self.repo.soft_delete(tool)
        self.audit.log("tool", tool_id, AuditAction.DELETED.value)
        self.db.commit()
        return {"success": True, "message": "הכלי נמחק בהצלחה"}

    def merge_tool(self, source_id: int, target_id: int) -> dict:
        """Merge a duplicate tool into another one (user 2026-12-09).

        Every link (kits, dish sets, table settings, manual event rows, reservations,
        tablecloth settings) moves to the target, the stock is added to the target,
        and the duplicate is deleted. Approved snapshots are left as they were.
        """
        from sqlalchemy.orm.attributes import flag_modified
        from app.models.calculation import (DishServingSetItem, EventCalculationSettings, EventManualToolRow,
                                            ServingTemplateItem, ToolReservation)
        from app.models.dish import ServingDish
        from app.models.menu import MenuTemplate

        if source_id == target_id:
            raise AppException(422, "יש לבחור כלי אחר לאיחוד")
        source, target = self._get_or_404(source_id), self._get_or_404(target_id)
        kind = lambda t: getattr(t.sub_category, "value", t.sub_category)
        if kind(source) != kind(target):
            raise AppException(422, "אפשר לאחד רק כלים מאותו סוג (אמיתי עם אמיתי, חד פעמי עם חד פעמי)")
        moved = 0
        for model, column in ((ServingTemplateItem, "tool_id"), (DishServingSetItem, "tool_id"), (EventManualToolRow, "tool_id"),
                              (ToolReservation, "tool_id"), (ServingDish, "tool_id"), (EventCalculationSettings, "tablecloth_tool_id")):
            moved += self.db.query(model).filter(getattr(model, column) == source_id).update(
                {column: target_id}, synchronize_session=False)
        for menu in self.db.query(MenuTemplate).filter(MenuTemplate.table_setting_items.isnot(None)).all():
            items, changed = list(menu.table_setting_items or []), False
            for item in items:
                for key in ("disposable_tool_id", "real_tool_id"):
                    if item.get(key) == source_id:
                        item[key], changed = target_id, True
            if changed:
                menu.table_setting_items = items
                flag_modified(menu, "table_setting_items")
                moved += 1
        target.quantity_in_stock = (target.quantity_in_stock or 0) + (source.quantity_in_stock or 0)
        target.min_stock_level = max(target.min_stock_level or 0, source.min_stock_level or 0)
        if target.package_price is None and source.package_price is not None:
            target.package_price, target.package_quantity = source.package_price, source.package_quantity
            self._sync_unit_price(target)
        self.repo.soft_delete(source)
        self.audit.log("tool", target_id, AuditAction.UPDATED.value, {"merged_from": source_id, "links_moved": moved})
        self.db.commit()
        logger.info(f"כלי {source.name} (ID={source_id}) אוחד אל {target.name} (ID={target_id})")
        return {"tool": self._response(self.repo.get_by_id(target_id)), "links_moved": moved}

    # ── BULK ──────────────────────────────────────────────────────────

    def bulk_delete(self, ids: list[int]) -> dict:
        deleted = 0
        for tool_id in ids:
            tool = self.repo.get_by_id(tool_id)
            if tool:
                self.repo.soft_delete(tool)
                self.audit.log("tool", tool_id, AuditAction.DELETED.value)
                deleted += 1
        self.db.commit()
        return {
            "success": True,
            "message": f"Deleted {deleted} tools",
            "count": deleted,
            "deleted_count": deleted,
        }

    def bulk_create(self, items: list[ToolCreate]) -> dict:
        tools = [Tool(**item.model_dump()) for item in items]
        for tool in tools:
            self._sync_unit_price(tool)
        created = self.repo.bulk_create(tools)
        self.db.commit()
        logger.info(f"נוצרו {len(created)} כלים בבאלק")
        return {"success": True, "message": f"נוצרו {len(created)} כלים", "count": len(created)}
