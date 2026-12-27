"""Workbook "חישוב מנות שולחן מתוק" C5:D16 (client file of 2026-11-08; user 2026-12-27: follow it exactly).

One slot = one row of the sheet, with a fixed share of the portions. A dish that was not chosen does
not change the others (the sheet has no such rule). Two chosen dishes of one row share its quantity.
"""
from fractions import Fraction

# key, (all-of-one-group tokens, ...), portions factor, formula, source cell. First match wins.
SLOTS = [
    # D5 = C5 + C16: the same dish is counted with the first courses and with the hot dishes.
    ("blintz", (("בלינצ",),), Fraction(1, 3) + Fraction(2, 6), "מנות / 3 + מנות / 6 * 2", "D5"),
    ("tortilla", (("טורטי",),), Fraction(1, 3), "מנות / 3", "D6"),
    ("cigars", (("סיגר",),), Fraction(1, 2), "מנות / 2", "D13"),
    ("filo", (("פילו",),), Fraction(1, 3), "מנות / 3", "D7"),
    ("noodles", (("נודל",),), Fraction(2, 6), "מנות / 6 * 2", "D9"),
    ("noodle_kugel", (("קוגל", "איטר"), ("קוגל", "אטר")), Fraction(2, 6), "מנות / 6 * 2", "D11"),
    ("potato_kugel", (("קוגל", "תפו"),), Fraction(2, 6), "מנות / 6 * 2", "D12"),
    # One row in the sheet: "צ'ולנט / תפו"א פיקנטי".
    ("cholent", (("צולנט",), ("צונט",), ("חמין",), ("תפו", "פיקנט")), Fraction(2, 6), "מנות / 6 * 2", "D15"),
    ("rice", (("אורז",),), Fraction(2, 6), "מנות / 6 * 2", "D10"),
]
FIRST_COURSES = {"blintz", "tortilla", "filo"}


def normalize(name: str) -> str:
    for mark in ("׳", "'", "״", '"', "’"):
        name = name.replace(mark, "")
    return name


def slot_for(dish_name: str):
    """(key, factor, formula, cell) of the sheet row this dish belongs to, or None."""
    name = normalize(dish_name)
    for key, alternatives, factor, formula, cell in SLOTS:
        if any(all(token in name for token in tokens) for tokens in alternatives):
            return key, factor, formula, cell
    return None
