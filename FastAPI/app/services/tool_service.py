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
from app.services.usage_service import UsageService, bulk_delete_message, ensure_unused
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
        ensure_unused(tool.name, UsageService(self.db).tool(tool_id), "להחליף אותו שם קודם, או לאחד אותו עם כלי אחר.")
        self.repo.soft_delete(tool)
        self.audit.log("tool", tool_id, AuditAction.DELETED.value)
        self.db.commit()
        return {"success": True, "message": "הכלי נמחק בהצלחה"}

    # ── MERGE (user 2026-12-09: one physical item listed twice splits the stock) ──

    def merge_into(self, source_id: int, target_id: int) -> dict:
        """Fold a duplicate tool into the one that stays: its stock is added, every kit, dish, menu
        table setting, event row and reservation that used it now uses the kept tool, and the duplicate
        is deleted (soft). Approved events keep their frozen amounts; only the tool they point at changes."""
        from app.models.calculation import (DishServingSetItem, EventCalculationSettings, EventManualToolRow,
                                            ServingTemplateItem, ToolReservation)
        from app.models.dish import ServingDish
        from app.models.menu import MenuTemplate

        if source_id == target_id:
            raise AppException(422, "יש לבחור כלי אחר לאיחוד")
        source, target = self._get_or_404(source_id), self._get_or_404(target_id)
        if source.sub_category and target.sub_category and source.sub_category != target.sub_category:
            raise AppException(422, "אפשר לאחד רק כלים מאותו סוג (חד פעמי עם חד פעמי, אמיתי עם אמיתי)")

        target.quantity_in_stock = (target.quantity_in_stock or 0) + (source.quantity_in_stock or 0)
        if not target.price_per_unit and source.price_per_unit:
            target.price_per_unit = source.price_per_unit
            target.package_price = source.package_price
            target.package_quantity = source.package_quantity
        for field in ("brand", "color", "size", "description"):
            if not getattr(target, field) and getattr(source, field):
                setattr(target, field, getattr(source, field))

        moved = 0
        for model in (DishServingSetItem, EventManualToolRow, ToolReservation, ServingDish, ServingTemplateItem):
            moved += self.db.query(model).filter(model.tool_id == source_id).update(
                {model.tool_id: target_id}, synchronize_session=False)
        moved += self.db.query(EventCalculationSettings).filter(EventCalculationSettings.tablecloth_tool_id == source_id).update(
            {EventCalculationSettings.tablecloth_tool_id: target_id}, synchronize_session=False)

        # A kit that now lists the kept tool twice for the same dishware keeps one row.
        seen = set()
        for item in self.db.query(ServingTemplateItem).filter(ServingTemplateItem.tool_id == target_id).order_by(ServingTemplateItem.id):
            key = (item.template_id, item.dishware_type)
            if key in seen:
                self.db.delete(item)
            seen.add(key)

        def repoint(rows, keys):
            changed = False
            for row in rows or []:
                for key in keys:
                    if isinstance(row, dict) and row.get(key) == source_id:
                        row[key] = target_id
                        changed = True
            return changed

        for menu in self.db.query(MenuTemplate).filter(MenuTemplate.table_setting_items.isnot(None)):
            items = [dict(row) for row in menu.table_setting_items or []]
            if repoint(items, ("disposable_tool_id", "real_tool_id")):
                menu.table_setting_items = items
                moved += 1
        for settings in self.db.query(EventCalculationSettings).filter(EventCalculationSettings.event_tool_set_items.isnot(None)):
            items = [dict(row) for row in settings.event_tool_set_items or []]
            if repoint(items, ("tool_id",)):
                settings.event_tool_set_items = items
                moved += 1

        self._repoint_events(source_id, target_id)
        self.repo.soft_delete(source)
        self.audit.log("tool", source_id, AuditAction.DELETED.value)
        self.audit.log("tool", target_id, AuditAction.UPDATED.value)
        self.db.commit()
        logger.info(f"כלי אוחד: {source.name} (ID={source_id}) → {target.name} (ID={target_id}), {moved} קישורים")
        return {"success": True, "message": f'"{source.name}" אוחד לתוך "{target.name}"', "count": moved}

    def _repoint_events(self, source_id: int, target_id: int) -> None:
        """Approved events froze which tools they will take: from now on that is the kept tool, otherwise
        its stock would never go down (and 'החזר מלאי' would return units to the deleted one)."""
        from app.models.calculation import EventCalculationSnapshot
        from app.models.event import Event

        def moved(tools: dict | None) -> dict | None:
            if not tools or str(source_id) not in tools:
                return tools
            result = {k: v for k, v in tools.items() if k != str(source_id)}
            result[str(target_id)] = result.get(str(target_id), 0) + tools[str(source_id)]
            return result

        for event in self.db.query(Event).filter(Event.stock_plan.isnot(None)):
            plan = dict(event.stock_plan or {})
            if "tools" in plan:
                plan["tools"] = moved(plan["tools"])
            if plan.get("deducted"):
                plan["deducted"] = {**plan["deducted"], "tools": moved(plan["deducted"].get("tools"))}
            if plan != (event.stock_plan or {}):
                event.stock_plan = plan
        for snapshot in self.db.query(EventCalculationSnapshot).filter(
                EventCalculationSnapshot.calculation_type == "tool_requirements"):
            rows = [dict(row) for row in snapshot.payload or []]
            if any(row.get("tool_id") == source_id for row in rows):
                snapshot.payload = [{**row, "tool_id": target_id} if row.get("tool_id") == source_id else row for row in rows]
        self.db.flush()

    # ── BULK ──────────────────────────────────────────────────────────

    def bulk_delete(self, ids: list[int]) -> dict:
        deleted, blocked = 0, []
        usage = UsageService(self.db)
        for tool_id in ids:
            tool = self.repo.get_by_id(tool_id)
            if tool and usage.tool(tool_id):
                blocked.append(tool.name)
            elif tool:
                self.repo.soft_delete(tool)
                self.audit.log("tool", tool_id, AuditAction.DELETED.value)
                deleted += 1
        self.db.commit()
        return {
            "success": True,
            "message": bulk_delete_message(deleted, blocked),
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
