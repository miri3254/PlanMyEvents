"""Tablecloths by the workbook sheet "חישוב מפות" (C3:C6): the total is rounded, then the spare is added.
The numbers are edited in Settings (calculation_config.py)."""
from math import ceil

from app.services.calculation_config import DEFAULTS, menu_row, number, rounded, text

_CELLS = {'regular': 'C3', 'sweet': 'C4', 'shabbat': 'C5', 'shabbat_split': 'C6'}

# Exact legacy template keys only; event_category is deliberately never read.
LEGACY_PROFILES = {
    'SHABBAT': 'shabbat', 'שבת': 'shabbat', 'תפריט שבת': 'shabbat',
    'שולחן מתוק': 'sweet', 'אירוע מתוק': 'sweet', 'תפריט מתוק': 'sweet',
    'שבת מפוצל': 'shabbat_split', 'שבת מפוצלת': 'shabbat_split',
}


def calculate_tablecloths(guests, profile, config: dict | None = None, full_setting: bool = False):
    """full_setting: a sweet table that is set for all the guests, not for the share of Settings (user
    2026-12-28). One tablecloth then covers fewer guests, by the same share: 16 × 50% = 8."""
    config = config or DEFAULTS
    rules = config["tablecloths"]
    portions, multiplier = number(rules["portions_per_cloth"].get(profile)), number(rules["multipliers"].get(profile, 1))
    if full_setting and menu_row(config, profile)["kind"] == "sweet":
        portions *= number(config["tables"]["sweet_share"])
    raw = max(0, guests or 0) / portions * multiplier if portions > 0 else number(0)
    base = rounded(raw, config["rounding"]["tablecloths"])
    spare_per = number(rules["spare_per"])
    spare = ceil(base / spare_per) if spare_per > 0 else 0
    formula = f"מנות / {text(portions)}" + (f" * {text(multiplier)}" if multiplier != 1 else "")
    return raw, base, spare, _CELLS.get(profile), formula
