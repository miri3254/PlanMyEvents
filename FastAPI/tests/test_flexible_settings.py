"""Every number of Settings really changes a calculation, and the table setting is chosen on three levels
(user 2026-12-28)."""
import json
import sqlite3
from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from app.models.calculation import DishCalculationRule, DishServingSet, DishServingSetItem
from app.schemas.calculation_config import CalculationConfigPayload
from app.models.calculation_config import CalculationConfig
from app.services.backup_service import daily_backup
from app.services.calculation_config import DEFAULTS, SWEET_NAME_HINTS, CalculationConfigService, merged, rounded, row_tables
from app.services.dashboard_service import DashboardService
from app.services.event_calculation_service import EventCalculationService
from app.services.event_documents_service import EventDocumentsService
from app.services.event_service import EventService
from app.schemas.calculation import EventCalculationSettingsUpdate
from app.models.menu import MenuCategory, MenuTemplate
from tests.test_calculation_config import _dish, _row, _save, _summary
from tests.test_deep_crud_flows import assert_ok, client, create_dish, create_event, create_tool, ensure_menu  # noqa: F401
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse

GUESTS = 997  # large and prime, so a changed number is not hidden by the rounding


@pytest.fixture
def world(db):
    """One event of every kind, with a dish for every rule of Settings."""
    events = {}
    for name, profile, tray, real in (("regular", "regular", False, False), ("real", "regular", False, True),
                                      ("sweet", "sweet", False, False), ("sweet_full", "sweet", False, False), ("sweet_real", "sweet", False, True), ("split_real", "shabbat", False, True),
                                      ("shabbat", "shabbat", False, False), ("shabbat_real", "shabbat", False, True),
                                      ("split", "shabbat", False, False), ("tray", "regular", True, False),
                                      ("rules", "regular", False, False)):
        menu = MenuTemplate(name=f"תפריט {name}", menu_type=name, tablecloth_profile=profile, is_tray_menu=tray, setting_surcharge=True, kosher_type="בשרי")
        db.add(menu)
        db.flush()
        category = MenuCategory(template_id=menu.id, name="all", name_hebrew="הכול")
        db.add(category)
        e = event(db, GUESTS, name)
        e.is_real_dishes, e.is_morning_split = real, name.startswith("split")
        db.commit()
        EventService(db).calculations.update_settings(e.id, EventCalculationSettingsUpdate(
            credit_card_enabled=True, credit_card_amount=100_000, full_setting=name == "sweet_full"))
        events[name] = e
        if name == "rules":
            dish, _ = _dish(db, e, f"צלי עם צולנט ומרק {name}", category)
            for row in DEFAULTS["garnishes"]:
                db.add(DishCalculationRule(dish_id=dish.id, rule_type="workbook", name=row["name"], params={"formula_key": row["key"]}))
            for row in DEFAULTS["meat"]:
                db.add(DishCalculationRule(dish_id=dish.id, rule_type="meat", name=row["name"], params={"formula": row["key"]}))
        if name == "regular":
            _dish(db, e, "מרק עגבניות", category)
            _dish(db, e, "שניצל", category)
        if name == "sweet":
            for words in SWEET_NAME_HINTS.values():
                _dish(db, e, words.split(",")[0], category)
        if name == "tray":
            _dish(db, e, "בורקס", category)
    db.commit()
    return events


def _results(db, events, config) -> dict:
    """The numbers only: a changed text of a formula proves nothing."""
    calc = EventCalculationService(db)
    calc._live_config = config
    result = {}
    for name, e in events.items():
        s = calc.summarize(e)
        result[name] = (
            [(r.source_type, r.name, r.quantity) for r in s.product_requirements + s.tool_requirements],
            [(r.name, r.quantity) for r in s.fixed_items], [c.amount for c in s.charge_requirements],
            s.waiter_count, s.table_count, calc.setting_charge(e))
    return result


def _numbers(node, path=()):
    if isinstance(node, bool) or node is None or isinstance(node, str):
        return
    if isinstance(node, (int, float)):
        yield path
        return
    for key, value in node.items() if isinstance(node, dict) else enumerate(node):
        yield from _numbers(value, (*path, key))


# Numbers that are not part of the event's quantities; each has its own test below or in test_calculation_config.
ELSEWHERE = {("fees", "max_installments"), ("fees", "vat_percent"), ("shopping", "reserve_percent"), ("events", "guest_change_days")}


def _base() -> dict:
    """The defaults, without what hides a number: a price of 0, and items that go once to the whole event."""
    config = deepcopy(DEFAULTS)
    config["setting_prices"]["regular"]["price"] = 10
    for item in config["fixed_items"]:
        if item["basis"] == "event":
            item.update(basis="guest", per=10)
    return config


def test_every_number_of_settings_changes_a_result(db, world):
    base = _base()
    base["sweet_dishes"] = CalculationConfigService(db).get()["sweet_dishes"]
    before, dead, checked = _results(db, world, base), [], 0
    for path in _numbers(base):
        if path[0] == "general" or "dish_ids" in path or path in ELSEWHERE:
            continue
        config = deepcopy(base)
        node = config
        for key in path[:-1]:
            node = node[key]
        old = node[path[-1]]
        node[path[-1]] = 0.3 if path[-1] in ("sweet_share", "audience_fraction") else old * 3 if old else 5
        CalculationConfigPayload(**config)  # the Settings screen may save it
        checked += 1
        light = [name for name in world if name != "rules"]
        only = {"garnishes": ("rules",), "meat": ("rules",), "sweet_dishes": ("sweet",),
                "fixed_items": ("regular", "sweet"), "drinks": ("regular", "sweet", "shabbat", "split")}.get(path[0], light)
        after = _results(db, {name: world[name] for name in only}, config)
        if all(after[name] == before[name] for name in only):
            dead.append((path, old))
    assert dead == []
    assert checked > 150


def test_every_rounding_changes_a_result(db, world):
    base = CalculationConfigService(db).view()["defaults"]
    before = _results(db, world, base)
    for key, how in DEFAULTS["rounding"].items():
        config = deepcopy(base)
        config["rounding"][key] = "up" if how == "none" else "down"
        CalculationConfigPayload(**config)
        assert _results(db, world, config) != before, key
    for drink in range(len(DEFAULTS["drinks"]["items"])):
        config = deepcopy(base)
        item = config["drinks"]["items"][drink]
        item["round"] = "down" if item["round"] == "up" else "up"
        assert _results(db, world, config) != before, item["name"]


def test_rounding_words():
    assert [rounded(2.5, how) for how in ("up", "down", "nearest", "none")] == [3, 2, 3, 2.5]
    assert rounded(2.4, "nearest") == 2 and rounded(3, "up") == 3


def test_at_least_one_group_of_waiters(db):
    e = event(db, 30)
    _save(db, lambda c: c["rounding"].update(waiters="down"))
    assert _summary(db, e).waiter_count == 2


def test_meat_saved_before_it_became_a_list_is_kept():
    rows = {row["key"]: row for row in merged({"meat": {"cholent_beef": 15, "main_beef": 6, "roulade": 9, "chicken_breast": 6}})["meat"]}
    assert (rows["cholent_beef"]["portions_per_unit"], rows["roulade"]["portions_per_unit"], rows["chicken_breast"]["unit"]) == (15, 9, "חצאי חזות")
    assert DEFAULTS["meat"][0]["portions_per_unit"] == 20


def test_a_meat_kind_can_be_added_and_a_deleted_one_is_not_guessed(db):
    e = event(db, 100)
    dish, _ = _dish(db, e, "אסאדו")
    db.add(DishCalculationRule(dish_id=dish.id, rule_type="meat", name="אסאדו", params={"formula": "added1"}))
    db.commit()
    s = _summary(db, e)
    assert _row(s, "אסאדו") is None and any("נמחק מההגדרות" in w for w in s.warnings)
    _save(db, lambda c: c["meat"].append({"name": "אסאדו", "portions_per_unit": 4, "unit": 'ק"ג'}))
    assert _row(_summary(db, e), "אסאדו").quantity == 25


def test_waiter_sheet_takes_the_serving_from_the_dish_only(db):
    """User 2026-12-28: vessels and assembly text are kept on the dish, not in a list of Settings."""
    assert not {"serving_guide", "assembly_texts"} & set(DEFAULTS)
    # A configuration that was saved with the old lists still loads, and can be saved again.
    db.add(CalculationConfig(payload={**DEFAULTS, "serving_guide": [{"keywords": "כרוב", "central": "קערה"}], "assembly_texts": []}))
    db.commit()
    assert "serving_guide" not in _save(db, lambda c: c["serving_texts"].update(central_rule="כלי אחד לשני שולחנות"))["config"]
    e = event(db, 40)
    dish, _ = _dish(db, e, "סלט כרוב")
    dish.serving_description = "לערבב היטב"
    db.commit()
    service = EventDocumentsService(db)
    row = next(r for rows in service.dishes(e, service._context(e)).values() for r in rows)
    assert (row["vessels"], row["cutlery"], row["instructions"]) == ("", "", "לערבב היטב")  # nothing guessed from the name
    kit = DishServingSet(dish_id=dish.id, name="מרכזי", serving_mode="central", dishware_type="disposable", is_default=True)
    kit.items = [DishServingSetItem(name="קערה גלאס", quantity=1), DishServingSetItem(name="כף יפה", quantity=1)]
    db.add(kit)
    db.commit()
    row = next(r for rows in service.dishes(e, service._context(e)).values() for r in rows)
    assert "קערה גלאס" in row["vessels"] and "כף יפה" in row["cutlery"]
    assert service.serving_instructions(e).getvalue().startswith(b"%PDF")


def test_home_screen_and_backups(db, tmp_path):
    today = datetime.now()
    near, far = event(db, 50), event(db, 60)
    near.date, far.date = today + timedelta(days=10), today + timedelta(days=100)
    db.commit()
    dashboard = DashboardService(db)
    assert [e["id"] for e in dashboard.get_upcoming_events()] == [near.id]
    config = _save(db, lambda c: c["general"].update(trend_months=3, upcoming_days=200, backups_kept=2))["config"]
    assert [e["id"] for e in dashboard.get_upcoming_events()] == [near.id, far.id]
    assert len(dashboard.get_revenue_chart_data()["labels"]) == 3 and len(dashboard.get_revenue_chart_data(5)["labels"]) == 5

    source = tmp_path / "planmyevents.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE calculation_config (id INTEGER, payload TEXT)")
        connection.execute("INSERT INTO calculation_config VALUES (1, ?)", (json.dumps(config),))
    for day in range(1, 6):
        daily_backup(f"sqlite:///{source}", datetime(2026, 1, day))
    assert len(list((tmp_path / "backups").glob("auto_*.db"))) == 2


# ── the table setting: Settings by kind of menu → the menu → the event ──
def _setting(client, event_id):
    summary = assert_ok(client.get(f"/api/events/{event_id}/calculations/summary"), 200)
    rows = {r["name"]: r["quantity"] for r in summary["tool_requirements"] if r["source_type"] == "table_setting"}
    return rows, summary["table_setting"], summary["warnings"]


def test_table_setting_by_kind_of_menu_then_menu_then_event(client):
    tools = {key: create_tool(client, name=f"fs-{key}") for key in ("base", "sweet", "menu", "own")}
    tools["real"] = create_tool(client, name="fs-real", sub_category="אמיתי")
    new = lambda name, key, group="disposable": assert_ok(client.post("/api/table-settings", json={  # noqa: E731
        "name": name, "group": group, "items": [{"tool_id": tools[key]["id"], "quantity": 1}]}), 201)
    ensure_menu(client, "fs-sweet")
    menu = assert_ok(client.get("/api/menus/by-type/fs-sweet"), 200)
    assert_ok(client.put(f"/api/menus/{menu['id']}", json={"tablecloth_profile": "sweet"}), 200)
    e = create_event(client, name="fs-event", menu_type="fs-sweet", guest_count=20, is_real_dishes=False)
    first, second, of_menu = new("fs מתוק", "base"), new("fs מתוק 2", "sweet"), new("fs תפריט", "menu")

    for kind in (first, second):  # one default for each kind of menu
        assert_ok(client.put(f"/api/table-settings/{kind['id']}", json={"default_profiles": ["sweet"]}), 200)
    by_id = {k["id"]: k for k in assert_ok(client.get("/api/table-settings"), 200)}
    assert (by_id[first["id"]]["default_profiles"], by_id[second["id"]]["default_profiles"]) == ([], ["sweet"])
    rows, setting, _ = _setting(client, e["id"])
    assert rows == {"fs-sweet": 10} and setting["source"] == "profile" and setting["name"] == "fs מתוק 2"  # 10 set places

    assert_ok(client.put(f"/api/menus/{menu['id']}", json={"disposable_setting_id": of_menu["id"]}), 200)
    assert _setting(client, e["id"])[0] == {"fs-menu": 10} and _setting(client, e["id"])[1]["source"] == "menu"

    save = lambda own: client.put(f"/api/events/{e['id']}/calculations/settings", json={"table_setting": own})  # noqa: E731
    assert_ok(save({"group": "disposable", "kind_id": first["id"]}), 200)
    assert _setting(client, e["id"])[0] == {"fs-base": 10}
    assert_ok(save({"group": "disposable", "items": [{"tool_id": tools["own"]["id"], "quantity": 3}]}), 200)
    rows, setting, _ = _setting(client, e["id"])
    assert rows == {"fs-own": 30} and (setting["source"], setting["edited"], setting["menu_name"]) == ("event", True, "fs תפריט")
    assert client.delete(f"/api/tools/{tools['own']['id']}").status_code == 409
    assert save({"group": "real", "kind_id": first["id"]}).status_code == 404

    # The event moves to real dishes: its own disposable set does not fit any more, and the screen says so.
    assert_ok(client.put(f"/api/events/{e['id']}", json={"is_real_dishes": True, "dishware_type": "כלים אמיתיים"}), 200)
    rows, _, warnings = _setting(client, e["id"])
    assert "fs-own" not in rows and any("סוג הכלים באירוע השתנה" in w for w in warnings)
    assert_ok(client.put(f"/api/events/{e['id']}", json={"is_real_dishes": False, "dishware_type": "חד פעמי"}), 200)

    assert client.get(f"/api/events/{e['id']}/documents/waiter").status_code == 200
    assert_ok(save(None), 200)
    assert _setting(client, e["id"])[0] == {"fs-menu": 10}
    assert_ok(client.put(f"/api/table-settings/{second['id']}", json={"default_profiles": []}), 200)


def test_shabbat_default_also_covers_the_split_shabbat():
    from app.services.table_setting_rules import default_profile
    assert [default_profile(p) for p in ("shabbat_split", "shabbat", "sweet", "regular", None)] == ["shabbat", "shabbat", "sweet", None, None]


def test_a_row_added_in_settings_gets_a_table_setting_of_its_own(client):
    url = "/api/app-settings/calculations"
    before = assert_ok(client.get(url), 200)["config"]
    tools = {key: create_tool(client, name=f"row-{key}") for key in ("shabbat", "holiday", "split")}
    sets = {key: assert_ok(client.post("/api/table-settings", json={
        "name": f"row {key}", "group": "disposable", "items": [{"tool_id": tool["id"], "quantity": 1}]}), 201) for key, tool in tools.items()}
    choose = lambda key, rows: client.put(f"/api/table-settings/{sets[key]['id']}", json={"default_profiles": rows})  # noqa: E731
    assert choose("holiday", ["row_holiday"]).status_code == 422  # not saved in Settings yet

    config = deepcopy(before)
    config["menu_rows"].append({"key": "row_holiday", "name": "חג", "kind": "shabbat", "split_to": "shabbat_split"})
    for table in row_tables(config):
        table["row_holiday"] = deepcopy(table["shabbat"])
    ensure_menu(client, "row-menu")
    menu_id = assert_ok(client.get("/api/menus/by-type/row-menu"), 200)["id"]
    assert_ok(client.put(url, json={**config, "menu_links": {menu_id: "row_holiday"}}), 200)
    e = create_event(client, name="row-event", menu_type="row-menu", guest_count=20, is_real_dishes=False)
    name = lambda: _setting(client, e["id"])[1]["name"]  # noqa: E731

    assert_ok(choose("shabbat", ["shabbat"]), 200)
    assert name() == "row shabbat"  # no choice of its own: the set of its kind
    assert_ok(choose("holiday", ["row_holiday"]), 200)
    assert _setting(client, e["id"])[0] == {"row-holiday": 20}
    assert_ok(client.put(f"/api/events/{e['id']}", json={"is_morning_split": True}), 200)
    assert name() == "row holiday"  # the split meal keeps the set of its menu
    assert_ok(choose("split", ["shabbat_split"]), 200)
    assert name() == "row split"
    assert_ok(client.put(f"/api/events/{e['id']}", json={"is_morning_split": False}), 200)

    assert_ok(client.put(url, json={**before, "menu_links": {}}), 200)  # the row is deleted
    by_name = {k["name"]: k for k in assert_ok(client.get("/api/table-settings"), 200)}
    assert by_name["row holiday"]["default_profiles"] == [] and name() == by_name[name()]["name"] != "row holiday"
    for key in ("shabbat", "split"):
        assert_ok(choose(key, []), 200)


def test_dish_types_are_a_list_in_settings(client):
    types = lambda: assert_ok(client.get("/api/serving-templates/dish-types"), 200)  # noqa: E731
    assert_ok(client.post("/api/lookup/dish_types", json={"value": "מרקים"}), 201)
    assert types()[-1] == "מרקים"
    dish = create_dish(client, name="fs-soup", dish_type="מרקים")
    assert client.put(f"/api/dishes/{dish['id']}", json={"dish_type": "לא קיים"}).status_code == 422
    index = len(types()) - 1
    assert_ok(client.put(f"/api/lookup/dish_types/{index}", json={"value": "מרק ונזיד"}), 200)
    assert assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["dish_type"] == "מרק ונזיד"
    assert client.delete(f"/api/lookup/dish_types/{index}").status_code == 409
    assert_ok(client.put(f"/api/dishes/{dish['id']}", json={"dish_type": None}), 200)
    assert_ok(client.delete(f"/api/lookup/dish_types/{index}"), 200)
    assert "מרק ונזיד" not in types()
