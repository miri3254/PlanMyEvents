"""The amounts of a sweet table are set in its menu only (user 2026-12-30), and the kinds of meat in Settings."""
import json
import sqlite3

import pytest

from app.core.enums import ProductCategory, UnitType
from app.db import upgrade
from app.models.calculation import DishCalculationRule
from app.models.menu import DishMenuMapping, MenuCategory
from app.models.product import Product
from app.services.calculation_config import CalculationConfigService, per_guest
from app.services.menu_service import MenuService
from app.utils.errors import AppException
from tests.test_calculation_config import _dish, _menu, _row, _save, _summary, sweet_menu
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse
from tests.test_report_items_2026_12_27 import OLD, _new_file


def test_zero_is_typed_in_the_event_and_typing_wins(db):
    e = event(db, 120, "שולחן מתוק")
    pie, _ = _dish(db, e, "פשטידת בצל")
    kugel, _ = _dish(db, e, "קוגל איטריות")
    sweet_menu(db, {pie: 0, kugel: 3})
    assert _row(_summary(db, e), "פשטידת בצל").quantity == 0
    s = _summary(db, e, dish_order_quantities={str(pie.id): 25, str(kugel.id): 7})
    assert _row(s, "פשטידת בצל").quantity == 25 and _row(s, "קוגל איטריות").quantity == 7


@pytest.mark.parametrize("guests_per_unit", [1.5, 2, 3, 7, 11, 13, 49])
def test_the_menu_amount_is_exact(db, guests_per_unit):
    """The menu screen writes "one for every 11 guests" as 1/11, which must not add a unit when rounding up."""
    _, category = _menu(db, "sweet")
    e = event(db, int(guests_per_unit * 10), "בדיקה")
    dish, _ = _dish(db, e, "סיגרים", category)
    db.add(DishMenuMapping(dish_id=dish.id, category_id=category.id, units_per_guest=1 / guests_per_unit))
    db.commit()
    row = _row(_summary(db, e), "סיגרים")
    assert row.quantity == 10 and row.formula_label.startswith(f"יחידה אחת לכל {guests_per_unit:g} סועדים")


def test_typed_amounts_stay_as_typed():
    assert [float(per_guest(v)) for v in (0, None, 1.5, 0.3333, 0.12345)] == [0, 0, 1.5, 0.3333, 0.12345]


def test_dishes_of_the_menu_share_one_amount(db):
    e = event(db, 120, "שולחן מתוק")
    first, _ = _dish(db, e, "צ'ולנט")
    second, _ = _dish(db, e, "תפוחי אדמה")
    menu, category, rows = sweet_menu(db, {first: 3, second: 3})
    names, service = ("צ'ולנט", "תפוחי אדמה"), MenuService(db)
    quantities = lambda: [_row(_summary(db, e), name).quantity for name in names]  # noqa: E731
    assert quantities() == [40, 40]
    a, b = rows[first.id], rows[second.id]
    service.update_dish_mapping(b.id, {"shares_with_id": a.id})
    assert quantities() == [20, 20]
    service.update_dish_mapping(a.id, {"units_per_guest": 0.5})  # both follow
    assert quantities() == [30, 30] and b.units_per_guest == 0.5
    with pytest.raises(AppException, match="מאותו תפריט"):
        service.update_dish_mapping(a.id, {"shares_with_id": b.id})
    service.update_dish_mapping(b.id, {"units_per_guest": 0.25})  # a number of its own ends the sharing
    assert quantities() == [60, 30] and b.shares_with_id is None


def test_the_others_go_on_sharing_when_a_dish_leaves_the_menu(db):
    e = event(db, 120, "שולחן מתוק")
    dishes = [_dish(db, e, name)[0] for name in ("א", "ב", "ג")]
    menu, category, rows = sweet_menu(db, {dish: 3 for dish in dishes})
    a, b, c = (rows[dish.id] for dish in dishes)
    service = MenuService(db)
    for row in (b, c):
        service.update_dish_mapping(row.id, {"shares_with_id": a.id})
    service.remove_dish_mapping(a.id)
    assert (b.shares_with_id, c.shares_with_id, b.units_per_guest) == (None, b.id, 1 / 3)
    s = _summary(db, e)
    assert [_row(s, name).quantity for name in ("ב", "ג")] == [20, 20]


def test_a_dish_without_an_amount_is_said(db):
    e = event(db, 120, "שולחן מתוק")
    first, _ = _dish(db, e, "קוגל")
    second, _ = _dish(db, e, "פסטלים")
    salad, _ = _dish(db, e, "סלט")
    menu, category, rows = sweet_menu(db, {first: None, second: None})
    said = lambda: [w for w in _summary(db, e).warnings if w.startswith("שולחן מתוק")]  # noqa: E731
    assert len(said()) == 1 and "עוד לא נקבעו כמויות" in said()[0]
    salads = MenuCategory(template_id=menu.id, name="salads", name_hebrew="סלטים")
    db.add(salads)
    db.flush()
    db.add(DishMenuMapping(dish_id=salad.id, category_id=salads.id))
    rows[first.id].units_per_guest = 1 / 3
    db.commit()
    db.refresh(menu)
    assert len(said()) == 1 and "פסטלים" in said()[0] and "סלט" not in said()[0]  # salads are made by the bowl
    rows[second.id].units_per_guest = 0
    db.commit()
    assert said() == []


@pytest.mark.parametrize("unit, needed", [(UnitType.GRAM, 4500), (UnitType.KG, 4.5)])
def test_meat_is_taken_in_the_unit_of_the_product(db, unit, needed):
    e = event(db, 90)
    beef = Product(name="בשר לצ'ולנט", unit=unit, category=ProductCategory.MEAT, quantity_in_stock=0)
    db.add(beef)
    dish, _ = _dish(db, e, "צ'ולנט")
    db.add(DishCalculationRule(dish_id=dish.id, rule_type="meat", name="בשר", product_id=beef.id, params={"formula": "cholent_beef"}))
    db.commit()
    row = _row(_summary(db, e), "בשר לצ'ולנט")
    assert (row.quantity, row.unit) == (needed, unit.value)
    _save(db, lambda config: config["meat"][0].update(portions_per_unit=10))
    assert _row(_summary(db, e), "בשר לצ'ולנט").quantity == needed * 2
    assert CalculationConfigService(db).usage()["meat_dishes"] == {"cholent_beef": ["צ'ולנט"]}


def test_pieces_of_meat_are_whole_and_never_guessed_as_weight(db):
    e = event(db, 100)
    pieces = Product(name="חצאי חזה", unit=UnitType.UNIT, category=ProductCategory.MEAT, quantity_in_stock=5)
    weight = Product(name="חזה במשקל", unit=UnitType.KG, category=ProductCategory.MEAT, quantity_in_stock=5)
    db.add_all([pieces, weight])
    dish, _ = _dish(db, e, "חזה ממולא")
    rule = DishCalculationRule(dish_id=dish.id, rule_type="meat", name="חזה", product_id=pieces.id, params={"formula": "chicken_breast"})
    db.add(rule)
    db.commit()
    row = _row(_summary(db, e), "חצאי חזה")
    assert (row.quantity, row.need_to_buy_quantity) == (17, 12)  # 100 / 6
    rule.product_id = weight.id
    db.commit()
    s = _summary(db, e)
    assert _row(s, "חזה").product_id is None and any("אין המרה" in w for w in s.warnings)


@pytest.mark.parametrize("saved", [True, False])
def test_the_upgrade_moves_every_amount_to_the_menu(tmp_path, saved):
    path = _new_file(tmp_path / "old.db", OLD)
    names = {1: "בלינצ'ס גבינה", 2: "צ'ולנט", 3: 'תפו"א פיקנטי', 4: "סלט חסה", 5: "פשטידה", 6: "מאפה מיוחד", 7: "סיגרים"}
    conn = sqlite3.connect(path)
    now = {"created_at": "2026-01-01", "updated_at": "2026-01-01", "is_deleted": 0}

    def add(table, **values):
        values = {**now, **values}
        conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", list(values.values()))
    for table in ("dishes", "menu_templates", "menu_categories", "dish_menu_mappings"):
        conn.execute(f"DELETE FROM {table}")
    for dish_id, name in names.items():
        add("dishes", id=dish_id, name=name, kosher_type="PARVE", is_active=1)
    for menu_id, profile in ((1, "sweet"), (2, "regular")):
        add("menu_templates", id=menu_id, name=f"m{menu_id}", menu_type=f"m{menu_id}", tablecloth_profile=profile, min_guests=1,
            base_price_per_guest=0, is_tray_menu=0, kosher_type="פרווה")
        add("menu_categories", id=menu_id, template_id=menu_id, name="c", name_hebrew="c", display_order=0, is_required=1)
        for dish_id in names:
            add("dish_menu_mappings", id=menu_id * 10 + dish_id, dish_id=dish_id, category_id=menu_id, display_order=dish_id, is_upgrade=0,
                units_per_guest=0.7 if dish_id == 7 else None)
    if saved:
        conn.execute("CREATE TABLE IF NOT EXISTS calculation_config (id INTEGER PRIMARY KEY, created_at DATETIME, updated_at DATETIME, "
                     "is_deleted BOOLEAN, deleted_at DATETIME, payload JSON)")
        rows = [{"key": "added1", "name": "מיוחד", "keywords": "מיוחד", "portions_per_unit": 8},
                {"key": "cholent", "name": "צ'ולנט", "keywords": "צולנט, תפו פיקנט", "portions_per_unit": 4},
                {"key": "blintz", "name": "בלינצ'ס", "keywords": "בלינצ", "portions_per_unit": 1.5},
                {"key": "cigars", "name": "סיגרים", "keywords": "סיגר", "portions_per_unit": 2}]
        add("calculation_config", id=1, payload=json.dumps({"sweet_dishes": rows}))
    conn.commit()
    conn.close()
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem is None
    conn = sqlite3.connect(path)
    found = {row[0]: row[1:] for row in conn.execute("SELECT id, units_per_guest, shares_with_id FROM dish_menu_mappings")}
    conn.close()
    each = 1 / 4 if saved else 1 / 3
    assert found[11] == (1 / 1.5, None) and found[12] == (each, None) and found[13] == (each, 12)  # one row = one shared amount
    assert found[14] == (None, None) and found[17] == (0.7, None)  # never had an amount; typed in the menu before
    assert (found[15], found[16]) == (((None, None), (1 / 8, None)) if saved else ((0, None), (None, None)))
    assert all(found[20 + dish_id] == (0.7 if dish_id == 7 else None, None) for dish_id in names)  # not a sweet table
