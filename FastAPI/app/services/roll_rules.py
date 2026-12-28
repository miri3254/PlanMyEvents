"""Rolls by the workbook sheet "חישוב לחמניות" (C3:C6): rolls per portion, only the total is rounded.
The numbers are edited in Settings (calculation_config.py)."""
from app.services.calculation_config import DEFAULTS, ROUND_LABELS, number, rounded, text

_CELLS = {"regular": "C3", "sweet": "C4", "shabbat": "C5", "shabbat_split": "C6"}


def calculate_rolls(guests, profile, config: dict | None = None):
    config = config or DEFAULTS
    how = config["rounding"]["rolls"]
    factor = number(config["rolls"]["per_portion"].get(profile))
    raw = max(0, guests or 0) * factor
    return raw, rounded(raw, how), _CELLS.get(profile), f"{ROUND_LABELS[how]}(מנות * {text(factor)})"
