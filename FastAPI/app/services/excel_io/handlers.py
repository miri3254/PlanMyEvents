"""What one row of each sheet does. Everything is saved through the services that the screens use, so the
same rules hold (kosher match, prices, stock units). An existing name is updated, a new one is created, and
an empty cell never changes or erases anything.

Every method gets the filled cells of the row as {field: value} and returns CREATED, UPDATED or SKIPPED.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from html import escape

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.enums import EventStatus
from app.models.calculation import DishServingSet, ServingTemplate
from app.models.dish import Dish, DishIngredient
from app.models.event import DeliveryNoteTemplate, Event, EventDish, EventTraySelection
from app.models.menu import DishMenuMapping, MenuCategory, MenuSubMeal, MenuTemplate
from app.models.product import Product
from app.models.tool import Tool
from app.models.unit_conversion import UnitConversion
from app.routers.lookup import LookupValuePayload, add_lookup_value, get_lookup_data
from app.routers.menus import (DishMappingCreateSchema, DishMappingUpdateSchema, MenuCategoryCreateSchema,
                               MenuCategoryUpdateSchema, MenuTemplateCreateSchema, MenuTemplateUpdateSchema,
                               SubMealCreateSchema, SubMealUpdateSchema)
from app.routers.serving_templates import ServingTemplateIn
from app.schemas.calculation import DessertConfigPayload
from app.schemas.dish import DishCreate, DishIngredientCreate, DishIngredientUpdate, DishUpdate
from app.schemas.event import EventCreate, EventDishCreate, EventOwnerCreate, EventTrayCreate, EventTrayUpdate, EventUpdate
from app.schemas.product import ProductCreate, ProductUpdate
from app.schemas.tool import ToolCreate, ToolUpdate
from app.schemas.unit_conversion import UnitConversionCreate, UnitConversionUpdate
from app.services import delivery_notes, guest_limits, save_checks, stock_timing, tray_tablecloths
from app.services.calculation_config import CalculationConfigService
from app.services.dessert_service import DessertService
from app.services.dish_service import DishService
from app.services.document_text_service import DocumentTextService
from app.services.event_service import EventService
from app.services.excel_io.columns import BlockedRow, RowError, clean, name_key, read_cell
from app.services.excel_io.hebrew_date import hebrew_date
from app.services.excel_io.sheets import GENERAL, MENU_PROFILES
from app.services.menu_service import MenuService
from app.services.product_service import ProductService
from app.services.serving_template_service import ServingTemplateService
from app.services.table_setting_service import TableSettingService
from app.services.tool_service import ToolService
from app.services.unit_conversion_service import UnitConversionService
from app.utils.errors import AppException
from app.utils.validation_messages import hebrew_detail

CREATED, UPDATED, SKIPPED = "created", "updated", "skipped"

# kind → (model, "a product", where it is written in the file)
KINDS = {
    "product": (Product, "מוצר", "מוצרים"), "tool": (Tool, "כלי", "כלים"), "dish": (Dish, "מנה", "מנות"),
    "menu": (MenuTemplate, "תפריט", "תפריטים"), "event": (Event, "אירוע", "אירועים"),
    "kit": (ServingTemplate, "ערכת הגשה", "ערכות הגשה"),
}
TOOL_KIND = {"disposable": "חד פעמי", "real": "אמיתי", "tray": "חד פעמי"}
TABLE_GROUP = {"disposable": "חד פעמי", "real": "אמיתי", "tray": "מגשים"}


def _value(field):
    return getattr(field, "value", field)


class Handlers:
    def __init__(self, db: Session):
        self.db = db
        self.warnings: list[str] = []  # of the row being read; the importer collects them
        self.failed: set[tuple[str, str]] = set()  # names whose own row could not be saved
        self._names: dict[str, dict[str, list[int]]] = {}
        self._desserts: dict | None = None
        self._dessert_names: dict[str, int] = {}  # what the file calls a dessert that is known by its product
        self._checked_desserts: dict | None = None  # the last state without a wrong value
        self._next_temporary_id = -1
        # Every row of the recipes in the file, by (dish, product): the same product may be in a recipe twice.
        self.recipe_rows: dict[tuple[str, str], list[dict]] = {}
        self._recipe_seen: Counter = Counter()
        self._recipe_kept: set[tuple[str, str]] = set()
        self._closed_events: set[int] = set()  # already told once that the file does not change them

    # ── finding by name ───────────────────────────────────────────────
    def _index(self, kind: str) -> dict[str, list[int]]:
        if kind not in self._names:
            model = KINDS[kind][0]
            index: dict[str, list[int]] = {}
            for item_id, name in self.db.query(model.id, model.name).filter(model.is_deleted == False):  # noqa: E712
                index.setdefault(name_key(name), []).append(item_id)
            self._names[kind] = index
        return self._names[kind]

    def _added(self, kind: str, name: str, item_id: int) -> str:
        self._index(kind).setdefault(name_key(name), []).append(item_id)
        return CREATED

    def _find(self, kind: str, name: str, field: str = "name") -> int | None:
        ids = self._index(kind).get(name_key(name)) or []
        if len(set(ids)) > 1:
            raise RowError(f"יש במערכת {len(set(ids))} פריטים מסוג {KINDS[kind][1]} בשם '{name}', ולכן אי אפשר לדעת את מי לעדכן. "
                           "צריך לתת להם שמות שונים במערכת ואז לייבא שוב.", field)
        return ids[0] if ids else None

    def _missing(self, kind: str, name: str, field: str) -> RowError:
        if (kind, name_key(name)) in self.failed:
            return BlockedRow(f"'{name}' לא נקלט בגלל שגיאה בשורה שלו", field)
        _model, label, sheet = KINDS[kind]
        return RowError(f"לא נמצא {label} בשם '{name}'. צריך להוסיף אותו בגיליון {sheet} או לתקן את השם.", field)

    def _need(self, kind: str, name: str, field: str) -> int:
        found = self._find(kind, name, field)
        if found is None:
            raise self._missing(kind, name, field)
        return found

    def _tools(self, name: str) -> dict[str, list[int]]:
        """The same name may be both a disposable and a real tool."""
        result: dict[str, list[int]] = {}
        for tool_id in self._index("tool").get(name_key(name)) or []:
            tool = self.db.get(Tool, tool_id)
            result.setdefault(_value(tool.sub_category), []).append(tool_id)
        return result

    def _find_tool(self, name: str, kind: str | None, field: str) -> int | None:
        found = self._tools(name)
        ids = found.get(kind, []) if kind else [i for group in found.values() for i in group]
        if len(ids) > 1:
            if not kind and len(found) > 1:
                raise RowError(f"יש גם כלי חד פעמי וגם כלי אמיתי בשם '{name}'. צריך למלא את העמודה סוג.", "sub_category")
            raise RowError(f"יש במערכת {len(ids)} כלים בשם '{name}', ולכן אי אפשר לדעת את מי לעדכן. "
                           "אפשר לאחד אותם במסך הכלים ואז לייבא שוב.", field)
        return ids[0] if ids else None

    def _need_tool(self, name: str, kind: str, field: str = "tool") -> int:
        found = self._find_tool(name, kind, field)
        if found is None:
            other = next(iter(self._tools(name)), None)
            if other:
                raise RowError(f"הכלי '{name}' רשום במלאי ככלי {other}, וכאן צריך כלי {kind}.", field)
            raise self._missing("tool", name, field)
        return found

    @staticmethod
    def _require(row: dict, *fields: tuple[str, str]) -> None:
        for field, label in fields:
            if row.get(field) is None:
                raise RowError(f"חסר: {label}. זה פריט חדש, ולכן חובה למלא.", field)

    def _known_value(self, row: dict, field: str, key: str, title: str) -> None:
        """A value that is not in its list in Settings yet is added to it, so a file never fails on it.
        The check shows it before anything is saved, so a typing mistake can still be corrected."""
        value = clean(row.get(field))
        if not value:
            return
        same = next((v for v in get_lookup_data(self.db).get(key, []) if name_key(v) == value), None)
        if same is None:
            add_lookup_value(key, LookupValuePayload(value=value), self.db)
            self.warnings.append(f"'{value}' עוד לא ברשימת {title}, ולכן הערך יתווסף לרשימה")
        row[field] = same or value

    # ── stock ─────────────────────────────────────────────────────────
    def product(self, row: dict) -> str:
        self._known_value(row, "category", "product_categories", "קטגוריות המוצרים")
        found = self._find("product", row["name"])
        service = ProductService(self.db)
        if found:
            service.update_product(found, ProductUpdate(**row))
            return UPDATED
        return self._added("product", row["name"], service.create_product(ProductCreate(**row))["id"])

    def tool(self, row: dict) -> str:
        found = self._find_tool(row["name"], row.get("sub_category"), "name")
        service = ToolService(self.db)
        if found:
            service.update_tool(found, ToolUpdate(**row))
            return UPDATED
        return self._added("tool", row["name"], service.create_tool(ToolCreate(**row))["id"])

    # ── sets of tools ─────────────────────────────────────────────────
    def kit(self, row: dict) -> str:
        found = self._find("kit", row["name"])
        service = ServingTemplateService(self.db)
        tool_id = self._need_tool(row["tool"], TOOL_KIND[row["dishware_type"]])
        item = {"tool_id": tool_id, "dishware_type": row["dishware_type"]}
        item.update({key: row[key] for key in ("quantity", "quantity_basis") if key in row})
        if not found:
            self._require(row, ("serving_mode", "צורת הגשה"))
            data = ServingTemplateIn(name=row["name"], serving_mode=row["serving_mode"], items=[item])
            return self._added("kit", row["name"], service.create(data.model_dump())["id"])
        kit = service.serialize(service.get(found))
        items = kit["items"]
        same = next((i for i in items if (i["tool_id"], i["dishware_type"]) == (tool_id, row["dishware_type"])), None)
        if same:
            same.update(item)
        else:
            items.append(item)
        # A tool that was deleted from the stock leaves the kit; the service refuses to save it.
        items = [i for i in items if i["tool_id"]]
        data = ServingTemplateIn(name=kit["name"], serving_mode=row.get("serving_mode") or kit["serving_mode"],
                                 notes=kit["notes"], items=items)
        service.update(found, data.model_dump())
        return UPDATED

    def dish_type_kit(self, row: dict) -> str:
        self._known_value(row, "dish_type", "dish_types", "סוגי המנות")
        values = {f"{mode}_template_id": self._need("kit", row[mode], mode) for mode in ("personal", "central") if row.get(mode)}
        if not values:
            return SKIPPED
        ServingTemplateService(self.db).set_dish_type_defaults([{"dish_type": row["dish_type"], **values}])
        return UPDATED

    def _table_setting(self, group: str, name: str) -> dict | None:
        return next((s for s in TableSettingService(self.db).list()
                     if s["group"] == group and name_key(s["name"]) == name_key(name)), None)

    def table_setting(self, row: dict) -> str:
        service, group, kind = TableSettingService(self.db), row["group"], TOOL_KIND[row["group"]]
        if group == "real" and "אמיתי" not in self._tools(row["tool"]) and self._tools(row["tool"]):
            kind = "חד פעמי"  # as in the screen: a real table may have disposable napkins
        item = {"name": row.get("item") or "", "tool_id": self._need_tool(row["tool"], kind)}
        item.update({key: row[key] for key in ("quantity", "quantity_basis") if key in row})
        setting = self._table_setting(group, row["name"])
        if not setting:
            created = service.create({"name": row["name"], "group": group,
                                      "items": [{"quantity": 1, "quantity_basis": "place_setting", **item}]})
            if row.get("is_default"):
                service.update(created["id"], {"is_default": True})
            return CREATED
        items = [dict(i) for i in setting["items"]]
        same = next((i for i in items if i.get("tool_id") == item["tool_id"]), None)
        if same is None and item["name"]:  # a line that has a name and no tool yet gets the tool
            same = next((i for i in items if not i.get("tool_id") and name_key(i.get("name")) == name_key(item["name"])), None)
        if same:
            same.update({**item, "name": item["name"] or same.get("name") or ""})
        else:
            items.append({"quantity": 1, "quantity_basis": "place_setting", **item})
        keep = ("name", "tool_id", "quantity", "quantity_basis")
        changes: dict = {"items": [{key: i.get(key) for key in keep} for i in items]}
        if row.get("is_default"):
            changes["is_default"] = True
        service.update(setting["id"], changes)
        return UPDATED

    # ── dishes ────────────────────────────────────────────────────────
    def dish(self, row: dict) -> str:
        self._known_value(row, "dish_type", "dish_types", "סוגי המנות")
        kits = {mode: self._need("kit", row.pop(f"kit_{mode}"), f"kit_{mode}")
                for mode in ("personal", "central") if row.get(f"kit_{mode}")}
        found = self._find("dish", row["name"])
        service = DishService(self.db)
        if found:
            service.update_dish(found, DishUpdate(**row))
            result = UPDATED
        else:
            # Without an answer the dish keeps "not known yet" instead of a guess of one guest.
            data = DishCreate(**{"serving_size": None, **row})
            found = service.create_dish(data)["id"]
            result = self._added("dish", row["name"], found)
        for mode, kit_id in kits.items():
            linked = {s.template_id for s in self.db.query(DishServingSet).filter(
                DishServingSet.dish_id == found, DishServingSet.set_type == "serving", DishServingSet.serving_mode == mode)}
            if linked != {kit_id}:
                ServingTemplateService(self.db).set_dish_mode(found, mode, kit_id)
        return result

    def ingredient(self, row: dict) -> str:
        dish_id = self._need("dish", row["dish"], "dish")
        name = row["product"]
        product_id = self._find("product", name, "product")
        if product_id is None:
            if ("product", name_key(name)) in self.failed:
                raise self._missing("product", name, "product")
            self.warnings.append(f"המוצר '{name}' לא נמצא במלאי, ולכן המרכיב יישמר כטקסט בלי קישור למלאי")
        values = {key: row[key] for key in ("quantity", "unit", "is_serving_component", "note") if key in row}
        if "unit" not in values and product_id:
            values["unit"] = _value(self.db.get(Product, product_id).unit)
        service = DishService(self.db)
        lines = self.db.query(DishIngredient).filter(
            DishIngredient.dish_id == dish_id, DishIngredient.is_deleted == False).order_by(DishIngredient.id).all()  # noqa: E712
        same = [line for line in lines if (product_id and line.product_id == product_id)
                or (not line.product_id and name_key(line.name) == name_key(name))]
        # The first row of a product in the file is its first line in the recipe, the second row the second line.
        key = (name_key(row["dish"]), name_key(name))
        in_file, turn = self.recipe_rows.get(key) or [row], self._recipe_seen[key]
        self._recipe_seen[key] += 1
        if turn == 0 and len(in_file) > 1:
            self.warnings.append(f"'{name}' מופיע בקובץ {len(in_file)} פעמים באותו מתכון. כל שורה נשמרת בנפרד, והכמויות מצטברות")
        if turn == 0 and len(same) > len(in_file):
            if self._same_amount(in_file, same, product_id):
                self._recipe_kept.add(key)  # one row with the whole amount, and a recipe that splits it: nothing to change
            else:
                for extra in same[len(in_file):]:
                    service.remove_ingredient(dish_id, extra.id)
                self.warnings.append(f"'{name}' מופיע במתכון שבמערכת {len(same)} פעמים. הוא יתעדכן לפי הקובץ: "
                                     + ("שורה אחת עם הכמות שבקובץ" if len(in_file) == 1 else f"{len(in_file)} שורות"))
                same = same[:len(in_file)]
        if key in self._recipe_kept:
            return SKIPPED
        if turn < len(same):
            line = same[turn]
            if "unit" not in row and line.unit is not None:
                values.pop("unit", None)
            if product_id and not line.product_id:
                values["product_id"] = product_id
            service.update_ingredient(dish_id, line.id, DishIngredientUpdate(**values))
            return UPDATED
        if "quantity" not in values:
            self.warnings.append(f"לא נכתבה כמות של '{name}', ולכן היא תישמר כחסרה")
        service.add_ingredient(dish_id, DishIngredientCreate(
            **{"quantity": None, "unit": None, **values, "product_id": product_id, "name": name}))
        return CREATED

    def _same_amount(self, rows: list[dict], lines: list[DishIngredient], product_id: int | None) -> bool:
        """Does the file ask for the amount that these lines already have together?"""
        if any(row.get("quantity") is None for row in rows):
            return True  # an empty cell changes nothing
        product = self.db.get(Product, product_id) if product_id else None
        unit = rows[0].get("unit") or _value(lines[0].unit) or (_value(product.unit) if product else None)
        if any(line.quantity is None for line in lines):
            return False
        convert = UnitConversionService(self.db).convert

        def total(amounts, into) -> float:
            return sum(convert(float(quantity), _value(own) or unit, into)[0] if (_value(own) or unit) != into else float(quantity)
                       for quantity, own in amounts)
        for into in {unit, _value(lines[0].unit) or unit}:  # some conversions are registered in one direction only
            try:
                wanted = total(((r["quantity"], r.get("unit")) for r in rows), into)
                present = total(((i.quantity, i.unit) for i in lines), into)
            except AppException:
                continue
            return abs(wanted - present) <= abs(present) * 0.005
        return False  # units that cannot be compared

    # ── menus ─────────────────────────────────────────────────────────
    def _calculation_row(self, name: str) -> str:
        """The key of a calculation row by its name; also the fixed names of older files."""
        rows = CalculationConfigService(self.db).get()["menu_rows"]
        by_name = {clean(row["name"]): row["key"] for row in rows}
        old = {clean(label): key for label, key in MENU_PROFILES.items() if any(row["key"] == key for row in rows)}
        key = by_name.get(clean(name)) or old.get(clean(name))
        if not key:
            raise RowError(f"אין בהגדרות שורת חישוב בשם '{name}'. אפשר לבחור: {', '.join(row['name'] for row in rows)}", "tablecloth_profile")
        return key

    def menu(self, row: dict) -> str:
        values = {key: value for key, value in row.items() if not key.endswith("_setting")}
        for group in ("disposable", "real", "tray"):
            name = row.get(f"{group}_setting")
            if name:
                setting = self._table_setting(group, name)
                if not setting:
                    raise RowError(f"לא נמצא סט עריכה ({TABLE_GROUP[group]}) בשם '{name}'. "
                                   "צריך להוסיף אותו בגיליון עריכת שולחן או לתקן את השם.", f"{group}_setting")
                values[f"{group}_setting_id"] = setting["id"]
        if values.get("tablecloth_profile"):
            values["tablecloth_profile"] = self._calculation_row(values["tablecloth_profile"])
        found = self._find("menu", row["name"])
        service = MenuService(self.db)
        if found:
            service.update_template(found, MenuTemplateUpdateSchema(**values).model_dump(exclude_unset=True))
            return UPDATED
        created = service.create_template(MenuTemplateCreateSchema(**values).model_dump())
        return self._added("menu", row["name"], created["id"])

    def _meals(self, menu_id: int) -> list[MenuSubMeal]:
        return self.db.query(MenuSubMeal).filter(MenuSubMeal.template_id == menu_id, MenuSubMeal.is_deleted == False).all()  # noqa: E712

    def _find_meal(self, menu_id: int, name: str) -> MenuSubMeal | None:
        return next((m for m in self._meals(menu_id) if name_key(m.name) == name_key(name)), None)

    def _need_meal(self, menu_id: int, row: dict) -> MenuSubMeal | None:
        if not row.get("sub_meal"):
            return None
        meal = self._find_meal(menu_id, row["sub_meal"])
        if not meal:
            raise RowError(f"אין בתפריט הזה סעודה בשם '{row['sub_meal']}'. צריך להוסיף אותה בגיליון סעודות בתפריט.", "sub_meal")
        return meal

    def _find_category(self, menu_id: int, meal: MenuSubMeal | None, name: str, field: str) -> MenuCategory | None:
        """Without a meal in the row: the category of the menu itself, else the only meal that has this name."""
        meal_ids = [meal.id] if meal else [m.id for m in self._meals(menu_id)]
        rows = [c for c in self.db.query(MenuCategory).filter(
            MenuCategory.is_deleted == False,  # noqa: E712
            (MenuCategory.sub_meal_id.in_(meal_ids)) | ((MenuCategory.template_id == menu_id) & MenuCategory.sub_meal_id.is_(None)))
            if name_key(c.name_hebrew) == name_key(name)]
        if meal:
            rows = [c for c in rows if c.sub_meal_id == meal.id]
        else:
            rows = [c for c in rows if c.sub_meal_id is None] or rows
        if len(rows) > 1:
            raise RowError(f"הקטגוריה '{name}' מופיעה יותר מפעם אחת בתפריט הזה. צריך למלא גם את העמודה סעודה.",
                           "sub_meal" if not meal else field)
        return rows[0] if rows else None

    def _need_category(self, menu_id: int, row: dict) -> MenuCategory:
        category = self._find_category(menu_id, self._need_meal(menu_id, row), row["category"], "category")
        if not category:
            raise RowError(f"אין בתפריט הזה קטגוריה בשם '{row['category']}'. צריך להוסיף אותה בגיליון קטגוריות בתפריט.", "category")
        return category

    def menu_meal(self, row: dict) -> str:
        menu_id = self._need("menu", row.pop("menu"), "menu")
        meal, service = self._find_meal(menu_id, row["name"]), MenuService(self.db)
        if meal:
            service.update_sub_meal(meal.id, SubMealUpdateSchema(**row).model_dump(exclude_unset=True))
            return UPDATED
        service.create_sub_meal(SubMealCreateSchema(**{"display_order": len(self._meals(menu_id)), **row, "template_id": menu_id}).model_dump())
        return CREATED

    def menu_category(self, row: dict) -> str:
        menu_id = self._need("menu", row.pop("menu"), "menu")
        meal = self._need_meal(menu_id, row)
        row.pop("sub_meal", None)
        name = row.pop("name")
        category, service = self._find_category(menu_id, meal, name, "name"), MenuService(self.db)
        if category:
            service.update_category(category.id, MenuCategoryUpdateSchema(**row).model_dump(exclude_unset=True))
            return UPDATED
        parent = {"sub_meal_id": meal.id} if meal else {"template_id": menu_id}
        order = self.db.query(MenuCategory).filter_by(**parent, is_deleted=False).count()
        service.create_category(MenuCategoryCreateSchema(
            **{"display_order": order, **row, **parent, "name": name.replace(" ", "_"), "name_hebrew": name}).model_dump())
        return CREATED

    def menu_dish(self, row: dict) -> str:
        menu_id = self._need("menu", row["menu"], "menu")
        category, dish_id = self._need_category(menu_id, row), self._need("dish", row["dish"], "dish")
        values = {key: row[key] for key in ("default_serving_mode", "is_upgrade", "extra_charge", "units_per_guest", "tray_quantity",
                                             "tray_price", "tray_cost", "tray_packaging", "display_order") if key in row}
        links = self.db.query(DishMenuMapping).filter(DishMenuMapping.category_id == category.id, DishMenuMapping.is_deleted == False)  # noqa: E712
        same, service = links.filter(DishMenuMapping.dish_id == dish_id).first(), MenuService(self.db)
        if same:
            service.update_dish_mapping(same.id, DishMappingUpdateSchema(**values).model_dump(exclude_unset=True))
            return UPDATED
        service.add_dish_mapping(DishMappingCreateSchema(
            **{"display_order": links.count(), **values, "dish_id": dish_id, "category_id": category.id}).model_dump())
        return CREATED

    # ── desserts: one list that is saved once, by save_desserts ───────
    def _dessert_config(self) -> dict:
        if self._desserts is None:
            self._desserts = DessertService(self.db).get_config()
            self._checked_desserts = deepcopy(self._desserts)
        return self._desserts

    def _new_id(self) -> int:
        self._next_temporary_id -= 1
        return self._next_temporary_id

    def _dessert_named(self, name: str) -> dict | None:
        known = self._dessert_names.get(name_key(name))
        return next((item for item in self._dessert_config()["items"]
                     if name_key(item["name"]) == name_key(name) or item["id"] == known), None)

    def dessert(self, row: dict) -> str:
        config = self._dessert_config()
        values = {key: row[key] for key in ("units_per_guest", "client_price") if key in row}
        if row.get("product"):
            values["product_id"] = self._need("product", row["product"], "product")
        # A dessert carries the name of its product, so a file that calls it otherwise is matched by the product.
        same = self._dessert_named(row["name"]) or next(
            (item for item in config["items"] if values.get("product_id") and item.get("product_id") == values["product_id"]), None)
        result = UPDATED if same else CREATED
        if same:
            self._dessert_names[name_key(row["name"])] = same["id"]
        else:
            same = {"id": self._new_id(), "name": row["name"], "product_id": None, "units_per_guest": None,
                    "client_price": 0, "is_default": False}
            config["items"].append(same)
        same.update(values)
        self._check_desserts()
        return result

    def dessert_set(self, row: dict) -> str:
        config = self._dessert_config()
        dessert = self._dessert_named(row["dessert"])
        if not dessert:
            raise RowError(f"לא נמצא קינוח בשם '{row['dessert']}'. צריך להוסיף אותו בגיליון קינוחים או לתקן את השם.", "dessert")
        same = next((s for s in config["sets"] if name_key(s["name"]) == name_key(row["name"])), None)
        result = UPDATED if same else CREATED
        if not same:
            same = {"id": self._new_id(), "name": row["name"], "is_default": False, "items": []}
            config["sets"].append(same)
        entry = next((e for e in same["items"] if e["dessert_id"] == dessert["id"]), None)
        if not entry:
            entry = {"dessert_id": dessert["id"], "percent": None}
            same["items"].append(entry)
        if "percent" in row:
            entry["percent"] = row["percent"]
        if row.get("is_default"):
            for item in config["sets"]:
                item["is_default"] = item is same
        self._check_desserts()
        return result

    def _check_desserts(self, field: str | None = None) -> None:
        """A wrong value is reported on its own row and taken back, so it does not fail the rows after it."""
        config = self._dessert_config()
        try:
            DessertConfigPayload(**{key: config[key] for key in ("per_guest", "pricing_mode", "price", "items", "sets")})
        except ValidationError as exc:
            self._desserts = deepcopy(self._checked_desserts)
            if field:
                raise RowError(hebrew_detail([{**exc.errors()[0], "loc": ()}]), field) from exc
            raise
        self._checked_desserts = deepcopy(config)

    def save_desserts(self) -> None:
        if self._desserts is None:
            return
        config, self._desserts = self._desserts, None
        EventService(self.db).save_dessert_config(DessertConfigPayload(
            **{key: config[key] for key in ("per_guest", "pricing_mode", "price", "items", "sets")}))

    # ── settings ──────────────────────────────────────────────────────
    def general_setting(self, row: dict) -> str:
        if row.get("value") is None:
            return SKIPPED
        key, column = GENERAL[row["setting"]]
        value = read_cell(row["value"], column)
        if key == "stock_mode":
            stock_timing.set_timing(self.db, value, stock_timing.get_timing(self.db)["hours"])
        elif key == "stock_hours":
            timing = stock_timing.get_timing(self.db)
            if timing["mode"] not in ("before", "after"):
                self.warnings.append("מספר השעות קובע רק כשהמלאי יורד לפני תחילת האירוע או אחריה")
            stock_timing.set_timing(self.db, timing["mode"], value)
        elif key == "tray_tablecloths":
            tray_tablecloths.set_default(self.db, self._tablecloths(value, "value"))
        elif key in ("guest_limit", "stock_limit"):
            if value < 1:
                raise RowError("הערך חייב להיות 1 או יותר", "value")
            (guest_limits.set_limit if key == "guest_limit" else save_checks.set_stock_limit)(self.db, value)
        else:
            self._dessert_config()[{"dessert_per_guest": "per_guest", "dessert_pricing": "pricing_mode",
                                    "dessert_price": "price"}[key]] = value
            self._check_desserts("value")
        return UPDATED

    def list_value(self, row: dict) -> str:
        key, value = row["list"], clean(row["value"])
        if key == "delivery_notes":
            notes: list[DeliveryNoteTemplate] = delivery_notes.get_notes(self.db)
            if any(name_key(note.note) == value for note in notes):
                return SKIPPED
            if len(value) > 255:
                raise RowError("הטקסט ארוך מדי (עד 255 תווים)", "value")
            delivery_notes.save_notes(self.db, [note.note for note in notes] + [value])
            return CREATED
        if any(name_key(existing) == value for existing in get_lookup_data(self.db).get(key, [])):
            return SKIPPED
        add_lookup_value(key, LookupValuePayload(value=value), self.db)
        return CREATED

    def unit_conversion(self, row: dict) -> str:
        service = UnitConversionService(self.db)
        same = next((c for c in self.db.query(UnitConversion).filter(UnitConversion.is_deleted == False)  # noqa: E712
                     if (_value(c.from_unit), _value(c.to_unit)) == (row["from_unit"], row["to_unit"])), None)
        if same is None:
            service.create(UnitConversionCreate(**row))
            return CREATED
        if same.is_system:
            if abs(same.factor - row["factor"]) < 1e-9:
                return SKIPPED
            raise RowError(f"ההמרה הזאת קבועה במערכת ({same.factor:g}) ואי אפשר לשנות אותה.", "factor")
        service.update(same.id, UnitConversionUpdate(**{key: row[key] for key in ("factor", "description") if key in row}))
        return UPDATED

    def driver_text(self, row: dict) -> str:
        lines = [line.strip() for line in row["text"].splitlines() if line.strip()]
        DocumentTextService(self.db).set_default(row["section"], "".join(f"<p>{escape(line, quote=False)}</p>" for line in lines))
        return UPDATED

    # ── events ────────────────────────────────────────────────────────
    def _closed(self, event: Event) -> bool:
        """An approved event froze its prices, stock and reservations: a file never changes it."""
        if _value(event.status) == EventStatus.DRAFT.value:
            return False
        if event.id not in self._closed_events:
            self._closed_events.add(event.id)
            self.warnings.append(f"האירוע '{event.name}' במצב {_value(event.status)}, ולכן הוא והמנות שלו לא מתעדכנים מהקובץ")
        return True

    @staticmethod
    def _tablecloths(value: int, field: str) -> int:
        if not 0 <= value <= tray_tablecloths.MAXIMUM:
            raise RowError(f"מספר המפות צריך להיות בין 0 ל־{tray_tablecloths.MAXIMUM}", field)
        return value

    def _set_tablecloths(self, event_id: int, quantity: int | None) -> None:
        if quantity is None:
            return
        service, event = EventService(self.db), self.db.get(Event, event_id)
        menu = service._template_for(str(event.menu_type))
        if not menu or not menu.is_tray_menu:
            self.warnings.append("מספר המפות נקבע מהקובץ רק באירוע מגשים. באירוע אחר הוא מחושב לפי מספר הסועדים")
            return
        service.calculations.get_settings(event_id, create=True).tray_tablecloths = quantity
        self.db.flush()

    def event(self, row: dict) -> str:
        cloths = row.pop("tray_tablecloths", None)
        if cloths is not None:
            self._tablecloths(cloths, "tray_tablecloths")
        owner = {key: row.pop(f"owner_{key}") for key in ("name", "phone", "email") if f"owner_{key}" in row}
        if "menu_type" in row:
            row["menu_type"] = self.db.get(MenuTemplate, self._need("menu", row["menu_type"], "menu_type")).name
        if "date" in row:
            row["hebrew_date"] = hebrew_date(row["date"])
            row["date"] = row["date"].replace(hour=12)  # as the event form stores a day without an hour
        if "dishware_type" in row:
            row["is_real_dishes"] = row["dishware_type"] == "כלים אמיתיים"
        self._known_value(row, "event_category", "event_categories", "קטגוריות האירועים")
        found = self._find("event", row["name"])
        service = EventService(self.db)
        if not found:
            self._require(row, ("menu_type", "תפריט"), ("date", "תאריך"), ("guest_count", "מספר אורחים"))
            created = service.create_event(EventCreate(**row, owners=[EventOwnerCreate(**owner)] if owner else None))
            self._set_tablecloths(created["id"], cloths)
            return self._added("event", row["name"], created["id"])
        event = self.db.get(Event, found)
        if self._closed(event):
            return SKIPPED
        if owner:
            owners = [{"name": o.name or "", "phone": o.phone, "email": o.email, "order": o.order or 0} for o in event.owners]
            row["owners"] = [EventOwnerCreate(**{**(owners[0] if owners else {}), **owner}), *(EventOwnerCreate(**o) for o in owners[1:])]
        if row.get("menu_type"):
            current = service._template_for(str(event.menu_type))
            if current and current.name == row["menu_type"]:
                row.pop("menu_type")  # also when the event is registered under the menu's earlier name
            elif event.dishes or event.tray_selections:
                raise RowError("לאירוע כבר נבחרו מנות מתפריט אחר, והחלפת התפריט תמחק אותן. צריך להחליף את התפריט במסך האירוע.", "menu_type")
        service.update_event(found, EventUpdate(**row))
        self._set_tablecloths(found, cloths)
        return UPDATED

    def event_dish(self, row: dict) -> str:
        event = self.db.get(Event, self._need("event", row["event"], "event"))
        if self._closed(event):
            return SKIPPED
        dish_id, service = self._need("dish", row["dish"], "dish"), EventService(self.db)
        menu = service._template_for(str(event.menu_type))
        if not menu:
            raise RowError(f"התפריט של האירוע ('{event.menu_type}') לא קיים.", "event")
        meal = self._need_meal(menu.id, row)
        links = [link for link in self.db.query(DishMenuMapping).filter(
            DishMenuMapping.dish_id == dish_id, DishMenuMapping.is_deleted == False)  # noqa: E712
            if link.category and (link.category.template_id == menu.id
                                  or (link.category.sub_meal and link.category.sub_meal.template_id == menu.id))]
        if row.get("category"):
            category = self._need_category(menu.id, row)
        else:
            options = {link.category_id: link.category for link in links if not meal or link.category.sub_meal_id == meal.id}
            if len(options) != 1:
                raise RowError("המנה לא משויכת לתפריט של האירוע. צריך למלא קטגוריה, או לשייך אותה בגיליון מנות בתפריט." if not options
                               else "המנה נמצאת בכמה קטגוריות בתפריט. צריך למלא את העמודה קטגוריה.", "category")
            category = next(iter(options.values()))
        link = next((item for item in links if item.category_id == category.id), None)
        if not link:
            self.warnings.append(f"המנה '{row['dish']}' לא רשומה בקטגוריה '{category.name_hebrew}' בתפריט, והיא תתווסף לאירוע הזה בלבד")
        if menu.is_tray_menu:
            return self._event_tray(service, event, dish_id, category, row)
        same = self.db.query(EventDish).filter(EventDish.event_id == event.id, EventDish.dish_id == dish_id,
                                               EventDish.category_id == category.id, EventDish.is_deleted == False).first()  # noqa: E712
        fields = ("quantity", "serving_mode", "is_upgrade", "is_gift", "extra_charge", "notes")
        if same:
            values = {key: getattr(same, key) for key in fields}
        else:
            values = {"is_upgrade": bool(link and link.is_upgrade), "extra_charge": link.extra_charge if link and link.is_upgrade else None}
        values.update({key: row[key] for key in fields if key in row})
        answer = service.bulk_save_dishes(event.id, [EventDishCreate(
            **values, dish_id=dish_id, category_id=category.id, sub_meal_id=category.sub_meal_id)], is_draft=False)
        self.warnings += answer.get("warnings") or []
        return UPDATED if same else CREATED

    def _event_tray(self, service: EventService, event: Event, dish_id: int, category: MenuCategory, row: dict) -> str:
        same = self.db.query(EventTraySelection).filter(
            EventTraySelection.event_id == event.id, EventTraySelection.dish_id == dish_id,
            EventTraySelection.category_id == category.id, EventTraySelection.is_deleted == False).first()  # noqa: E712
        values = {}
        if "quantity" in row:
            values["tray_count"] = row["quantity"]
        if "notes" in row:
            values["notes"] = row["notes"]
        # As in the event screen: the dish is chosen for the event, and the trays are counted beside it.
        # Without the choice the preparation, tool and stock lists would not know the dish.
        chosen = self.db.query(EventDish).filter(EventDish.event_id == event.id, EventDish.dish_id == dish_id,
                                                 EventDish.category_id == category.id, EventDish.is_deleted == False).first()  # noqa: E712
        if not chosen:
            if not same:
                self._require(row, ("quantity", "כמות (מספר המגשים)"))
            answer = service.bulk_save_dishes(event.id, [EventDishCreate(
                dish_id=dish_id, category_id=category.id, sub_meal_id=category.sub_meal_id)], is_draft=False)
            self.warnings += answer.get("warnings") or []
        if same:
            service.update_tray(event.id, same.id, EventTrayUpdate(**values))
            return UPDATED
        self._require(row, ("quantity", "כמות (מספר המגשים)"))
        service.add_tray(event.id, EventTrayCreate(**values, dish_id=dish_id, category_id=category.id))
        return CREATED


def readable(exc: Exception) -> str | None:
    """The Hebrew text of an error that a service raised on purpose."""
    detail = getattr(exc, "detail", None)
    return detail if isinstance(detail, str) and not (isinstance(exc, HTTPException) and exc.status_code >= 500) else None
