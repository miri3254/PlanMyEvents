"""What the rows of Settings point at: a stock product, a tool, dishes and menus (user 2026-12-28).

A linked row always shows the current name of its product or tool. A row without a link (typed before the
links existed, or built in) is linked by itself once a product or a tool has exactly its name; otherwise it
stays as it is, without a link, and the Settings screen marks it. Approved events keep their own copy.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.calculation import DishCalculationRule
from app.models.dish import Dish
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.models.tool import Tool
from app.utils.errors import AppException


class LinkResolver:
    def __init__(self, db: Session):
        self.db = db
        self._names = {}

    def _active(self, model) -> tuple[dict[int, str], dict[str, int]]:
        """({id: name}, {name: id}) of what was not deleted; of two with the same name, the older one."""
        if model not in self._names:
            rows = self.db.query(model.id, model.name).filter(model.is_deleted == False).order_by(model.id.desc()).all()  # noqa: E712
            self._names[model] = ({row.id: row.name for row in rows}, {row.name.strip(): row.id for row in rows})
        return self._names[model]

    def link(self, row: dict, tools: bool = False, rename: bool = True) -> None:
        """Fixes product_id (and tool_id) of one row in place. A link to something that was deleted is dropped."""
        for field, model in (("product_id", Product), ("tool_id", Tool)):
            if field == "tool_id" and not tools:
                continue
            by_id, _ = self._active(model)
            if row.get(field) not in by_id:
                row[field] = None
            elif rename:
                row["name"] = by_id[row[field]]
        if row.get("product_id") or row.get("tool_id"):
            return
        name = (row.get("name") or "").strip()
        row["product_id"] = self._active(Product)[1].get(name)
        if tools and not row["product_id"]:
            row["tool_id"] = self._active(Tool)[1].get(name)

    def calculations(self, config: dict) -> dict:
        for row in config["fixed_items"]:
            self.link(row, tools=True)
        if any("product_id" not in row for row in config["garnishes"]):
            used = self._products_of_dish_rules()
            for row in config["garnishes"]:
                if "product_id" not in row and len(used.get(row["key"], ())) == 1:
                    row["product_id"] = next(iter(used[row["key"]]))
        for row in config["garnishes"]:
            self.link(row, rename=False)  # the name is the name of the calculation, chosen in the dish
        return config

    def _products_of_dish_rules(self) -> dict[str, set[int]]:
        """Garnishes from before they had a product of their own: the product all the dishes gave them."""
        used: dict[str, set[int]] = {}
        for rule in self.db.query(DishCalculationRule).join(Dish, Dish.id == DishCalculationRule.dish_id).filter(
                DishCalculationRule.rule_type == "workbook", DishCalculationRule.is_active == True,  # noqa: E712
                DishCalculationRule.product_id.isnot(None), Dish.is_deleted == False):  # noqa: E712
            used.setdefault((rule.params or {}).get("formula_key"), set()).add(rule.product_id)
        return used

    def desserts(self, config: dict) -> dict:
        taken = {row["product_id"] for row in config["items"] if row.get("product_id")}
        for row in config["items"]:
            before = row.get("product_id")
            self.link(row)
            if not before and row["product_id"] in taken:
                row["product_id"] = None  # another dessert is that product
        return config

    # ── before saving ─────────────────────────────────────────────────
    def check(self, row: dict) -> None:
        """422 when a row points at something that was deleted while the screen was open."""
        for field, model, label in (("product_id", Product, "המוצר"), ("tool_id", Tool, "הכלי")):
            if row.get(field) and row[field] not in self._active(model)[0]:
                raise AppException(422, f"{label} שמקושר ל'{row['name']}' כבר לא קיים במלאי")
        for field, model, label in (("dish_ids", Dish, "מנה"), ("menu_ids", MenuTemplate, "תפריט")):
            if set(row.get(field) or []) - set(self._active(model)[0]):
                raise AppException(422, f"'{row['name']}' מקושר ל{label} שכבר לא קיים במערכת. יש לבחור מחדש")
