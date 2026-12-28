"""Per-guest tool sets (pure; user 2026-12-27).

group: "disposable" / "real" = the table setting of a regular menu in an event of that dishware;
       "tray" = the simple spare disposables of a tray menu, where no table is set for the client.
items = [{"name", "tool_id", "quantity", "quantity_basis"}]; an empty name follows the linked tool's name.

Quantity: per set place, or per group of set places (8, edited in Settings) (rounded up). A regular menu counts the set places
(a sweet table is set for half of the guests); a tray menu counts every guest.
"""
import math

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


def profile_keys(row: dict, base: dict | None = None) -> list[str]:
    """Whose default set counts, in order: the row, the row it was split from, the kind of the row."""
    keys = [row["key"], base["key"] if base else None, default_profile(row["kind"])]
    return list(dict.fromkeys(key for key in keys if key))


def group_for(is_tray_menu: bool, is_real_dishes: bool) -> str:
    return "tray" if is_tray_menu else "real" if is_real_dishes else "disposable"


def item_quantity(item: dict, places: int, group: str, per_table: float = 8, tables: int | None = None) -> tuple[float, str]:
    """(quantity, formula text) of one row. tables: the set tables of the event, when they are known."""
    quantity = float(item.get("quantity") or 0)
    who = "סועדים" if group == "tray" else "מקומות ערוכים"
    if item.get("quantity_basis") == "serving_group":
        base = tables if tables is not None else math.ceil(places / per_table)
        if tables is not None:
            return base * quantity, f"{base} שולחנות ערוכים × {quantity:g}"
        return base * quantity, f"{base} קבוצות של עד {per_table:g} {'סועדים' if group == 'tray' else 'מקומות'} × {quantity:g}"
    return places * quantity, f"{places} {who} × {quantity:g}"
