"""Rolls by the workbook sheet "חישוב לחמניות" (C3:C5): rolls per portion times the multiplier of the category; only the total is rounded.
The numbers are edited in Settings (calculation_config.py)."""
from app.services.calculation_config import DEFAULTS, ROUND_LABELS, number, rounded, text

_CELLS = {"regular": "C3", "sweet": "C4", "shabbat": "C5"}


def calculate_rolls(guests, profile, config: dict | None = None):
    config = config or DEFAULTS
    how = config["rounding"]["rolls"]
    factor = number(config["rolls"]["per_portion"].get(profile))
    multiplier = number(config["rolls"]["multipliers"].get(profile, 1))
    raw = max(0, guests or 0) * factor * multiplier
    expression = f"מנות * {text(factor)}" + (f" * {text(multiplier)}" if multiplier != 1 else "")
    return raw, rounded(raw, how), _CELLS.get(profile), f"{ROUND_LABELS[how]}({expression})"
