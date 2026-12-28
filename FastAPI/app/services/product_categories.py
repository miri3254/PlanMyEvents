"""Product categories: a list the user edits in Settings (user 2026-12-27). A product keeps the category's
name, so renaming one moves its products along, and one that is in use cannot be deleted."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.enums import ProductCategory
from app.models.lookup import LookupData
from app.models.product import Product
from app.utils.errors import AppException

CATEGORY = "product_categories"
DEFAULTS = [item.value for item in ProductCategory]

# Headings of the shopping list for rows that are not linked to a stock product (first match wins)
SOURCE_HEADINGS = (
    ("drink", ProductCategory.DRINKS.value), ("rolls", ProductCategory.ROLLS.value), ("workbook_crackers", ProductCategory.ROLLS.value),
    ("dessert", "קינוחים"), ("salad_garnish", "תוספות לסלט"),
    ("fixed_item", "ציוד נלווה"), ("extra_product", "ציוד נלווה"),
    ("tray_packaging", ProductCategory.DISPOSABLE_TRAYS.value), ("packaging", ProductCategory.DISPOSABLE_PACKING.value),
)


def all_categories(db: Session) -> list[str]:
    rows = db.query(LookupData.value).filter(LookupData.category == CATEGORY).order_by(LookupData.display_order, LookupData.id)
    return [value for (value,) in rows] or list(DEFAULTS)


def _key(value: str) -> str:
    return " ".join(value.replace("״", '"').replace("''", '"').split())


def known(db: Session, value: str) -> str:
    """The category as it is written in the list, or a 422."""
    found = next((name for name in all_categories(db) if _key(name) == _key(value)), None)
    if not found:
        raise AppException(422, f"הקטגוריה '{value}' לא נמצאת ברשימת קטגוריות המוצרים. אפשר להוסיף אותה בהגדרות, בנושא \"מלאי וקניות\".")
    return found


def renamed(db: Session, old: str, new: str) -> None:
    """Deleted products too: a restored one must not come back with an unknown category."""
    db.query(Product).filter(Product.category == old).update({Product.category: new}, synchronize_session=False)


def check_unused(db: Session, value: str) -> None:
    count = db.query(Product).filter(Product.category == value, Product.is_deleted == False).count()  # noqa: E712
    if count:
        raise AppException(409, f"הקטגוריה '{value}' בשימוש ב-{count} מוצרים. קודם מעבירים אותם לקטגוריה אחרת.")


def heading(source_type: str | None, dish: bool = False) -> str:
    """Where a row without a stock product is listed."""
    source = source_type or ""
    if dish:
        return "מנות"
    return next((name for start, name in SOURCE_HEADINGS if source.startswith(start)), ProductCategory.OTHER.value)


def disposable_heading(source_type: str | None) -> str:
    title = heading(source_type)
    return title if title.startswith('חד"פ') else ProductCategory.DISPOSABLE_EVENTS.value


def in_list_order(db: Session, groups: dict[str, list]) -> list[tuple[str, list]]:
    order = {name: index for index, name in enumerate(all_categories(db))}
    return sorted(groups.items(), key=lambda pair: order.get(pair[0], len(order)))
