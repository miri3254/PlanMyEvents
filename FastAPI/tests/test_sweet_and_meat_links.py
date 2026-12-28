"""Settings → שולחן מתוק and בשר (user 2026-12-28): the lists are linked to the dishes themselves, and each
number really reaches the event."""
import json
import sqlite3

import pytest

from app.core.enums import EventStatus, ProductCategory, UnitType
from app.db import upgrade
from app.models.calculation import DishCalculationRule, EventCalculationSnapshot
from app.models.dish import Dish
from app.models.menu import DishMenuMapping
from app.models.product import Product
from app.services.calculation_config import DEFAULTS, LEGACY, CalculationConfigService, per_guest, sweet_row
from app.services.event_service import EventService
from tests.test_calculation_config import _dish, _menu, _row, _save, _summary
from tests.test_deep_crud_flows import assert_ok, client  # noqa: F401
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse
from tests.test_report_items_2026_12_27 import OLD, _new_file


def _rows(config):
    return {row["key"]: row for row in config["sweet_dishes"]}


def test_the_name_of_a_dish_does_not_matter_after_it_is_linked(db):
    e = event(db, 120, "שולחן מתוק")
    dish, _ = _dish(db, e, "בלינצ'ס פילו")  # fits two rows: the first one takes it, and only that one
    assert [key for key, row in _rows(CalculationConfigService(db).get()).items() if dish.id in row["dish_ids"]] == ["blintz"]
    dish.name = "מאפה הבית"
    db.commit()
    assert _row(_summary(db, e), "מאפה הבית").quantity == 80

    def move(config):
        rows = _rows(config)
        rows["blintz"]["dish_ids"].remove(dish.id)
        rows["cigars"]["dish_ids"].append(dish.id)
    _save(db, move)
    assert _row(_summary(db, e), "מאפה הבית").quantity == 60
    _save(db, lambda config: _rows(config)["cigars"]["dish_ids"].clear())
    assert _row(_summary(db, e), "מאפה הבית") is None  # no row: the usual quantity of the dish


def test_zero_is_typed_in_the_event_and_typing_wins(db):
    e = event(db, 120, "שולחן מתוק")
    pie, _ = _dish(db, e, "פשטידת בצל")
    kugel, _ = _dish(db, e, "קוגל איטריות")
    assert _row(_summary(db, e), "פשטידת בצל").quantity == 0
    s = _summary(db, e, dish_order_quantities={str(pie.id): 25, str(kugel.id): 7})
    assert _row(s, "פשטידת בצל").quantity == 25 and _row(s, "קוגל איטריות").quantity == 7


def test_one_dish_in_two_rows_is_refused(db):
    with pytest.raises(ValueError, match="אותה מנה נבחרה בשתי שורות"):
        _save(db, lambda config: [row["dish_ids"].append(5) for row in config["sweet_dishes"][:2]])


@pytest.mark.parametrize("guests_per_unit", [1.5, 2, 3, 7, 11, 13, 49])
def test_the_menu_amount_is_exact(db, guests_per_unit):
    """The menu screen writes "one for every 11 guests" as 1/11, which must not add a unit when rounding up."""
    _, category = _menu(db, "sweet")
    e = event(db, int(guests_per_unit * 10), "בדיקה")
    dish, _ = _dish(db, e, "סיגרים", category)
    db.add(DishMenuMapping(dish_id=dish.id, category_id=category.id, units_per_guest=1 / guests_per_unit))
    db.commit()
    row = _row(_summary(db, e), "סיגרים")
    assert row.quantity == 10 and row.formula_label.startswith(f"סועדים / {guests_per_unit:g}")


def test_typed_amounts_stay_as_typed():
    assert [float(per_guest(v)) for v in (0, None, 1.5, 0.3333, 0.12345)] == [0, 0, 1.5, 0.3333, 0.12345]


def test_an_event_approved_with_words_keeps_them(db):
    e = event(db, 120, "שולחן מתוק")
    dish, _ = _dish(db, e, "סיגרים")
    assert sweet_row(LEGACY, dish)["key"] == "cigars"
    e.status = EventStatus.APPROVED
    db.add(EventCalculationSnapshot(event_id=e.id, calculation_type="config", payload={**DEFAULTS, "sweet_dishes": [
        {"key": "cigars", "name": "סיגרים", "keywords": "סיגר", "portions_per_unit": 4}]}))
    db.commit()
    calc = EventService(db).calculations
    assert sweet_row(calc.config(e), dish)["portions_per_unit"] == 4


def test_settings_screen(client):  # noqa: F811
    def config():
        return assert_ok(client.get("/api/app-settings/calculations"), 200)

    ids = {name: assert_ok(client.post("/api/dishes", json={"name": name, "kosher_type": "פרווה"}), 201)["id"]
           for name in ("סיגרים של בדיקה", "עוגיות של בדיקה")}
    assert ids["סיגרים של בדיקה"] in _rows(config()["config"])["cigars"]["dish_ids"]
    assert ids["סיגרים של בדיקה"] in _rows(config()["defaults"])["cigars"]["dish_ids"]  # "original numbers" keep the links
    usage = assert_ok(client.get("/api/app-settings/calculations/usage"), 200)
    assert set(ids.values()) <= {dish["id"] for dish in usage["dishes"]}

    payload = config()["config"]
    payload["sweet_dishes"] = [row for row in payload["sweet_dishes"] if row["key"] != "cigars"]
    payload["sweet_dishes"].append({"key": "", "name": "מתוקים", "dish_ids": list(ids.values()), "portions_per_unit": 5})
    saved = assert_ok(client.put("/api/app-settings/calculations", json=payload), 200)
    # The original row that comes back takes its dish from the row that goes away.
    assert ids["סיגרים של בדיקה"] in _rows(saved["defaults"])["cigars"]["dish_ids"]

    assert_ok(client.delete(f"/api/dishes/{ids['עוגיות של בדיקה']}"), 200)
    row = next(row for row in config()["config"]["sweet_dishes"] if row["name"] == "מתוקים")
    assert row["dish_ids"] == [ids["סיגרים של בדיקה"]]
    after = assert_ok(client.delete("/api/app-settings/calculations"), 200)["config"]
    assert ids["סיגרים של בדיקה"] in _rows(after)["cigars"]["dish_ids"]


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
    assert _row(s, "חזה").product_id is None and any("לא ניתן להמיר" in w for w in s.warnings)


@pytest.mark.parametrize("saved", [True, False])
def test_the_upgrade_links_every_dish_to_the_row_its_name_matched(tmp_path, saved):
    path = _new_file(tmp_path / "old.db", OLD)
    names = {1: "בלינצ'ס גבינה", 2: "קוגל אטריות", 3: 'תפו"א פיקנטי', 4: "סלט חסה", 5: "סיגרי פילו", 6: "מאפה מיוחד"}
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM dishes")
    for dish_id, name in names.items():
        conn.execute("INSERT INTO dishes (id, name, kosher_type, is_active, is_deleted, created_at, updated_at) "
                     "VALUES (?, ?, 'PARVE', 1, 0, '2026-01-01', '2026-01-01')", (dish_id, name))
    if saved:
        conn.execute("CREATE TABLE IF NOT EXISTS calculation_config (id INTEGER PRIMARY KEY, created_at DATETIME, updated_at DATETIME, "
                     "is_deleted BOOLEAN, deleted_at DATETIME, payload JSON)")
        rows = [{"key": "added1", "name": "מיוחד", "keywords": "מיוחד", "portions_per_unit": 9}, *LEGACY["sweet_dishes"]]
        conn.execute("INSERT INTO calculation_config (id, created_at, updated_at, is_deleted, payload) VALUES (1, '2026-01-01', '2026-01-01', 0, ?)",
                     (json.dumps({"tables": {"guests_per_table": 12, "sweet_share": 0.5}, "sweet_dishes": rows}),))
    conn.commit()
    conn.close()
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem is None
    conn = sqlite3.connect(path)
    (payload,), = conn.execute("SELECT payload FROM calculation_config").fetchall()
    conn.close()
    payload = json.loads(payload)
    linked = {row["key"]: row["dish_ids"] for row in payload["sweet_dishes"] if row["dish_ids"]}
    expected = {"blintz": [1], "noodle_kugel": [2], "cholent": [3], "cigars": [5]}
    assert linked == ({"added1": [6], **expected} if saved else expected)
    assert all("keywords" not in row for row in payload["sweet_dishes"])
    if saved:
        assert payload["tables"]["guests_per_table"] == 12
