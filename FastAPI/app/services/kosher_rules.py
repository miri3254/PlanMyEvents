"""Kosher compatibility between a menu and a dish (user decision 2026-11-30).

- Dairy menu (חלבי): dairy or parve dishes only.
- Meat menu (בשרי): meat or parve dishes only.
- Parve menu (פרווה): parve dishes only.
A menu without a known kosher type is not restricted.
"""
from __future__ import annotations

PARVE = "פרווה"
MEAT = "בשרי"
DAIRY = "חלבי"

# Dish.kosher_type is a SQLAlchemy Enum (stored by name); menus store Hebrew text.
_ALIASES = {"PARVE": PARVE, "MEAT": MEAT, "DAIRY": DAIRY}


def normalize_kosher(value) -> str | None:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    text = str(raw).strip()
    return _ALIASES.get(text, text) or None


def allowed_dish_kosher(menu_kosher) -> list[str]:
    """Dish kosher types a menu accepts (sent to the UI so it never recomputes the rule)."""
    menu = normalize_kosher(menu_kosher)
    if menu == DAIRY:
        return [DAIRY, PARVE]
    if menu == MEAT:
        return [MEAT, PARVE]
    if menu == PARVE:
        return [PARVE]
    return [PARVE, MEAT, DAIRY]


def is_dish_allowed_in_menu(menu_kosher, dish_kosher) -> bool:
    return (normalize_kosher(dish_kosher) or PARVE) in allowed_dish_kosher(menu_kosher)


def kosher_conflict_message(dish_name: str, dish_kosher, menu_name: str, menu_kosher) -> str:
    dish = normalize_kosher(dish_kosher) or PARVE
    menu = normalize_kosher(menu_kosher)
    allowed = {DAIRY: "חלביות או פרווה", MEAT: "בשריות או פרווה"}.get(menu, "פרווה")
    return (
        f"לא ניתן לשבץ את המנה '{dish_name}' ({dish}) בתפריט '{menu_name}' ({menu}): "
        f"בתפריט {menu} מותר לשבץ רק מנות {allowed}."
    )


def mixed_kosher_warning(product_kosher_types) -> str | None:
    """A recipe with both meat and dairy products: the saved kosher type cannot be right."""
    types = {normalize_kosher(value) for value in product_kosher_types}
    if {MEAT, DAIRY} <= types:
        return "במתכון יש גם מוצר בשרי וגם מוצר חלבי. כדאי לבדוק את המרכיבים ואת הכשרות של המנה."
    return None
