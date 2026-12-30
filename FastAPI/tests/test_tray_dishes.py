"""A dish of the type "מגש אירוח": filled in on the dish, ordered by the number of trays (user 2026-12-30)."""
from app.core.dish_types import TRAY
from app.models.dish import DishIngredient
from app.models.event import EventTraySelection
from app.models.product import Product
from app.core.enums import UnitType
from app.schemas.calculation_config import CalculationConfigPayload
from app.services.calculation_config import CalculationConfigService
from app.services.event_service import EventService
from tests.test_calculation_config import _dish, _menu, _row, _summary
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse
from tests.test_retest_findings_2026_12_26 import client  # noqa: F401


def _tray(db, e, name, category, **values):
    return _dish(db, e, name, category, dish_type=TRAY, serving_size=None, **values)[0]


def _product(db, name, unit=UnitType.TRAY, stock=2, **values):
    row = Product(name=name, category="קפואים", unit=unit, quantity_in_stock=stock, **values)
    db.add(row)
    db.commit()
    return row


def test_whole_trays_are_ordered_from_the_stock(db):
    menu, category = _menu(db, is_tray_menu=True)
    category.tray_quantity = 12  # of the menu; the dish says by itself what its tray is
    e = event(db, 50, "בדיקה")
    quiche = _tray(db, e, "מגש קישים", category, tray_portions=22, base_price=10)
    salad = _tray(db, e, "סלט גדול", category, tray_guests="12-15")
    _product(db, "מגש קישים")
    _product(db, "סלט גדול", UnitType.UNIT, stock=0)
    service = EventService(db)
    service.set_dish_trays(e.id, quiche.id, 5)
    service.set_dish_trays(e.id, salad.id, 3)
    db.refresh(e)
    s = _summary(db, e)
    row = _row(s, "מגש קישים")
    assert (row.quantity, row.unit, row.need_to_buy_quantity) == (5, "מגש", 3) and row.product_id
    assert _row(s, "סלט גדול").quantity == 3 and _row(s, "סלט גדול").product_id
    assert s.production_cost is None  # the cost of a dish is for one guest and says nothing of a tray
    assert not [w for w in s.warnings if "כמה מגשים" in w]
    assert not set("×/=") & set(row.formula_label)


def test_a_tray_in_a_regular_menu_and_its_price_in_a_tray_menu(db):
    menu, category = _menu(db)
    category.units_per_guest = 2
    e = event(db, 40, "בדיקה")
    tray = _tray(db, e, "מגש פירות", category)
    assert _row(_summary(db, e), "מגש פירות").quantity == 0
    EventService(db).set_dish_trays(e.id, tray.id, 2)
    db.refresh(e)
    assert _row(_summary(db, e), "מגש פירות").quantity == 2
    menu.is_tray_menu, category.tray_price = True, 160
    db.commit()
    EventService(db).set_dish_trays(e.id, tray.id, 3)
    db.refresh(e)
    assert e.tray_selections[0].tray_count == 3


def test_one_dish_in_two_categories_counts_the_trays_of_both_once(db):
    menu, category = _menu(db, is_tray_menu=True)
    e = event(db, 40, "בדיקה")
    tray = _tray(db, e, "מגש פירות", category)
    from app.models.event import EventDish
    db.add(EventDish(event_id=e.id, dish_id=tray.id, quantity=1))
    for count in (2, 1):
        db.add(EventTraySelection(event_id=e.id, dish_id=tray.id, category_id=category.id, tray_count=count))
    db.commit()
    db.refresh(e)
    assert sum(r.quantity for r in _summary(db, e).product_requirements if r.name == "מגש פירות") == 3


def test_the_recipe_of_a_tray_is_taken_once_for_each_tray(db):
    menu, category = _menu(db, is_tray_menu=True)
    e = event(db, 40, "בדיקה")
    tray = _tray(db, e, "מגש פירות", category)
    apples = _product(db, "תפוחים", UnitType.UNIT, stock=100)
    db.add(DishIngredient(dish_id=tray.id, product_id=apples.id, quantity=7, unit=UnitType.UNIT))
    db.commit()
    EventService(db).set_dish_trays(e.id, tray.id, 3)
    items = {i["name"]: i for i in EventService(db).get_shopping_list(e.id)["items"]}
    assert items["תפוחים"]["quantity"] == 21


def test_the_dish_keeps_what_a_tray_holds_and_the_type_is_fixed(client):
    dish = client.post("/api/dishes", json={"name": "מגש כריכים", "dish_type": TRAY, "tray_guests": "12-15", "tray_portions": 20}).json()
    assert (dish["tray_guests"], dish["tray_portions"]) == ("12-15", 20)
    dish = client.put(f"/api/dishes/{dish['id']}", json={"tray_guests": None}).json()
    assert (dish["tray_guests"], dish["tray_portions"]) == (None, 20)
    index = client.get("/api/lookup").json()["dish_types"].index(TRAY)
    assert client.put(f"/api/lookup/dish_types/{index}", json={"value": "אחר"}).status_code == 409
    assert client.delete(f"/api/lookup/dish_types/{index}").status_code == 409


def test_settings_saved_with_portions_from_trays_still_save(db):
    config = CalculationConfigService(db).view()["defaults"]
    config["portions"]["tray"] = 3
    saved = EventService(db).save_calculation_config(CalculationConfigPayload(**config).with_keys())
    assert saved["config"]["portions"] == {"sweet": 3}
