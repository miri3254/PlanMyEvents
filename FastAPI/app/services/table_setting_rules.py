"""Per-guest tool sets (pure; user 2026-12-27).

group: "disposable" / "real" = the table setting of a regular menu in an event of that dishware;
       "tray" = the simple spare disposables of a tray menu, where no table is set for the client.
items = [{"name", "tool_id", "quantity", "quantity_basis"}]; an empty name follows the linked tool's name.

Quantity: per set place, or per group of set places (8, edited in Settings) (rounded up). A regular menu counts the set places
(a sweet table is set for half of the guests); a tray menu counts every guest.
"""
import math
from app.services.plain_words import every

GROUPS = ("disposable", "real", "tray")
GROUP_LABELS = {"disposable": "עריכת שולחן בחד פעמי", "real": "עריכת שולחן בכלים אמיתיים",
                "tray": "חד פעמי ספייר לתפריט מגשים"}
DEFAULT_NAMES = {"disposable": "ברירת מחדל חד פעמי", "real": "ברירת מחדל כלים אמיתיים",
                 "tray": "ברירת מחדל למגשים"}
# The menu's own choice per group; empty = the default set of the group.
MENU_FIELDS = {"disposable": "disposable_setting_id", "real": "real_setting_id", "tray": "tray_setting_id"}

# Every calculation row of Settings (menu_rows) can have a default set of its own. A row that has none follows
# the set of its kind, when that is one of these, and otherwise the default of the group.
SHARED_PROFILES = ("sweet", "shabbat")


def default_profile(profile: str | None) -> str | None:
    profile = "shabbat" if (profile or "").startswith("shabbat") else profile
    return profile if profile in SHARED_PROFILES else None


def profile_keys(row: dict) -> list[str]:
    """Whose default set counts, in order: the category, the kind of the category."""
    return list(dict.fromkeys(key for key in (row["key"], default_profile(row["kind"])) if key))


def group_for(is_tray_menu: bool, is_real_dishes: bool) -> str:
    return "tray" if is_tray_menu else "real" if is_real_dishes else "disposable"


def item_quantity(item: dict, places: int, group: str, per_table: float = 8, tables: int | None = None,
                  part: bool = False) -> tuple[float, str]:
    """(quantity, explanation) of one row. tables: the set tables of the event, when they are known.
    part: places are set only for a part of the guests."""
    quantity = float(item.get("quantity") or 0)
    who = "מקומות ערוכים" if part else "סועדים"
    if item.get("quantity_basis") == "serving_group":
        base = tables if tables is not None else math.ceil(places / per_table)
        if tables is not None:
            return base * quantity, f"{quantity:g} לכל שולחן"
        return base * quantity, f"{quantity:g} {every(per_table, 'סועדים' if group == 'tray' else 'מקומות')}"
    return places * quantity, f"{quantity:g} {every(1, who)}"
