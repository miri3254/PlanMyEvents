"""Every number is edited in Settings, in the menu and in the event (user 2026-12-27)."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.core.enums import EventStatus, ProductCategory, UnitType
from app.models.calculation import EventCalculationSnapshot
from app.models.dish import Dish, DishIngredient
from app.models.event import EventDish
from app.models.menu import DishMenuMapping, MenuCategory, MenuTemplate
from app.models.product import Product
from app.schemas.calculation import EventCalculationSettingsUpdate
from app.schemas.calculation_config import CalculationConfigPayload
from app.services.calculation_config import DEFAULTS, CalculationConfigService, matches
from app.services.event_documents_service import EventDocumentsService
from app.services.event_service import EventService
from app.utils.errors import AppException
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse


def _save(db, change):
    """The original numbers with one change; the dishes stay linked, as on the Settings screen."""
    config = CalculationConfigService(db).view()["defaults"]
    change(config)
    return EventService(db).save_calculation_config(CalculationConfigPayload(**config).with_keys())


def _summary(db, e, **typed):
    calc = EventService(db).calculations
    if typed:
        calc.update_settings(e.id, EventCalculationSettingsUpdate(**typed))
        db.commit()
    return calc.summarize(e)


def _row(summary, name):
    return next((r for r in summary.product_requirements + summary.tool_requirements if r.name == name), None)


def _dish(db, e, name, category=None, **values):
    dish = Dish(name=name, **{"serving_size": 1, **values})
    db.add(dish)
    db.flush()
    row = EventDish(event_id=e.id, dish_id=dish.id, category_id=category.id if category else None, quantity=e.guest_count)
    db.add(row)
    db.commit()
    db.refresh(e)
    return dish, row


def sweet_menu(db, amounts, menu_type="שולחן מתוק"):
    """A sweet table menu with "one unit for every X guests" per dish; None = no amount set, 0 = typed in the event.
    A pair (dish, leader) shares the amount of the leader."""
    menu = MenuTemplate(name=menu_type, menu_type=menu_type, tablecloth_profile="sweet")
    db.add(menu)
    db.flush()
    category = MenuCategory(template_id=menu.id, name="hot", name_hebrew="חמות")
    db.add(category)
    db.flush()
    rows = {}
    for dish, guests in amounts.items():
        rows[dish.id] = DishMenuMapping(dish_id=dish.id, category_id=category.id,
                                        units_per_guest=None if guests is None else 1 / guests if guests else 0)
        db.add(rows[dish.id])
    db.commit()
    return menu, category, rows


def test_the_defaults_are_valid_and_change_nothing(db):
    e = event(db, 100)
    before = _summary(db, e).model_dump()
    _save(db, lambda config: None)
    after = _summary(db, e).model_dump()
    assert [(r["name"], r["quantity"]) for r in before["product_requirements"]] == [
        (r["name"], r["quantity"]) for r in after["product_requirements"]]


def test_settings_change_every_draft_at_once(db):
    e = event(db, 100)

    def change(config):
        config["tables"]["guests_per_table"] = 10
        config["waiters"]["regular"] = {"guests": 40, "disposable": 1, "real": 2}
        config["rolls"]["per_portion"]["regular"] = 2
        config["tablecloths"]["portions_per_cloth"]["regular"] = 10
        config["tablecloths"]["spare_per"] = 0
        config["drinks"]["items"][0]["portions_per_bottle"]["regular"] = 20
        config["drinks"]["items"].append({"key": "", "name": "לימונדה", "round": "up", "portions_per_bottle": {
            "regular": 25, "sweet": 0, "shabbat": 0, "shabbat_split": 0}, "product_id": None})
        config["crackers"]["portions_per_pack"]["regular"] = 50

    _save(db, change)
    s = _summary(db, e)
    assert (s.table_count, s.waiter_count) == (10, 3)
    assert _row(s, "לחמניות").quantity == 200 and _row(s, "מפות מלבן").quantity == 10
    assert _row(s, "פפסי").quantity == 5 and _row(s, "לימונדה").quantity == 4 and _row(s, "מציות").quantity == 2
    assert "40" in s.waiter_formula_label and "10" in s.table_formula_label


def test_waiters_by_dishware_and_shabbat(db):
    e = event(db, 100)
    service = EventService(db).calculations
    assert service.waiter_count(e) == 4
    e.is_real_dishes = True
    assert service.waiter_count(e) == 6
    shabbat = event(db, 140, "שבת")
    assert service.waiter_count(shabbat) == 6


def test_an_approved_event_keeps_the_numbers_of_its_approval(db):
    e = event(db, 100)
    service = EventService(db)
    service.change_status(e.id, EventStatus.APPROVED.value)
    _save(db, lambda config: (config["rolls"]["per_portion"].update(regular=9), config["waiters"]["regular"].update(disposable=9)))
    s = _summary(db, e)
    assert _row(s, "לחמניות").quantity == 150 and s.waiter_count == 4
    # Also when the approved event itself is changed later.
    db.refresh(e)
    e.guest_count = 200
    fresh = EventService(db)
    fresh.calculations.snapshot_event(e)
    s = fresh.calculations.summarize(e)
    assert _row(s, "לחמניות").quantity == 300 and s.waiter_count == 8
    # Back to a draft: Settings again.
    fresh.change_status(e.id, EventStatus.DRAFT.value)
    assert _row(EventService(db).calculations.summarize(e), "לחמניות").quantity == 1800


def test_an_event_approved_before_the_settings_existed_keeps_its_waiters(db):
    e = event(db, 100)
    e.is_real_dishes = True
    EventService(db).change_status(e.id, EventStatus.APPROVED.value)
    db.query(EventCalculationSnapshot).filter_by(event_id=e.id, calculation_type="config").delete()
    db.commit()
    assert EventService(db).calculations.waiter_count(e) == 4


def test_a_quantity_typed_in_the_event_wins_and_can_be_cleared(db):
    e = event(db, 100)
    keys = {r.name: r.override_key for r in _summary(db, e).product_requirements}
    s = _summary(db, e, quantity_overrides={keys["פפסי"]: 3, keys["לחמניות"]: 40, "tablecloths:rectangle": 5, "waiters": 7, "tables": 9})
    assert _row(s, "פפסי").quantity == 3 and _row(s, "פפסי").computed_quantity == 12
    assert _row(s, "לחמניות").quantity == 40 and _row(s, "מפות מלבן").quantity == 5
    assert (s.waiter_count, s.computed_waiter_count, s.table_count, s.computed_table_count) == (7, 4, 9, 13)
    assert "הוזן באירוע" in _row(s, "פפסי").formula_label
    s = _summary(db, e, quantity_overrides={keys["פפסי"]: None})
    assert _row(s, "פפסי").quantity == 12 and s.waiter_count == 4


def test_a_drink_that_rounds_to_zero_can_still_be_typed(db):
    e = event(db, 5)
    assert _row(_summary(db, e), "מים") is None
    assert _row(_summary(db, e, quantity_overrides={"drink:water": 2}), "מים").quantity == 2


def _menu(db, profile="regular", **values):
    menu = MenuTemplate(name="תפריט", menu_type="בדיקה", tablecloth_profile=profile, **values)
    db.add(menu)
    db.flush()
    category = MenuCategory(template_id=menu.id, name="hot", name_hebrew="חמות")
    db.add(category)
    db.commit()
    return menu, category


def test_quantities_set_in_the_menu(db):
    menu, category = _menu(db)
    e = event(db, 100, "בדיקה")
    first, _ = _dish(db, e, "קציצות", category)
    second, _ = _dish(db, e, "עוף", category)
    third, _ = _dish(db, e, "דג", category)
    for dish in (first, second, third):
        db.add(DishMenuMapping(dish_id=dish.id, category_id=category.id, units_per_guest=0.5 if dish is third else None))
    db.commit()
    assert _row(_summary(db, e), "קציצות") is None and _row(_summary(db, e), "דג").quantity == 50
    category.units_per_guest = 1.5
    db.commit()
    s = _summary(db, e)
    assert [_row(s, n).quantity for n in ("קציצות", "עוף", "דג")] == [75, 75, 50]
    s = _summary(db, e, dish_order_quantities={str(first.id): 20})
    assert [_row(s, n).quantity for n in ("קציצות", "עוף", "דג")] == [20, 150, 50]


def test_the_amount_of_the_dish_wins_over_its_category(db):
    menu, category = _menu(db, "sweet")
    e = event(db, 90, "בדיקה")
    dish, _ = _dish(db, e, "סיגרים", category)
    category.units_per_guest = 2
    mapping = DishMenuMapping(dish_id=dish.id, category_id=category.id)
    db.add(mapping)
    db.commit()
    assert _row(_summary(db, e), "סיגרים").quantity == 180
    mapping.units_per_guest = 0.5
    db.commit()
    assert _row(_summary(db, e), "סיגרים").quantity == 45


def test_recipe_stock_follows_the_order_quantity(db):
    e = event(db, 300, "שולחן מתוק")
    flour = Product(name="קמח", unit=UnitType.GRAM, category=ProductCategory.DRY, quantity_in_stock=100000)
    db.add(flour)
    db.flush()
    dish, _ = _dish(db, e, "סיגרים", serving_size=10)
    sweet_menu(db, {dish: 2})
    db.add(DishIngredient(dish_id=dish.id, product_id=flour.id, quantity=100, unit=UnitType.GRAM))
    db.commit()
    db.refresh(dish)
    service = EventService(db)
    # 300 guests order 150 units; one recipe makes 10: 15 recipes, not 30.
    assert service._stock_movements(e) == {flour.id: 1500}
    item = next(i for i in service.get_shopping_list(e.id)["items"] if (i["name"] if isinstance(i, dict) else i.name) == "קמח")
    assert (item["quantity"] if isinstance(item, dict) else item.quantity) == 1500


def test_a_prepared_dish_in_stock_is_not_taken_twice(db):
    e = event(db, 300, "שולחן מתוק")
    flour = Product(name="קמח", unit=UnitType.GRAM, category=ProductCategory.DRY, quantity_in_stock=100000)
    ready = Product(name="סיגרים", unit=UnitType.UNIT, category=ProductCategory.FROZEN, quantity_in_stock=500)
    db.add_all([flour, ready])
    db.flush()
    dish, _ = _dish(db, e, "סיגרים")
    sweet_menu(db, {dish: 2})
    db.add(DishIngredient(dish_id=dish.id, product_id=flour.id, quantity=100, unit=UnitType.GRAM))
    db.commit()
    db.refresh(dish)
    assert EventService(db)._stock_movements(e) == {ready.id: 150}


def test_fixed_items_count_link_to_stock_and_reach_the_documents(db):
    e = event(db, 80)
    bags = Product(name="שקיות אשפה", unit=UnitType.UNIT, category=ProductCategory.CLEANING, quantity_in_stock=3)
    db.add(bags)
    db.commit()

    def change(config):
        items = {item["key"]: item for item in config["fixed_items"]}
        items["garbage_bags"].update(product_id=bags.id, quantity=2, unit="יחידות", per=25, basis="guest")
        config["fixed_items"].append({"group": "extras", "name": "נרות", "quantity": 3, "basis": "table", "per": 2})
        config["fixed_items"] = [item for item in config["fixed_items"] if item.get("key") != "salt"]

    saved = _save(db, change)
    assert any(item["key"] == "added1" for item in saved["config"]["fixed_items"])
    s = _summary(db, e)
    extras = {r.name: r.quantity for r in s.fixed_items if r.group == "extras"}
    assert extras == {"כפפות": 1, "שקיות אשפה": 8, "מלחיות": 10, "ברכונים": 60, "נרות": 15}
    row = _row(s, "שקיות אשפה")
    assert (row.product_id, row.quantity, row.need_to_buy_quantity) == (bags.id, 8, 5)
    assert EventService(db)._stock_movements(e) == {bags.id: 8}
    assert EventDocumentsService(db).packing_list(e).getvalue().startswith(b"%PDF")


def test_a_product_added_to_one_event(db):
    e = event(db, 80)
    cover = Product(name="ניילון לשולחן", unit=UnitType.UNIT, category=ProductCategory.CLEANING, quantity_in_stock=1)
    db.add(cover)
    db.commit()
    s = _summary(db, e, extra_products=[{"product_id": cover.id, "name": "ניילון", "quantity": 4}])
    assert _row(s, "ניילון לשולחן").need_to_buy_quantity == 3
    assert EventService(db)._stock_movements(e)[cover.id] == 4


def test_fee_and_vat_reach_the_drafts_that_did_not_type_their_own(db):
    follows, own = event(db, 100), event(db, 100)
    calc = EventService(db).calculations
    for e, vat in ((follows, 1.18), (own, 1.1)):
        calc.update_settings(e.id, EventCalculationSettingsUpdate(
            credit_card_enabled=True, credit_card_amount=1000, credit_card_installments=9, credit_card_vat_multiplier=vat))
    db.commit()
    assert calc.get_settings(follows.id).credit_card_installments == 3
    _save(db, lambda config: config["fees"].update(percent=3, vat_percent=20, max_installments=5))
    assert _summary(db, follows).charge_requirements[0].amount == 36
    assert _summary(db, own).charge_requirements[0].amount == 33


def test_what_cannot_be_saved(db):
    for change in (lambda c: c["tables"].update(guests_per_table=0), lambda c: c["rolls"]["per_portion"].update(regular=-1),
                   lambda c: c["drinks"]["items"].append(dict(c["drinks"]["items"][0], key="")), lambda c: c.update(other=1)):
        config = deepcopy(DEFAULTS)
        change(config)
        with pytest.raises(ValidationError):
            CalculationConfigPayload(**config)
    with pytest.raises(AppException):
        _save(db, lambda c: c["fixed_items"][0].update(product_id=999))


def test_keywords():
    assert matches("קוגל איטר, קוגל אטר", "קוגל אטריות") and not matches("קוגל תפו", "קוגל איטריות")
    assert matches("צולנט", "צ'ולנט בשרי") and not matches("", "כלום")


def test_changing_the_guests_shortly_before_the_event_only_warns(db):
    from datetime import datetime, timedelta
    from app.schemas.event import EventUpdate
    e = event(db, 100)
    e.date = datetime.now() + timedelta(days=30)
    db.commit()
    service = EventService(db)
    assert not any("מספר הסועדים שונה" in w for w in service.update_event(e.id, EventUpdate(guest_count=110))["warnings"])
    e.date = datetime.now() + timedelta(days=5)
    db.commit()
    result = EventService(db).update_event(e.id, EventUpdate(guest_count=120))
    assert result["guest_count"] == 120 and any("מ־110 ל־120" in w for w in result["warnings"])
    _save(db, lambda config: config["events"].update(guest_change_days=0))
    assert not any("מספר הסועדים שונה" in w for w in EventService(db).update_event(e.id, EventUpdate(guest_count=130))["warnings"])


def _tray_event(db, guests=60):
    menu, category = _menu(db, is_tray_menu=True)
    category.tray_price, category.tray_quantity, category.tray_cost = 100, 12, 40
    e = event(db, guests, "בדיקה")
    dish, _ = _dish(db, e, "מיני בורקס", category, base_price=10)
    db.add(DishMenuMapping(dish_id=dish.id, category_id=category.id, tray_price=150, tray_quantity=20, tray_packaging="קופסה"))
    db.commit()
    return menu, e, dish


def _total(db, e):
    service = EventService(db)
    service._recalc_total(e)
    return e.calculated_price


def test_trays_of_a_dish_are_priced_and_counted_by_the_dish_itself(db):
    menu, e, dish = _tray_event(db)
    service = EventService(db)
    result = service.set_dish_trays(e.id, dish.id, 3)
    assert result["tray_selections"][0]["price_per_tray"] == 150
    assert _row(_summary(db, e), "מיני בורקס").quantity == 60
    db.refresh(e)
    assert _total(db, e) == 450 + 175  # 35 for every 12 guests: 5 sets
    assert EventService(db).calculations._calculate_production_cost(e) == 120  # per tray, not per guest too
    service.set_dish_trays(e.id, dish.id, 5)
    assert _row(_summary(db, e), "מיני בורקס").quantity == 100
    service.change_status(e.id, EventStatus.APPROVED.value)
    db.refresh(e)
    assert (e.tray_selections[0].price_per_tray, e.tray_selections[0].cost_per_tray) == (150, 40)
    service.change_status(e.id, EventStatus.DRAFT.value)
    assert service.set_dish_trays(e.id, dish.id, 0)["tray_selections"] == []
    with pytest.raises(AppException):
        service.set_dish_trays(e.id, 999, 1)


def test_the_setting_surcharge_is_switched_in_the_menu_and_priced_in_settings(db):
    menu, e, _ = _tray_event(db)
    assert _total(db, e) == 175
    menu.setting_surcharge = False
    db.commit()
    assert _total(db, e) == 0
    menu.setting_surcharge, menu.is_tray_menu = True, False
    db.commit()
    assert _total(db, e) == 0  # no price was set for a regular menu
    _save(db, lambda c: c["setting_prices"].update(regular={"price": 4, "per": 1}))
    db.refresh(e)
    assert e.calculated_price == 240
    service = EventService(db)
    service.change_status(e.id, EventStatus.APPROVED.value)
    menu.setting_surcharge = False
    db.commit()
    _save(db, lambda c: c["setting_prices"].update(regular={"price": 9, "per": 1}))
    db.refresh(e)
    assert _total(db, e) == 240  # as approved


def test_a_full_setting_on_a_sweet_table(db):
    e = event(db, 80, "שולחן מתוק")
    _save(db, lambda c: c["setting_prices"].update(sweet_full_table=50))
    calc = EventService(db).calculations
    assert (calc.table_count(e), _total(db, e)) == (5, 0)
    calc.update_settings(e.id, EventCalculationSettingsUpdate(full_setting=True))
    db.commit()
    assert (calc.table_count(e), _total(db, e)) == (10, 500)
    assert _row(_summary(db, e), "מפות מלבן").quantity == 12  # set for all 80: 10 and 2 spare, not 5 and 1


def test_the_card_fee_is_always_of_the_agreed_final_price(db):
    e = event(db, 100)
    e.base_price_per_guest = 100
    calc = EventService(db).calculations
    calc.update_settings(e.id, EventCalculationSettingsUpdate(credit_card_enabled=True))
    db.commit()
    assert _total(db, e) == pytest.approx(10259.6)
    e.final_price = 9000
    assert _total(db, e) == pytest.approx(10233.64)
    assert _summary(db, e).charge_requirements[0].amount == pytest.approx(233.64)
    assert calc.credit_fee_in_price(e) == pytest.approx(233.64) and calc.revenue_before_fee(e) == 9000


def test_food_cost_follows_the_order_quantity(db):
    """User 2026-12-28: on a sweet table a dish costs the portions that are ordered, not one for every guest."""
    from app.services.dashboard_service import DashboardService
    e = event(db, 250, "שולחן מתוק")
    rice, _ = _dish(db, e, "אורז", base_price=10)
    cigars, _ = _dish(db, e, "סיגרים", base_price=2)
    pie, _ = _dish(db, e, "פשטידת בצל", base_price=5)
    _dish(db, e, "סלט ירוק", base_price=1)  # no rule: for every guest
    sweet_menu(db, {rice: 3, cigars: 2, pie: 0})
    assert _summary(db, e).production_cost == 84 * 10 + 125 * 2 + 0 + 250
    typed = _summary(db, e, dish_order_quantities={str(pie.id): 40}).production_cost
    assert typed == 84 * 10 + 125 * 2 + 40 * 5 + 250
    assert DashboardService(db)._calculate_event_profitability(e)["food_cost"] == typed


def test_food_cost_of_an_approved_event_uses_its_approved_quantities(db):
    e = event(db, 90, "שולחן מתוק")
    rice, _ = _dish(db, e, "אורז", base_price=10)
    _, _, rows = sweet_menu(db, {rice: 3})
    EventService(db).change_status(e.id, EventStatus.APPROVED.value)
    rows[rice.id].units_per_guest = 1
    db.commit()
    assert EventService(db).calculations.summarize(e).production_cost == 300


def test_food_cost_of_a_regular_menu_stays_per_guest(db):
    e = event(db, 100)
    _dish(db, e, "אורז", base_price=10)
    assert _summary(db, e).production_cost == 1000


def test_portions_per_guest_on_a_sweet_table(db):
    """User 2026-12-28: a number in Settings, and another one for a single event. 3 = the workbook."""
    e = event(db, 90, "שולחן מתוק")
    rice, _ = _dish(db, e, "אורז", base_price=10)
    pie, _ = _dish(db, e, "פשטידת בצל")
    sweet_menu(db, {rice: 3, pie: 0})
    s = _summary(db, e, dish_order_quantities={str(pie.id): 20})
    assert s.portions_per_guest == {"kind": "sweet", "value": 3, "default": 3, "typed": False}
    assert _row(s, "אורז").quantity == 30
    _save(db, lambda c: c["portions"].update(sweet=4))
    assert _row(_summary(db, e), "אורז").quantity == 40
    s = _summary(db, e, portions_per_guest=6, dish_order_quantities={str(pie.id): 20})
    assert (_row(s, "אורז").quantity, _row(s, "פשטידת בצל").quantity, s.production_cost) == (60, 20, 600)
    assert s.portions_per_guest["typed"] and s.portions_per_guest["default"] == 4
    assert _row(_summary(db, e, portions_per_guest=None), "אורז").quantity == 40


def test_portions_per_guest_of_trays(db):
    menu, category = _menu(db, is_tray_menu=True)
    category.tray_quantity = 12
    e = event(db, 50, "בדיקה")
    first, _ = _dish(db, e, "בורקס", category)
    _dish(db, e, "טורטיה", category)
    s = _summary(db, e)
    row = _row(s, "בורקס")
    assert s.portions_per_guest["value"] == 3 and row.quantity == 75 and row.details["suggested_trays"] == 7
    assert _row(_summary(db, e, portions_per_guest=5), "בורקס").quantity == 125
    _save(db, lambda c: c["portions"].update(tray=0))
    assert _row(_summary(db, e), "טורטיה").quantity == 125  # the event's own number stays
    # A number of trays that was set wins, and the other dishes keep their part.
    EventService(db).set_dish_trays(e.id, first.id, 4)
    db.refresh(e)
    s = _summary(db, e)
    assert (_row(s, "בורקס").quantity, _row(s, "טורטיה").quantity) == (48, 125)


def test_regular_menus_have_no_portions_per_guest(db):
    assert _summary(db, event(db, 50)).portions_per_guest is None
