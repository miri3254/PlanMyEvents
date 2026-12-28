"""Per-guest tool sets: the default of each group, further kinds, and what a menu uses."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.calculation import EventCalculationSettings
from app.models.menu import MenuTemplate
from app.models.table_setting import TableSettingKind
from app.models.tool import Tool
from app.services.calculation_config import CalculationConfigService
from app.services.table_setting_rules import DEFAULT_NAMES, GROUPS, MENU_FIELDS, SHARED_PROFILES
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

    def _of_group(self, kind_id: int | None, group: str) -> TableSettingKind | None:
        return self._active().filter(TableSettingKind.id == kind_id, TableSettingKind.group == group).first() if kind_id else None

    def for_menu(self, template: MenuTemplate, group: str, profiles: list[str]) -> tuple[TableSettingKind | None, str]:
        """(the set, where it comes from): what the menu chose, else (nothing chosen, or it was deleted) the
        default of its calculation row (profile_keys), else the default of the group."""
        kind = self._of_group(getattr(template, MENU_FIELDS[group]), group)
        if kind:
            return kind, "menu"
        if group != "tray":
            owners = {key: k for k in self._active().filter(TableSettingKind.group == group) for key in k.default_profiles or []}
            kind = next((owners[key] for key in profiles if key in owners), None)
            if kind:
                return kind, "profile"
        return self.find_default(group), "default"

    def for_event(self, template: MenuTemplate, group: str, profiles: list[str], own: dict | None) -> dict:
        """What one event uses: {"group", "source", "kind", "name", "rows"}. Source "event" = chosen or
        edited in the event; a choice for the other kind of dishware does not count."""
        kind, source = self.for_menu(template, group, profiles)
        result = {"group": group, "source": source, "kind": kind, "name": kind.name if kind else "", "menu_name": kind.name if kind else "",
                  "rows": self.rows(kind) if kind else [], "edited": False}
        if not own or own.get("group") != group:
            return result
        if own.get("items") is not None:
            return {**result, "source": "event", "kind": None, "name": "סט של האירוע הזה", "rows": self.rows(own["items"]), "edited": True}
        chosen = self._of_group(own.get("kind_id"), group)
        return {**result, "source": "event", "kind": chosen, "name": chosen.name, "rows": self.rows(chosen)} if chosen else result

    def clean_event_setting(self, own: dict | None) -> dict | None:
        if not own:
            return None
        if own.get("items") is not None:
            return {"group": own["group"], "kind_id": None, "items": self._clean_items(own["items"])}
        if own.get("kind_id"):
            return {"group": own["group"], "kind_id": self.get(own["kind_id"], own["group"]).id, "items": None}
        return None

    def _tools(self, items: list[dict]) -> dict[int, Tool]:
        ids = {item["tool_id"] for item in items if item.get("tool_id")}
        if not ids:
            return {}
        return {t.id: t for t in self.db.query(Tool).filter(Tool.id.in_(ids), Tool.is_deleted == False)}  # noqa: E712

    def rows(self, source: TableSettingKind | list[dict]) -> list[dict]:
        """The rows with their live tool: {"name", "tool", "quantity", "quantity_basis"}."""
        items = (source if isinstance(source, list) else source.items) or []
        tools = self._tools(items)
        result = []
        for item in items:
            tool = tools.get(item.get("tool_id"))
            result.append({**item, "tool": tool, "name": item.get("name") or (tool.name if tool else "כלי שנמחק")})
        return result

    def serialize(self, kind: TableSettingKind) -> dict:
        field = getattr(MenuTemplate, MENU_FIELDS[kind.group])
        menus = self.db.query(MenuTemplate.name).filter(field == kind.id, MenuTemplate.is_deleted == False).order_by(MenuTemplate.name)  # noqa: E712
        return {
            "id": kind.id, "name": kind.name, "group": kind.group, "is_default": kind.is_default,
            "menu_names": [name for (name,) in menus],
            "default_profiles": kind.default_profiles or [],
            "items": self.plain_rows(self.rows(kind)),
        }

    @staticmethod
    def plain_rows(rows: list[dict]) -> list[dict]:
        return [{"name": row["name"], "tool_id": row["tool"].id if row["tool"] else None,
                 "tool_name": row["tool"].name if row["tool"] else None,
                 "quantity": row["quantity"], "quantity_basis": row["quantity_basis"]} for row in rows]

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
        if data.get("default_profiles") is not None:
            self._set_profiles(kind, data["default_profiles"])
        self.db.commit()
        return self.serialize(kind)

    def _set_profiles(self, kind: TableSettingKind, profiles: list[str]) -> None:
        """A kind of menu has one default set in each group, so another set gives it up."""
        if profiles and kind.group == "tray":
            raise AppException(422, "בתפריט מגשים יש ברירת מחדל אחת")
        rows = {row["key"] for row in CalculationConfigService(self.db).get()["menu_rows"]}
        if set(profiles) - rows - set(kind.default_profiles or []) - set(SHARED_PROFILES):
            raise AppException(422, "סוג התפריט כבר לא קיים בהגדרות")
        for other in self._active().filter(TableSettingKind.group == kind.group, TableSettingKind.id != kind.id):
            left = [p for p in other.default_profiles or [] if p not in profiles]
            if left != (other.default_profiles or []):
                other.default_profiles = left
        kind.default_profiles = list(dict.fromkeys(profiles))

    def drop_missing_rows(self) -> None:
        """A calculation row was deleted: no set stays its default."""
        rows = {row["key"] for row in CalculationConfigService(self.db).get()["menu_rows"]} | set(SHARED_PROFILES)
        for kind in self._active():
            left = [key for key in kind.default_profiles or [] if key in rows]
            if left != (kind.default_profiles or []):
                kind.default_profiles = left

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
        for settings in self._event_settings():
            own = settings.table_setting
            if any(item.get("tool_id") == source_id for item in own.get("items") or []):
                settings.table_setting = {**own, "items": [
                    {**item, "tool_id": target_id} if item.get("tool_id") == source_id else item for item in own["items"]]}
                moved += 1
        return moved

    def _event_settings(self) -> list[EventCalculationSettings]:
        return [s for s in self.db.query(EventCalculationSettings).filter(EventCalculationSettings.table_setting.isnot(None))
                if isinstance(s.table_setting, dict)]  # a JSON null is not an SQL NULL

    def events_using_tool(self, tool_id: int) -> set[int]:
        return {s.event_id for s in self._event_settings()
                if any(item.get("tool_id") == tool_id for item in s.table_setting.get("items") or [])}
