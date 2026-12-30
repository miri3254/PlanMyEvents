"""A quantity is explained by a plain sentence, never by a calculation (user 2026-12-30)."""
import re

import pytest

from app.core.enums import EventStatus
from app.models.calculation import DishCalculationRule, EventCalculationSnapshot
from app.services.event_calculation_service import EventCalculationService
from app.services.plain_words import old_label, with_old_labels
from tests.test_calculation_config import _dish, _row, _summary
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse

CALCULATION = re.compile(r"[×=*]|\d ?/ ?\d|מנות /|סועדים /")


@pytest.mark.parametrize("old, unit, new", [
    ("120 × 1 × 70 / 8 / 2", "מ״ל", "70 מ״ל לכל 8 סועדים, חצי כמות בשולחן מתוק"),
    ("80 × 0.5 × 1 / 24", "ליטר", "1 ליטר לכל 24 סועדים, ל־50% מהסועדים"),
    ("מנות / 8 * 2; עיגול למעלה", "יחידות", "בקבוק לכל 8 סועדים, כפול 2"),
    ("מנות / 15; עיגול למטה", "יחידות", "בקבוק לכל 15 סועדים, בעיגול למטה"),
    ("עיגול למעלה(מנות * 1.5 * 2)", "יחידות", "1.5 לחמניות לכל סועד, כפול 2"),
    ("עיגול למעלה(מנות / 8) = 10; ספייר: מפה אחת לכל 6 = 2; שולחן מלבן", "יחידות", "מפה לכל 8 סועדים, ועוד 2 ספייר; שולחן מלבן"),
    ("80 / 16 עיגול למעלה", "חבילה", "חבילה אחת לכל 16 סועדים"),
    ("80 / 16, עיגול למעלה", "חבילה", "חבילה אחת לכל 16 סועדים"),
    ("סכום העסקה 12,500.00 × 2.2% × מע״מ 1.18; 3 תשלומים", "יחידות", "2.2% מסכום העסקה (₪12,500.00), ועוד מע״מ; 3 תשלומים"),
    ('סועדים / 20 ק"ג', 'ק"ג', '1 ק"ג לכל 20 סועדים'),
    ("סועדים / 3, לפי התפריט; מתחלק בין 2 מנות שנבחרו", "יחידות", "יחידה אחת לכל 3 סועדים, לפי התפריט; מתחלק בין 2 מנות שנבחרו"),
    ("סועדים × 1.5 לסועד מהקטגוריה מנה עיקרית, לפי התפריט", "יחידות", "1.5 יחידות לכל סועד מכל המנות של מנה עיקרית, לפי התפריט"),
    ("עיגול למעלה(סועדים × 1.5) = 150; חלוקה שווה בין 3 סוגים", "יחידות", "1.5 יחידות לכל סועד, מתחלק שווה בין 3 סוגים"),
    ("כלי לכל שולחן ערוך × 1", "יחידות", "1 לכל שולחן"),
    ("80 מקומות ערוכים × 2", "יחידות", "2 לכל סועד שעורכים לו מקום"),
    ("6 לשולחן × 10", "יחידות", "6 לכל שולחן"),
    ("2 מגשים × 20 יחידות", "יחידות", "2 מגשים, 20 יחידות בכל מגש"),
    ("מנות / 1.5", "יחידות", "יחידה אחת לכל 1.5 סועדים"),
    ("שורה ידנית באירוע", "יחידות", "שורה ידנית באירוע"),
])
def test_an_event_approved_earlier_is_explained_in_plain_words(old, unit, new):
    assert old_label(old, unit) == new and not CALCULATION.search(new)


def test_a_garnish_keeps_the_unit_it_was_calculated_in():
    row = {"name": "רוטב", "quantity": 0.7, "unit": "ליטר", "formula_label": "80 × 1 × 70 / 8", "details": {"formula_key": "citrus_sauce"}}
    [plain] = with_old_labels([row], [{"key": "citrus_sauce", "unit": "מ״ל"}])
    assert (plain["formula_label"], plain["quantity"], plain["unit"]) == ("70 מ״ל לכל 8 סועדים", 0.7, "ליטר")


def test_no_row_of_an_event_shows_a_calculation(db):
    e = event(db, 100)
    dish, _ = _dish(db, e, "צלי", None)
    for kind, params in (("workbook", {"formula_key": "citrus_sauce"}), ("salad_garnish", {"quantity_per_bowl": 30}),
                         ("meat", {"formula": "cholent_beef"}), ("custom_product", {"factor": 2})):
        db.add(DishCalculationRule(dish_id=dish.id, rule_type=kind, name=kind, params=params, is_active=True))
    db.commit()
    s = _summary(db, e)
    assert _row(s, "workbook").formula_label == "70 מ״ל לכל 8 סועדים"
    assert _row(s, "פפסי").formula_label == "בקבוק לכל 9 סועדים"
    assert _row(s, "salad_garnish").formula_label == "30 גרם לכל קערה, קערה לכל 8 סועדים"
    rows = [row for row in [*s.product_requirements, *s.tool_requirements] if row.source_type != "tablecloths"]
    labels = [row.formula_label or "" for row in [*rows, *s.fixed_items]]
    assert labels and not [label for label in labels if CALCULATION.search(label)]


def test_an_approved_event_changes_its_words_and_not_its_numbers(db):
    e = event(db, 100)
    service = EventCalculationService(db)
    service.snapshot_event(e)
    e.status = EventStatus.APPROVED
    saved = db.query(EventCalculationSnapshot).filter_by(event_id=e.id, calculation_type="product_requirements").one()
    saved.payload = [{**row, "formula_label": "מנות / 9; עיגול למעלה"} if row["name"] == "פפסי" else row for row in saved.payload]
    db.commit()
    quantity = next(row["quantity"] for row in saved.payload if row["name"] == "פפסי")
    row = _row(service.summarize(e), "פפסי")
    assert (row.formula_label, row.quantity) == ("בקבוק לכל 9 סועדים", quantity)
