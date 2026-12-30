"""Drinks by the workbook sheet "חישוב שתיה" (C6:G8): one bottle for every X portions, times the menu's
multiplier. The numbers and the drinks are edited in Settings (calculation_config.py).

The historical key orange_flavored stays for saved events; it means one pooled juice product.
"""
from app.services.calculation_config import DEFAULTS, number
from app.services.plain_words import every, times

_SHEET_COLUMNS = {"pepsi": "C", "pepsi_max": "D", "orange_flavored": "E", "water": "F", "soda": "G"}
_SHEET_ROWS = {"regular": 6, "sweet": 7, "shabbat": 8}

DRINK_TYPES = {item["key"]: {"name": item["name"], "round": item["round"]} for item in DEFAULTS["drinks"]["items"]}


def drink_quantity(item: dict, profile: str, guests: int, config: dict | None = None):
    """(exact quantity, explanation, workbook cell or None). 0 portions per bottle = not in this kind of event."""
    config = config or DEFAULTS
    portions = number(item["portions_per_bottle"].get(profile))
    multiplier = number(config["drinks"]["multipliers"].get(profile, 1))
    raw = number(max(0, guests)) / portions * multiplier if portions > 0 else number(0)
    column = _SHEET_COLUMNS.get(item["key"])
    words = f"בקבוק {every(portions)}{times(multiplier)}" + ("" if item["round"] == "up" else ", בעיגול למטה") if portions else ""
    return raw, words, f"{column}{_SHEET_ROWS[profile]}" if column and profile in _SHEET_ROWS else None
