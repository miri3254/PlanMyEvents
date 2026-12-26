"""Warnings asked for just before a save (item 38, 2026-12-26). They never block: the same name
can be right (two suppliers), and so can a large stock."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.models.tool import Tool
from app.services import guest_limits

# kind → model, "one with this name already exists"
KINDS = {
    "product": (Product, "כבר קיים מוצר"),
    "tool": (Tool, "כבר קיים כלי"),
    "dish": (Dish, "כבר קיימת מנה"),
    "menu": (MenuTemplate, "כבר קיים תפריט"),
}
STOCK_CATEGORY = "stock_quantity_warning"
DEFAULT_STOCK_LIMIT = 100_000


def get_stock_limit(db: Session) -> int:
    return guest_limits.get_limit(db, STOCK_CATEGORY, DEFAULT_STOCK_LIMIT)


def set_stock_limit(db: Session, limit: int) -> int:
    return guest_limits.set_limit(db, limit, STOCK_CATEGORY, DEFAULT_STOCK_LIMIT)


def _key(name: str | None) -> str:
    return " ".join((name or "").split()).casefold()


def _text(value) -> str:
    return str(getattr(value, "value", value) or "")


def save_warnings(db: Session, kind: str, item_id: int | None = None, name: str | None = None,
                  stock: float | None = None, sub_category: str | None = None) -> list[str]:
    """Only what this save changes is checked, so an existing double name does not ask on every edit."""
    model, exists = KINDS[kind]
    current = db.get(model, item_id) if item_id else None
    warnings = []
    if _key(name) and (current is None or _key(current.name) != _key(name)):
        rows = db.query(model).filter(model.is_deleted == False, model.id != (item_id or 0)).all()  # noqa: E712
        # The same tool as real and as disposable is two tools, not a double.
        kind_of_tool = sub_category or (_text(current.sub_category) if kind == "tool" and current else "")
        if any(_key(row.name) == _key(name)
               and (kind != "tool" or not kind_of_tool or _text(row.sub_category) == kind_of_tool) for row in rows):
            warnings.append(f"{exists} בשם \"{' '.join(name.split())}\".")
    if stock is not None and kind in ("product", "tool") and (current is None or current.quantity_in_stock != stock):
        limit = get_stock_limit(db)
        if stock > limit:
            label = (name or (current.name if current else "") or "").strip()
            warnings.append(f"מלאי חריג{f' של {label}' if label else ''}: {stock:,.10g}. "
                            f"כדאי לוודא שלא נוספה ספרה בטעות (האזהרה מופיעה מעל {limit:,}).")
    return warnings
