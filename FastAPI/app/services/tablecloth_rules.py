"""Tablecloths by the workbook sheet "חישוב מפות" (C3:C5): the total is rounded, then the spare is added.
The numbers are edited in Settings (calculation_config.py)."""
from math import ceil

from app.services.calculation_config import DEFAULTS, menu_row, number, rounded, text

_CELLS = {'regular': 'C3', 'sweet': 'C4', 'shabbat': 'C5'}

# Exact legacy template keys only; event_category is deliberately never read.
LEGACY_PROFILES = {
    'SHABBAT': 'shabbat', 'שבת': 'shabbat', 'תפריט שבת': 'shabbat',
    'שולחן מתוק': 'sweet', 'אירוע מתוק': 'sweet', 'תפריט מתוק': 'sweet',
    'שבת מפוצל': 'shabbat', 'שבת מפוצלת': 'shabbat',
}


def calculate_tablecloths(guests, profile, config: dict | None = None, full_setting: bool = False, tables: int | None = None):
    """One tablecloth for each table (user 2026-12-30), so the guests at a table are set in one place in Settings.
    With 8 at a table this is the workbook: guests / 8, half of it for a sweet table, twice for Shabbat; the
    multiplier comes before the rounding, as there.

    full_setting: a sweet table that is set for all the guests, not for the share of Settings (user 2026-12-28).
    tables: the number of tables that was typed in the event."""
    config = config or DEFAULTS
    rules = config["tablecloths"]
    multiplier = number(rules["multipliers"].get(profile, 1))
    guests = max(0, guests or 0)
    is_sweet = menu_row(config, profile)["kind"] == "sweet"
    share = number(config["tables"]["sweet_share"]) if is_sweet else 1
    if rules.get("portions_per_cloth"):  # approved while the tablecloths had a number of guests of their own
        portions = number(rules["portions_per_cloth"].get(profile)) * (share if full_setting else 1)
        raw = guests / portions * multiplier if portions > 0 else number(0)
        formula = f"מפה אחת לכל {text(portions)} סועדים"
    elif tables is not None:
        raw = number(tables) * multiplier
        formula = f"מפה אחת לכל שולחן, {text(tables)} שולחנות כמו שהוקלד באירוע"
    else:
        per_table = number(config["tables"]["guests_per_table"])
        raw = guests * (1 if full_setting else share) / per_table * multiplier
        formula = f"מפה אחת לכל שולחן של {text(per_table)} סועדים"
        if share != 1 and not full_setting:
            formula += f", ל־{text(share * 100)}% מהסועדים"
    if multiplier != 1:
        formula += f", כפול {text(multiplier)}"
    base = rounded(raw, config["rounding"]["tablecloths"])
    spare_per = number(rules["spare_per"])
    spare = ceil(base / spare_per) if spare_per > 0 else 0
    return raw, base, spare, _CELLS.get(profile), formula
