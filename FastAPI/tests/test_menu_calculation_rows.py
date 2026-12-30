"""Menus linked to the calculation rows of Settings, and one default row (user 2026-12-28)."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.core.enums import EventStatus, ProductCategory, UnitType
from app.models.calculation import EventCalculationSnapshot
from app.models.calculation_config import CalculationConfig
from app.models.event import Event
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.schemas.calculation_config import CalculationConfigUpdate
from app.schemas.calculation import EventCalculationSettingsUpdate
from app.services.calculation_config import DEFAULTS, CalculationConfigService, merged, row_tables
from app.services.event_calculation_service import EventCalculationService
from app.services.event_service import EventService
from app.services.menu_service import MenuService
from app.utils.errors import AppException
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse


def _menu(db, name, row=None):
    return MenuService(db).create_template({"name": name, **({} if row is None else {"tablecloth_profile": row})})


def _save(db, change=lambda config: None, links=None):
    config = CalculationConfigService(db).get()
    change(config)
    payload = CalculationConfigUpdate(**config, menu_links=links or {})
    return EventService(db).save_calculation_config(payload.with_keys(), payload.menu_links)


def _add_row(key, kind="regular", source="regular", **numbers):
    def change(config):
        config["menu_rows"].append({"key": key, "name": f"שורה {key}", "kind": kind})
        for table in row_tables(config):
            table[key] = deepcopy(table[source])
        for name, value in numbers.items():
            section, field = {"rolls": ("rolls", "per_portion"), "cloths": ("tablecloths", "portions_per_cloth"),
                              "matza": ("crackers", "portions_per_pack"), "drinks": ("drinks", "multipliers")}[name]
            config[section][field][key] = value
    return change


def _event(db, menu, guests=80):
    e = event(db, guests)
    e.menu_type = menu["menu_type"]
    db.commit()
    return e


def _count(db, e):
    s = EventCalculationService(db).summarize(e)
    by = lambda source: sum(r.quantity for r in s.product_requirements + s.tool_requirements if r.source_type == source)  # noqa: E731
    return {"rolls": by("rolls"), "cloths": by("tablecloths"), "matza": by("workbook_crackers"), "drinks": by("drink"),
            "waiters": s.waiter_count, "row": s.menu_row["key"], "linked": s.menu_row["linked"]}


def test_a_new_menu_without_a_choice_joins_the_default_category_whatever_its_name(db):
    menu = _menu(db, "שבת")
    e = _event(db, menu)
    assert (menu["category_key"], menu["category_name"]) == ("regular", "אירוע רגיל")
    assert (_count(db, e)["row"], _count(db, e)["rolls"]) == ("regular", 120)
    _save(db, lambda c: c.update(default_row="shabbat"))  # for new menus; this one stays where it is
    assert _count(db, e)["rolls"] == 120
    assert _menu(db, "עוד תפריט")["category_key"] == "shabbat"


@pytest.mark.parametrize("name", ["ליל שבת", "שבת יום"])
def test_every_shabbat_menu_is_multiplied_by_the_number_of_settings(db, name):
    """User 2026-12-30: always times the number of Settings, night or morning; two menus are two events."""
    e = _event(db, _menu(db, name, "shabbat"), 100)
    assert _count(db, e)["rolls"] == 300
    _save(db, lambda c: c["rolls"]["multipliers"].update(shabbat=3))
    assert _count(db, e)["rolls"] == 450


def test_kinds_of_rolls_may_add_up_to_more_than_the_whole(db):
    e = _event(db, _menu(db, "שבת", "shabbat"), 100)
    service = EventCalculationService(db)
    service.update_settings(e.id, EventCalculationSettingsUpdate(roll_splits=[
        {"name": "א", "percent": 50}, {"name": "ב", "percent": 50}, {"name": "ג", "percent": 20}]))
    rolls = [r.quantity for r in service.summarize(e).product_requirements if r.source_type == "rolls"]
    assert rolls == [150, 150, 60]
    with pytest.raises(ValidationError):
        EventCalculationSettingsUpdate(roll_splits=[{"name": "א", "percent": 50}, {"name": "ב", "percent": 30}])


def test_a_category_of_trays_makes_its_menus_tray_menus(db):
    menu = _menu(db, "מגשים", "tray")
    assert menu["is_tray_menu"] is True
    assert MenuService(db).update_template(menu["id"], {"tablecloth_profile": "regular"})["is_tray_menu"] is False
    _save(db, links={menu["id"]: "tray"})
    assert db.get(MenuTemplate, menu["id"]).is_tray_menu is True


def test_linking_a_menu_changes_all_the_amounts_of_its_events(db):
    menu, other = _menu(db, "חתונה"), _menu(db, "אחר")
    e, untouched = _event(db, menu), _event(db, other)
    before = _count(db, untouched)
    _save(db, _add_row("row_1", rolls=2, cloths=10, matza=20, drinks=3), {menu["id"]: "row_1"})
    after = _count(db, e)
    assert (after["rolls"], after["cloths"], after["matza"], after["linked"]) == (160, 8 + 2, 4, True)
    assert after["drinks"] > before["drinks"] * 2.8
    assert _count(db, untouched) == before


def test_waiters_belong_to_the_row(db):
    menu = _menu(db, "חתונה", "sweet")
    e = _event(db, menu, 100)
    assert _count(db, e)["waiters"] == 4
    _save(db, lambda c: c["waiters"]["sweet"].update(guests=25, disposable=1.5))
    assert _count(db, e)["waiters"] == 6
    assert _count(db, _event(db, _menu(db, "רגיל", "regular"), 100))["waiters"] == 4


def test_the_kind_of_a_new_row_decides_the_rest_of_the_calculation(db):
    menu = _menu(db, "מתוק מיוחד")
    e = _event(db, menu)
    assert EventCalculationService(db).table_count(e) == 10
    _save(db, _add_row("row_s", kind="sweet", source="sweet"), {menu["id"]: "row_s"})
    assert EventCalculationService(db).table_count(e) == 5  # half of the guests are set
    assert MenuService(db).get_template_by_id(menu["id"])["calculation_kind"] == "sweet"


def test_deleting_a_row_returns_its_menus_to_the_default(db):
    menu = _menu(db, "חתונה")
    e = _event(db, menu)
    _save(db, _add_row("row_1", rolls=2), {menu["id"]: "row_1"})

    def delete(config):
        config["menu_rows"] = [row for row in config["menu_rows"] if row["key"] != "row_1"]
        for table in row_tables(config):
            del table["row_1"]
    result = _save(db, delete)
    assert next(m for m in result["menus"] if m["id"] == menu["id"])["row"] == "regular"
    assert (_count(db, e)["row"], _count(db, e)["rolls"]) == ("regular", 120)
    # A deleted built-in row does not come back by itself, also not from the defaults.
    def delete_sweet(config):
        config["menu_rows"] = [row for row in config["menu_rows"] if row["key"] != "sweet"]
        for table in row_tables(config):
            del table["sweet"]
    config = _save(db, delete_sweet)["config"]
    assert all("sweet" not in table for table in row_tables(config))


def test_reset_keeps_no_link_to_a_row_that_is_gone(db):
    menu, sweet = _menu(db, "חתונה"), _menu(db, "מתוק", "sweet")
    _save(db, _add_row("row_1"), {menu["id"]: "row_1"})
    EventService(db).save_calculation_config(None)
    rows = {m["id"]: m["row"] for m in CalculationConfigService(db).menu_links()}
    assert (rows[menu["id"]], rows[sweet["id"]]) == ("regular", "sweet")
    assert db.get(MenuTemplate, menu["id"]).tablecloth_profile == "regular"


def test_an_approved_event_keeps_the_row_of_its_approval(db):
    menu = _menu(db, "חתונה", "regular")
    e = _event(db, menu)
    service = EventCalculationService(db)
    service.snapshot_event(e)
    e.status = EventStatus.APPROVED
    db.commit()
    before = _count(db, e)
    _save(db, lambda c: c["waiters"]["sweet"].update(guests=10), {menu["id"]: "sweet"})
    assert _count(db, e) == before
    assert EventCalculationService(db).table_count(e) == 10
    # An approval from before the link was kept: it is read from the saved formulas.
    row = db.query(EventCalculationSnapshot).filter_by(event_id=e.id, calculation_type="config").one()
    row.payload = {key: value for key, value in row.payload.items() if key != "menu_link"}
    db.commit()
    assert _count(db, e) == before
    # Another menu in the approved event is counted by the row of that menu.
    e.menu_type = _menu(db, "מתוק", "sweet")["menu_type"]
    db.commit()
    assert _count(db, e)["row"] == "sweet"


def test_settings_saved_before_the_rows_keep_every_number(db):
    old = deepcopy(DEFAULTS)
    del old["menu_rows"], old["default_row"], old["rolls"]["product_id"], old["crackers"]["product_id"]
    old["waiters"] = {"regular": {"guests": 40, "disposable": 5, "real": 6}, "shabbat": {"guests": 90, "disposable": 7, "real": 8}}
    old["rolls"]["per_portion"]["shabbat"] = 3
    del old["rolls"]["multipliers"]
    config = merged(old)
    assert config["waiters"]["sweet"] == old["waiters"]["regular"] and config["waiters"]["shabbat"] == old["waiters"]["shabbat"]
    assert config["rolls"]["per_portion"]["shabbat"] == 3 and config["rolls"]["multipliers"]["shabbat"] == 1
    db.add(CalculationConfig(payload=old))
    db.commit()
    assert _save(db)["config"] == CalculationConfigService(db).get()
    assert {key: value for key, value in config.items() if key != "garnishes"} == {
        key: value for key, value in _save(db)["config"].items() if key != "garnishes"}  # garnishes gain product_id


def test_linked_products_of_rolls_and_matzot(db):
    rolls = Product(name="לחמניות אישיות", unit=UnitType.UNIT, category=ProductCategory.ROLLS, quantity_in_stock=20)
    packs = Product(name="מצה עגולה", unit=UnitType.BUNDLE, category=ProductCategory.ROLLS, quantity_in_stock=1)
    db.add_all([rolls, packs])
    db.commit()
    e = _event(db, _menu(db, "מתוק", "sweet"))

    def link(config):
        config["rolls"]["product_id"], config["crackers"]["product_id"] = rolls.id, packs.id
    _save(db, link)
    rows = {r.source_type: r for r in EventCalculationService(db).summarize(e).product_requirements}
    assert (rows["rolls"].product_id, rows["rolls"].quantity, rows["rolls"].need_to_buy_quantity) == (rolls.id, 30, 10)
    assert (rows["workbook_crackers"].product_id, rows["workbook_crackers"].quantity, rows["workbook_crackers"].need_to_buy_quantity) == (packs.id, 5, 4)
    rolls.is_deleted = True
    db.commit()
    assert any("לחמניות" in w and "נמחק" in w for w in EventCalculationService(db).summarize(e).warnings)
    with pytest.raises(AppException):
        _save(db)


@pytest.mark.parametrize("change", [
    lambda c: c.update(default_row="nope"), lambda c: c.update(menu_rows=[]),
    lambda c: c["menu_rows"].append(dict(c["menu_rows"][0])), lambda c: c["rolls"]["per_portion"].pop("sweet"),
    lambda c: c["menu_rows"][0].update(kind="nope"), lambda c: c["menu_rows"][1].update(name="שבת"),
    lambda c: c["rolls"]["per_portion"].update(sweet=-1), lambda c: c["menu_rows"].append({"key": "row_1", "name": "חדש"}),
])
def test_rows_that_do_not_fit_are_refused(change):
    config = deepcopy(DEFAULTS)
    change(config)
    with pytest.raises(ValidationError):
        CalculationConfigUpdate(**config)


def test_a_link_to_a_row_that_does_not_exist(db):
    menu = _menu(db, "חתונה", "sweet")
    with pytest.raises(AppException):
        MenuService(db).update_template(menu["id"], {"tablecloth_profile": "nope"})
    assert MenuService(db).update_template(menu["id"], {"tablecloth_profile": ""})["tablecloth_profile"] == "regular"


def test_the_upgrade_doubles_shabbat_only():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).parents[1] / "alembic/versions/a3b4c5d6e7f9_menu_categories_no_split.py"
    spec = importlib.util.spec_from_file_location("menu_categories", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    old = {"drinks": {"multipliers": {"regular": 1, "sweet": 1, "shabbat": 1, "shabbat_split": 2.7}, "items": []},
           "tablecloths": {"multipliers": {"regular": 1, "sweet": 1, "shabbat": 1, "shabbat_split": 3}},
           "rolls": {"per_portion": {"regular": 1.5, "sweet": 0.375, "shabbat": 1.5, "shabbat_split": 4.2}}}
    new, moved, default = module._config(old, "regular")
    doubled = {"regular": 1, "sweet": 1, "shabbat": 2, "tray": 1}
    config = merged(new)
    assert config["rolls"]["multipliers"] == config["drinks"]["multipliers"] == config["tablecloths"]["multipliers"] == doubled
    assert config["rolls"]["per_portion"] == {"regular": 1.5, "sweet": 0.375, "shabbat": 1.5, "tray": 1.5}
    assert [row["key"] for row in config["menu_rows"]] == ["regular", "sweet", "shabbat", "tray"]
    assert moved == {"shabbat_split": "shabbat"} and default == "regular"


def test_the_upgrade_links_the_stock_and_drops_the_words(db):
    import importlib.util
    from pathlib import Path
    from app.core.enums import ToolCategory, ToolSubCategory
    from app.models.dish import Dish
    from app.models.tool import Tool
    from app.services.calculation_config import matches
    path = Path(__file__).parents[1] / "alembic/versions/b4c5d6e7f8a0_link_stock_no_words.py"
    spec = importlib.util.spec_from_file_location("link_stock", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db.add_all([Dish(name="מרק עוף", serving_size=1), Dish(name="סלט", serving_size=1)])
    db.commit()
    soup = db.query(Dish).filter_by(name="מרק עוף").one().id
    before = db.query(Tool).count()

    config = module.link(db.connection(), merged(None), matches)
    items = {item["key"]: item for item in config["fixed_items"]}
    assert (items["soup_ladle"]["dish_ids"], items["soup_ladle"]["with_dishes"]) == ([soup], True)
    assert items["steel_tray"]["with_dishes"] and not items["steel_tray"]["dish_ids"] and not items["gloves"]["with_dishes"]
    assert db.query(Tool).count() == before  # nothing is added to a system that does not use the list

    names = ("צלחת", "מפית", "מזלג", "סכין", "כוס", "כף")
    db.add_all([Tool(name=f"{name} {'פשוטה' if name in ('צלחת', 'מפית', 'כוס', 'כף') else 'פשוט'}", category=ToolCategory.PLATES,
                     sub_category=ToolSubCategory.DISPOSABLE, quantity_in_stock=9) for name in names])
    db.add_all([Product(name=name, unit=UnitType.UNIT, quantity_in_stock=1) for name in ("כפפות", "אשפתונים", "מלחיות", "ברכונים")])
    db.commit()
    config = module.link(db.connection(), merged(None), matches)
    db.commit()
    items = {item["key"]: item for item in config["fixed_items"]}
    assert db.get(Tool, items["spare_1"]["tool_id"]).name == "צלחת פשוטה" and items["spare_1"]["unit"] == "חבילה"
    ladle = db.get(Tool, items["soup_ladle"]["tool_id"])
    assert (ladle.name, ladle.quantity_in_stock) == ("מצקת למרק", 0)
    CalculationConfigUpdate(**config)  # the Settings screen may save it
