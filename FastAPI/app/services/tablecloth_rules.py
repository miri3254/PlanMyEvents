"""Tablecloths by the workbook sheet "חישוב מפות" (C3:C6): the total is rounded up, then the spare is added.
The numbers are edited in Settings (calculation_config.py)."""
from math import ceil

from app.services.calculation_config import DEFAULTS, number, text

_CELLS = {'regular': 'C3', 'sweet': 'C4', 'shabbat': 'C5', 'shabbat_split': 'C6'}

# Exact legacy template keys only; event_category is deliberately never read.
LEGACY_PROFILES = {
    'SHABBAT': 'shabbat', 'שבת': 'shabbat', 'תפריט שבת': 'shabbat',
    'שולחן מתוק': 'sweet', 'אירוע מתוק': 'sweet', 'תפריט מתוק': 'sweet',
    'שבת מפוצל': 'shabbat_split', 'שבת מפוצלת': 'shabbat_split',
}


def calculate_tablecloths(guests, profile, config: dict | None = None):
    rules = (config or DEFAULTS)["tablecloths"]
    portions, multiplier = number(rules["portions_per_cloth"].get(profile)), number(rules["multipliers"].get(profile, 1))
    raw = max(0, guests or 0) / portions * multiplier if portions > 0 else number(0)
    base = ceil(raw)
    spare_per = number(rules["spare_per"])
    spare = ceil(base / spare_per) if spare_per > 0 else 0
    formula = f"מנות / {text(portions)}" + (f" * {text(multiplier)}" if multiplier != 1 else "")
    return raw, base, spare, _CELLS[profile], formula
