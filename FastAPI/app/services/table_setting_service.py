"""Per-guest tool sets: the default of each group, further kinds, and what a menu uses."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.menu import MenuTemplate
from app.models.table_setting import TableSettingKind
from app.models.tool import Tool
from app.services.table_setting_rules import DEFAULT_NAMES, GROUPS, MENU_FIELDS
from app.utils.errors import AppException


class TableSettingService:
    def __init__(self, db: Session):
        self.db = db

    # ── read ──────────────────────────────────────────────────────────
    def _active(self):
        return self.db.query(TableSettingKind).filter(TableSettingKind.is_deleted == False)  # noqa: E712

    def find_default(self, group: str) -> TableSettingKind | None:
        return self._active().filter(TableSettingKind.group == group, TableSettingKind.is_default == True).first()  # noqa: E712

    def ensure_defaults(self) -> None:
        """Every group always has its default set; it starts without tools."""
        for group in GROUPS:
            if not self.find_default(group):
                self.db.add(TableSettingKind(name=DEFAULT_NAMES[group], group=group, is_default=True, items=[]))
        self.db.flush()

    def get(self, kind_id: int, group: str | None = None) -> TableSettingKind:
        kind = self._active().filter(TableSettingKind.id == kind_id).first()
        if not kind or (group and kind.group != group):
            raise AppException(404, "הסט לא נמצא")
        return kind

    def for_menu(self, template: MenuTemplate, group: str) -> TableSettingKind | None:
        """The kind the menu chose, else (nothing chosen, or it was deleted) the default of the group."""
        chosen = getattr(template, MENU_FIELDS[group])
        kind = self._active().filter(TableSettingKind.id == chosen, TableSettingKind.group == group).first() if chosen else None
        return kind or self.find_default(group)

    def _tools(self, items: list[dict]) -> dict[int, Tool]:
        ids = {item["tool_id"] for item in items if item.get("tool_id")}
        if not ids:
            return {}
        return {t.id: t for t in self.db.query(Tool).filter(Tool.id.in_(ids), Tool.is_deleted == False)}  # noqa: E712

    def rows(self, kind: TableSettingKind) -> list[dict]:
        """The rows with their live tool: {"name", "tool", "quantity", "quantity_basis"}."""
        tools = self._tools(kind.items or [])
        result = []
        for item in kind.items or []:
            tool = tools.get(item.get("tool_id"))
            result.append({**item, "tool": tool, "name": item.get("name") or (tool.name if tool else "כלי שנמחק")})
        return result

    def serialize(self, kind: TableSettingKind) -> dict:
        field = getattr(MenuTemplate, MENU_FIELDS[kind.group])
        menus = self.db.query(MenuTemplate.name).filter(field == kind.id, MenuTemplate.is_deleted == False).order_by(MenuTemplate.name)  # noqa: E712
        return {
            "id": kind.id, "name": kind.name, "group": kind.group, "is_default": kind.is_default,
            "menu_names": [name for (name,) in menus],
            "items": [{"name": row["name"], "tool_id": row["tool"].id if row["tool"] else None,
                       "tool_name": row["tool"].name if row["tool"] else None,
                       "quantity": row["quantity"], "quantity_basis": row["quantity_basis"]} for row in self.rows(kind)],
        }

    def list(self) -> list[dict]:
        self.ensure_defaults()
        self.db.commit()
        kinds = self._active().order_by(TableSettingKind.is_default.desc(), TableSettingKind.id).all()
        return [self.serialize(kind) for kind in sorted(kinds, key=lambda k: GROUPS.index(k.group))]

    # ── write ─────────────────────────────────────────────────────────
    def _clean_items(self, items: list[dict]) -> list[dict]:
        tools = self._tools(items)
        result = []
        for item in items:
            tool_id, name = item.get("tool_id"), (item.get("name") or "").strip()
            if tool_id and tool_id not in tools:
                raise AppException(422, "אחד הכלים בסט כבר לא קיים במלאי")
            if not tool_id and not name:
                raise AppException(422, "יש לבחור כלי בכל שורה")
            # The tool's own name is not copied, so a renamed tool is renamed here too.
            if tool_id and name == tools[tool_id].name:
                name = ""
            result.append({"name": name, "tool_id": tool_id or None, "quantity": float(item.get("quantity") or 0),
                           "quantity_basis": item.get("quantity_basis") or "place_setting"})
        return result

    def _free_name(self, name: str, group: str, kind_id: int | None = None) -> str:
        name = " ".join((name or "").split())
        if not name:
            raise AppException(422, "יש להזין שם לסט")
        if self._active().filter(TableSettingKind.group == group, TableSettingKind.name == name,
                                 TableSettingKind.id != (kind_id or 0)).first():
            raise AppException(409, f"כבר קיים סט בשם '{name}'")
        return name

    def create(self, data: dict) -> dict:
        self.ensure_defaults()
        kind = TableSettingKind(name=self._free_name(data["name"], data["group"]), group=data["group"],
                                is_default=False, items=self._clean_items(data.get("items") or []))
        self.db.add(kind)
        self.db.commit()
        return self.serialize(kind)

    def update(self, kind_id: int, data: dict) -> dict:
        kind = self.get(kind_id)
        if data.get("name") is not None:
            kind.name = self._free_name(data["name"], kind.group, kind.id)
        if data.get("items") is not None:
            kind.items = self._clean_items(data["items"])
        if data.get("is_default"):
            self._active().filter(TableSettingKind.group == kind.group, TableSettingKind.id != kind.id).update(
                {TableSettingKind.is_default: False}, synchronize_session="fetch")
            kind.is_default = True
        self.db.commit()
        return self.serialize(kind)

    def delete(self, kind_id: int) -> None:
        kind = self.get(kind_id)
        if kind.is_default:
            raise AppException(409, "אי אפשר למחוק את ברירת המחדל. אפשר לקבוע קודם סט אחר כברירת מחדל.")
        field = getattr(MenuTemplate, MENU_FIELDS[kind.group])
        self.db.query(MenuTemplate).filter(field == kind.id).update({field: None}, synchronize_session="fetch")
        kind.is_deleted = True
        self.db.commit()

    # ── other screens ─────────────────────────────────────────────────
    def validate_menu(self, data: dict) -> None:
        for group, field in MENU_FIELDS.items():
            if data.get(field):
                self.get(data[field], group)

    def names_using_tool(self, tool_id: int) -> list[str]:
        return [k.name for k in self._active() if any(item.get("tool_id") == tool_id for item in k.items or [])]

    def repoint_tool(self, source_id: int, target_id: int) -> int:
        moved = 0
        for kind in self.db.query(TableSettingKind):
            if any(item.get("tool_id") == source_id for item in kind.items or []):
                kind.items = [{**item, "tool_id": target_id} if item.get("tool_id") == source_id else item for item in kind.items]
                moved += 1
        return moved
