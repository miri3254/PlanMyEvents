"""Every row of Settings points at a stock product, a tool, a dish or a menu (user 2026-12-28)."""
from copy import deepcopy

import pytest

from app.core.enums import EventStatus, ProductCategory, ToolCategory, ToolSubCategory, UnitType
from app.models.calculation import DishCalculationRule
from app.models.calculation_config import CalculationConfig
from app.models.dessert import DessertConfig
from app.models.dish import DishIngredient
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.models.tool import Tool
from app.schemas.calculation import DessertConfigPayload
from app.schemas.calculation_config import CalculationConfigPayload
from app.services.calculation_config import DEFAULTS, CalculationConfigService
from app.services.dessert_service import DessertService
from app.services.event_documents_service import EventDocumentsService
from app.services.event_service import EventService
from app.services.product_service import ProductService
from app.services.tool_service import ToolService
from app.services.usage_service import UsageService
from app.utils.errors import AppException, ConflictError
from tests.test_calculation_config import _dish, _row, _save, _summary
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse


def _add(db, row):
    db.add(row)
    db.commit()
    return row


def _product(db, name, unit=UnitType.UNIT, **values):
    return _add(db, Product(name=name, unit=unit, **{"quantity_in_stock": 100, **values}))


def _tool(db, name, kind=ToolSubCategory.DISPOSABLE, **values):
    return _add(db, Tool(name=name, category=ToolCategory.SERVING, sub_category=kind, **{"quantity_in_stock": 100, **values}))


def _fixed(config, key):
    return next(item for item in config["fixed_items"] if item["key"] == key)


def _set(key, **values):
    return lambda config: _fixed(config, key).update(values)


def _shopping(db, e, name):
    return next((i for i in EventService(db).get_shopping_list(e.id)["items"] if i["name"] == name), None)


def test_a_new_system_shows_no_links_and_an_old_name_links_by_itself(db):
    config = CalculationConfigService(db).get()
    assert all(not i["product_id"] and not i["tool_id"] for i in config["fixed_items"])
    gloves = _product(db, "כפפות", UnitType.BUNDLE)
    tray = _tool(db, "פלטה", ToolSubCategory.REAL)
    config = CalculationConfigService(db).get()
    assert _fixed(config, "gloves")["product_id"] == gloves.id
    assert _fixed(config, "waiter_event_1")["tool_id"] == tray.id
    # What has no product stays, unlinked.
    assert _fixed(config, "booklets")["name"] == "ברכונים" and _fixed(config, "booklets")["product_id"] is None
    assert len(config["fixed_items"]) == len(DEFAULTS["fixed_items"])


def test_a_payload_saved_before_the_links_keeps_every_row(db):
    old = deepcopy(DEFAULTS)
    for item in old["fixed_items"]:
        for field in ("tool_id", "menu_ids", "dish_ids"):
            item.pop(field)
    db.add(CalculationConfig(payload=old))
    db.commit()
    config = CalculationConfigService(db).get()
    CalculationConfigPayload(**config)  # can be saved again as it is
    assert [i["name"] for i in config["fixed_items"]] == [i["name"] for i in DEFAULTS["fixed_items"]]


def test_a_linked_product_moves_quantity_shopping_and_stock_and_follows_a_new_name(db):
    e = event(db, 80)
    bags = _product(db, "שקיות אשפה", UnitType.BUNDLE, quantity_in_stock=1, price_per_unit=10)
    _save(db, _set("garbage_bags", product_id=bags.id, quantity=3, unit="חבילה"))
    row = _row(_summary(db, e), "שקיות אשפה")
    assert (row.quantity, row.product_id, row.need_to_buy_quantity) == (3, bags.id, 2)
    assert (_shopping(db, e, "שקיות אשפה")["need_to_buy_quantity"], _shopping(db, e, "שקיות אשפה")["estimated_price"]) == (2, 20)
    assert EventService(db)._stock_movements(e)[bags.id] == 3
    bags.name = "שקיות גדולות"
    db.commit()
    assert _fixed(CalculationConfigService(db).get(), "garbage_bags")["name"] == "שקיות גדולות"


def test_packages_of_a_product_that_is_counted_in_units(db):
    e = event(db, 80)
    gloves = _product(db, "כפפות", package_quantity=50)
    row = _row(_summary(db, e), "כפפות")
    assert (row.product_id, row.quantity, row.unit) == (gloves.id, 50, "יחידות")


def test_a_disposable_tool_costs_and_is_deducted_and_a_real_one_is_only_reserved(db):
    e = event(db, 80)
    before = _summary(db, e).disposable_tools_cost
    napkins = _tool(db, "מפית פשוטה", package_quantity=50, price_per_unit=0.1)
    ladle = _tool(db, "מצקת", ToolSubCategory.REAL, quantity_in_stock=0)
    _save(db, lambda c: (_fixed(c, "spare_2").update(tool_id=napkins.id, quantity=2, unit="חבילה"),
                         _fixed(c, "waiter_event_6").update(tool_id=ladle.id)))
    summary = _summary(db, e)
    assert _row(summary, "מפית פשוטה").quantity == 100
    assert summary.disposable_tools_cost - before == pytest.approx(10)
    assert (_row(summary, "מצקת").is_reusable, _row(summary, "מצקת").shortage) == (True, 1)
    movements = EventService(db)._tool_movements(e)
    assert movements[napkins.id] == 100 and ladle.id not in movements


def test_the_documents_show_a_linked_tool_once(db):
    e = event(db, 80)
    tool = _tool(db, "מצקת", ToolSubCategory.REAL)
    _save(db, _set("waiter_event_6", tool_id=tool.id))
    service = EventDocumentsService(db)
    ctx = {"summary": EventService(db).calculations.summarize(e)}
    assert [row[0] for row in service._waiter_tools(e, ctx)[0]].count("מצקת") == 1
    others = service._reqs(ctx, "tool", ("table_setting", "event_tool_set", "serving", "manual"))
    assert all(row["name"] != "מצקת" for row in others)


def test_an_item_only_with_chosen_dishes_or_menus(db):
    e = event(db, 80)
    dish, _ = _dish(db, e, "קציצות")
    menu = _add(db, MenuTemplate(name="תפריט זהב", menu_type="gold", kosher_type="בשרי"))
    _save(db, _set("salt", dish_ids=[dish.id]))
    assert _row(_summary(db, e), "מלח")
    _save(db, _set("salt", dish_ids=[_dish(db, event(db, 10), "אחרת")[0].id]))
    assert not _row(_summary(db, e), "מלח")
    _save(db, _set("salt", menu_ids=[menu.id]))
    assert not _row(_summary(db, e), "מלח")
    e.menu_type = menu.name
    db.commit()
    assert _row(_summary(db, e), "מלח")


def test_what_settings_use_cannot_be_deleted_and_a_dead_link_is_only_unlinked(db):
    gloves, tray = _product(db, "כפפות", UnitType.BUNDLE), _tool(db, "פלטה")
    _save(db, lambda c: (_fixed(c, "gloves").update(product_id=gloves.id), _fixed(c, "waiter_event_1").update(tool_id=tray.id)))
    with pytest.raises(ConflictError, match="פריט קבוע"):
        ProductService(db).delete_product(gloves.id)
    with pytest.raises(ConflictError, match="פריט קבוע"):
        ToolService(db).delete_tool(tray.id)
    gloves.is_deleted = True  # deleted by an older version
    db.commit()
    config = CalculationConfigService(db).get()
    assert (_fixed(config, "gloves")["name"], _fixed(config, "gloves")["product_id"]) == ("כפפות", None)
    assert _row(_summary(db, event(db, 80)), "כפפות").product_id is None  # still listed, takes no stock
    with pytest.raises(AppException, match="כבר לא קיים"):
        _save(db, _set("gloves", product_id=gloves.id))


def test_a_product_or_a_tool_never_both():
    config = deepcopy(DEFAULTS)
    _fixed(config, "gloves").update(product_id=1, tool_id=1)
    with pytest.raises(ValueError, match="למוצר או לכלי"):
        CalculationConfigPayload(**config)


def test_merging_two_tools_moves_the_fixed_item(db):
    old, kept = _tool(db, "מלקחיים"), _tool(db, "מלקחיים מתכת")
    _save(db, _set("tongs", tool_id=old.id))
    ToolService(db).merge_into(old.id, kept.id)
    tongs = _fixed(CalculationConfigService(db).get(), "tongs")
    assert (tongs["tool_id"], tongs["name"]) == (kept.id, "מלקחיים מתכת")


def test_a_garnish_takes_the_product_of_settings_unless_the_dish_has_its_own(db):
    e = event(db, 80)
    dish, _ = _dish(db, e, "סלט")
    pecans, other = _product(db, "פקאן מסוכר", UnitType.KG), _product(db, "פקאן טבעי", UnitType.KG)
    rule = _add(db, DishCalculationRule(dish_id=dish.id, rule_type="workbook", name="פקאן", params={"formula_key": "pecan"}))
    _add(db, DishIngredient(dish_id=dish.id, product_id=pecans.id, quantity=1, unit=UnitType.GRAM))
    _save(db, lambda c: next(g for g in c["garnishes"] if g["key"] == "pecan").update(product_id=pecans.id))
    assert _row(_summary(db, e), "פקאן מסוכר").quantity == pytest.approx(0.6)
    assert EventService(db)._stock_movements(e)[pecans.id] == pytest.approx(0.6)  # not the recipe line as well
    rule.product_id = other.id
    db.commit()
    assert _row(_summary(db, e), "פקאן טבעי") and not _row(_summary(db, e), "פקאן מסוכר")


def test_a_garnish_from_before_learns_its_product_from_the_dishes(db):
    dish, _ = _dish(db, event(db, 80), "סלט")
    lettuce = _product(db, "חסה אייסברג", UnitType.BUNDLE)
    _add(db, DishCalculationRule(dish_id=dish.id, rule_type="workbook", product_id=lettuce.id, params={"formula_key": "fresh_iceberg"}))
    row = next(g for g in CalculationConfigService(db).get()["garnishes"] if g["key"] == "fresh_iceberg")
    assert (row["name"], row["product_id"]) == ("אייסברג", lettuce.id)


def test_a_dessert_is_its_product(db):
    mousse = _product(db, "מוס אישי", price_per_unit=4)
    db.add(DessertConfig(payload={"per_guest": 1, "pricing_mode": "included", "price": 0, "items": [
        {"id": 1, "name": "מוס", "product_id": mousse.id, "units_per_guest": None, "client_price": 0, "is_default": True},
        {"id": 2, "name": "עוגה", "product_id": None, "units_per_guest": None, "client_price": 0, "is_default": True}]}))
    db.commit()
    config = DessertService(db).get_config()
    assert [(i["name"], i["product_id"]) for i in config["items"]] == [("מוס אישי", mousse.id), ("עוגה", None)]
    cake = _product(db, "עוגה")
    config = DessertService(db).get_config()
    assert config["items"][1]["product_id"] == cake.id
    config["items"][1]["product_id"] = mousse.id
    config.pop("percent_of"), config.pop("next_id", None)
    with pytest.raises(AppException, match="פעמיים"):
        EventService(db).save_dessert_config(DessertConfigPayload(**{k: config[k] for k in ("per_guest", "pricing_mode", "price", "items", "sets")}))


def test_an_approved_event_keeps_its_items(db):
    e = event(db, 80)
    bags = _product(db, "אשפתונים", UnitType.BUNDLE)
    _save(db, _set("garbage_bags", unit="חבילה"))
    EventService(db).change_status(e.id, EventStatus.APPROVED.value)
    _save(db, _set("garbage_bags", quantity=9, unit="חבילה"))
    db.refresh(e)
    assert _row(EventService(db).calculations.summarize(e), "אשפתונים").quantity == 1
    assert e.stock_plan["products"][str(bags.id)] == 1


def test_the_product_of_the_rolls_row_cannot_be_deleted(db):
    product = Product(name="לחמניה מקושרת", unit=UnitType.UNIT, category=ProductCategory.DRY, quantity_in_stock=0)
    db.add(product)
    db.flush()
    config = CalculationConfigService(db).get()
    config["rolls"]["product_id"] = product.id
    CalculationConfigService(db).save(config)
    assert UsageService(db).product(product.id) == ["שורה בהגדרות (לחמניות)"]
