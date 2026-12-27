"""Rolls by the workbook sheet "חישוב לחמניות" (C3:C6): rolls per portion, only the total is rounded up.
The numbers are edited in Settings (calculation_config.py)."""
from math import ceil

from app.services.calculation_config import DEFAULTS, number, text

_CELLS = {"regular": "C3", "sweet": "C4", "shabbat": "C5", "shabbat_split": "C6"}


def calculate_rolls(guests, profile, config: dict | None = None):
    factor = number((config or DEFAULTS)["rolls"]["per_portion"].get(profile))
    raw = max(0, guests or 0) * factor
    return raw, ceil(raw), _CELLS[profile], f"עיגול למעלה(מנות * {text(factor)})"
