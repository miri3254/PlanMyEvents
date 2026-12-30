"""Settings really change the result (user 2026-12-28): roundings, unit conversions, set tables."""
import math

import pytest

from app.core.enums import EventStatus, UnitType
from app.models.calculation import DishCalculationRule
from app.models.dish import Dish, DishIngredient
from app.models.product import Product
from app.models.table_setting import TableSettingKind
from app.models.unit_conversion import UnitConversion
from app.schemas.unit_conversion import UnitConversionCreate, UnitConversionUpdate
from app.services.calculation_config import rounded
from app.services.dish_service import DishService
from app.services.event_service import EventService
from app.services.unit_conversion_service import UnitConversionService
from tests.test_calculation_config import _dish, _menu, _row, _save, _summary
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse


# ── roundings ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode, rolls, cloths, waiters", [("up", 92, 8 + 2, 4), ("nearest", 92, 8 + 2, 2), ("down", 91, 7 + 2, 2)])
def test_each_rounding_changes_its_own_quantity(db, mode, rolls, cloths, waiters):
    e = event(db, 61)  # 91.5 rolls, 7.625 tablecloths, 1.22 groups of 50 guests
    _save(db, lambda c: c["rounding"].update(rolls=mode, tablecloths=mode, waiters=mode))
    s = _summary(db, e)
    assert _row(s, "לחמניות").quantity == rolls
    assert _row(s, "מפות מלבן").quantity == cloths
    assert s.waiter_count == waiters


@pytest.mark.parametrize("mode, units", [("up", 4), ("nearest", 3), ("down", 3)])
def test_dishes_rounding_also_counts_in_a_regular_menu(db, mode, units):
    e = event(db, 100)
    dish, row = _dish(db, e, "אורז לבן", serving_size=30)
    typed_dish, typed_row = _dish(db, e, "סלט", serving_size=30)
    row.quantity, typed_row.quantity = 4, 9
    db.commit()
    _save(db, lambda c: c["rounding"].update(dishes=mode))
    db.refresh(row)
    db.refresh(typed_row)
    assert (row.quantity, typed_row.quantity) == (units, 9)  # the typed 9 stays
    assert EventService(db)._units_for_guests(dish, 100) == units
    assert EventService(db)._units_for_guests(dish, 5) == 1  # never nothing


def test_unknown_mode_is_refused(db):
    with pytest.raises(ValueError):
        _save(db, lambda c: c["rounding"].update(rolls="none"))
    assert [rounded(2.5, how) for how in ("up", "nearest", "down", "none")] == [3, 3, 2, 2.5]


# ── unit conversions ──────────────────────────────────────────────────

@pytest.fixture
def units(db):
    service = UnitConversionService(db)
    service.seed_system_conversions()
    return service


def _pair(service, a, b):
    return service.get_conversion(a, b)


def test_the_other_direction_follows_an_edit(db, units):
    units.update(_pair(units, UnitType.TABLESPOON, UnitType.GRAM).id, UnitConversionUpdate(factor=20))
    assert units.convert(3, "כף", "גרם")[0] == 60
    assert units.convert(60, "גרם", "כף")[0] == pytest.approx(3)
    assert units.convert(1, 'ק"ג', "כף")[0] == pytest.approx(50)


def test_deleted_conversion_can_be_added_again_and_does_not_return_alone(db, units):
    units.delete(_pair(units, UnitType.PINCH, UnitType.GRAM).id)
    assert _pair(units, UnitType.GRAM, UnitType.PINCH) is None
    assert units.seed_system_conversions() == 0 and _pair(units, UnitType.PINCH, UnitType.GRAM) is None
    units.create(UnitConversionCreate(from_unit="קורט", to_unit="גרם", factor=0.4))
    assert units.convert(1, "גרם", "קורט")[0] == pytest.approx(2.5)


def test_directions_that_disagree_are_repaired_at_start(db, units):
    row = _pair(units, UnitType.TEASPOON, UnitType.GRAM)
    db.query(UnitConversion).filter_by(id=row.id).update({"factor": 8, "updated_at": __import__("datetime").datetime(2030, 1, 1)})
    db.commit()
    units.seed_system_conversions()
    assert units.convert(80, "גרם", "כפית")[0] == pytest.approx(10)


def test_custom_conversions_chain_and_may_join_count_and_weight(db, units):
    with pytest.raises(Exception):
        units.convert(1, "שן", "גרם")
    units.create(UnitConversionCreate(from_unit="שן", to_unit="גרם", factor=5))
    units.create(UnitConversionCreate(from_unit="שרוול", to_unit="חבילה", factor=10))
    units.create(UnitConversionCreate(from_unit="חבילה", to_unit="יחידות", factor=50))
    assert units.convert(4, "שן", 'ק"ג')[0] == pytest.approx(0.02)
    assert units.convert(1000, "יחידות", "שרוול")[0] == pytest.approx(2)
    with pytest.raises(Exception):
        units.create(UnitConversionCreate(from_unit="שן", to_unit="שן", factor=5))


def _product(db, name, unit, **values):
    product = Product(name=name, unit=unit, category="אחר", **{"quantity_in_stock": 0, "package_quantity": 1, **values})
    db.add(product)
    db.flush()
    return product


def test_a_conversion_changes_dish_cost_stock_and_shopping(db, units):
    e = event(db, 10)
    spice = _product(db, "פפריקה", UnitType.GRAM, price_per_unit=1)
    dish, row = _dish(db, e, "תבשיל", serving_size=10)
    row.quantity = 1
    db.add(DishIngredient(dish_id=dish.id, product_id=spice.id, quantity=2, unit=UnitType.TABLESPOON))
    db.commit()
    DishService(db)._recalc_cost(DishService(db)._get_or_404(dish.id))
    db.commit()
    assert dish.base_price == 3
    units.update(_pair(units, UnitType.TABLESPOON, UnitType.GRAM).id, UnitConversionUpdate(factor=25))
    db.refresh(dish)
    db.refresh(e)
    assert dish.base_price == 5
    bought = next(i for i in EventService(db).get_shopping_list(e.id)["items"] if i["name"] == "פפריקה")
    assert (bought["quantity"], bought["unit"]) == (50, "גרם")
    assert EventService(db)._stock_movements(e)[spice.id] == 50


def test_a_custom_conversion_reaches_the_calculated_quantities(db, units):
    """A topping counted in ml, whose product is kept in packages."""
    e = event(db, 80)
    sauce = _product(db, "רוטב הדרים", UnitType.BUNDLE)
    dish, _ = _dish(db, e, "חסה")
    db.add(DishCalculationRule(dish_id=dish.id, rule_type="workbook", name="רוטב", product_id=sauce.id,
                               params={"formula_key": "citrus_sauce"}, is_active=True))
    db.commit()
    s = _summary(db, e)
    assert any("אין המרה" in w for w in s.warnings) and _row(s, "רוטב").product_id is None
    units.create(UnitConversionCreate(from_unit="חבילה", to_unit='מ"ל', factor=350))
    row = _row(_summary(db, e), "רוטב הדרים")
    assert (row.quantity, row.unit) == (2, "חבילה")  # 10 bowls × 70 ml


def test_rolls_are_not_taken_as_packages(db, units):
    e = event(db, 100)
    rolls = _product(db, "לחמניות", UnitType.BUNDLE, quantity_in_stock=500)
    db.commit()
    assert _row(_summary(db, e), "לחמניות").product_id is None  # chosen in Settings, never by its name
    _save(db, lambda config: config["rolls"].update(product_id=rolls.id))
    s = _summary(db, e)
    assert _row(s, "לחמניות").product_id is None and any("לחמניות" in w for w in s.warnings)
    units.create(UnitConversionCreate(from_unit="חבילה", to_unit="יחידות", factor=30))
    assert _row(_summary(db, e), "לחמניות").quantity == 5


# ── the set table ─────────────────────────────────────────────────────

def _set(db, group, items, **values):
    kind = TableSettingKind(name=values.pop("name", group), group=group, items=items, **values)
    db.add(kind)
    db.commit()
    return kind


def _item(name, quantity=1, basis="place_setting"):
    return {"name": name, "tool_id": None, "quantity": quantity, "quantity_basis": basis}


def test_one_tool_per_table_follows_the_tables_typed_in_the_event(db):
    menu = _menu(db)
    e = event(db, 100)
    e.menu_type = "בדיקה"
    _set(db, "disposable", [_item("צלחת", 2), _item("קערה", 1, "serving_group")], is_default=True)
    s = _summary(db, e)
    assert (_row(s, "צלחת").quantity, _row(s, "קערה").quantity) == (200, 13)
    s = _summary(db, e, quantity_overrides={"tables": 10})
    assert (_row(s, "צלחת").quantity, _row(s, "קערה").quantity) == (200, 10)
    assert menu


def test_an_approved_event_shows_the_set_it_was_approved_with(db):
    _menu(db)
    e = event(db, 40)
    e.menu_type = "בדיקה"
    kind = _set(db, "disposable", [_item("צלחת")], is_default=True)
    EventService(db).change_status(e.id, EventStatus.APPROVED.value)
    kind.items = [_item("קערית")]
    db.commit()
    s = EventService(db).calculations.summarize(e)
    assert [row["name"] for row in (s.table_setting or {})["items"]] == ["צלחת"]
    assert _row(s, "צלחת") and not _row(s, "קערית")
    EventService(db).change_status(e.id, EventStatus.DRAFT.value)
    s = EventService(db).calculations.summarize(e)
    assert [row["name"] for row in s.table_setting["items"]] == ["קערית"]


def test_tray_spare_counts_every_guest(db):
    _menu(db, is_tray_menu=True)
    e = event(db, 41)
    e.menu_type = "בדיקה"
    _set(db, "tray", [_item("כוס"), _item("מלקחיים", 1, "serving_group")], is_default=True)
    s = _summary(db, e)
    assert (_row(s, "כוס").quantity, _row(s, "מלקחיים").quantity) == (41, math.ceil(41 / 8))
