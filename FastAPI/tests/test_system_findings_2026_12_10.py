"""Fixes from the 2026-12-10 system test (user list: 1-7, 10, 12, 14-24, 28, 29, 32, 35-37, 40)."""
from datetime import datetime, timedelta

import pytest

from tests.test_deep_crud_flows import (  # noqa: F401 - shared isolated client
    assert_ok, client, create_dish, create_event, create_product, create_tool,
)
from app.core.enums import ProductCategory, UnitType


def _ingredient(product_id, qty, unit=UnitType.KG.value):
    return {"product_id": product_id, "quantity": qty, "unit": unit}


def test_invalid_enum_is_rejected(client):
    p = create_product(client, name="enum-ing")
    bad_ing = client.post("/api/dishes", json={"name": "bad-unit-dish", "ingredients": [_ingredient(p["id"], 1, "קילוגרם")]})
    assert bad_ing.status_code == 422
    bad = client.post("/api/products", json={"name": "bad-enum", "category": "לא קיים", "unit": UnitType.KG.value})
    assert bad.status_code == 422
    bad_tool = client.post("/api/tools", json={"name": "bad-tool", "category": "xx", "sub_category": "אמיתי"})
    assert bad_tool.status_code == 422


def test_dish_cost_from_backend_and_follows_product_price(client):
    product = create_product(client, name="cost-flour", unit=UnitType.KG.value, price_per_unit=0, estimated_price=20, package_quantity=2)
    dish = create_dish(client, name="cost-dish", serving_size=4, base_price=0, ingredients=[_ingredient(product["id"], 2)])
    # 2 kg × (20 / 2) = 20 per dish unit, ÷ 4 guests = 5 per guest
    assert dish["base_price"] == pytest.approx(5)
    assert_ok(client.put(f"/api/products/{product['id']}", json={"price_per_unit": 30}), 200)
    again = assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)
    assert again["base_price"] == pytest.approx(15)


def test_put_dish_replaces_ingredients(client):
    a = create_product(client, name="ing-a")
    b = create_product(client, name="ing-b")
    dish = create_dish(client, name="replace-ing", ingredients=[_ingredient(a["id"], 1)])
    updated = assert_ok(client.put(f"/api/dishes/{dish['id']}", json={"ingredients": [_ingredient(b["id"], 3)]}), 200)
    assert [i["product_id"] for i in updated["ingredients"]] == [b["id"]]


def test_menu_profile_is_saved(client):
    menu = assert_ok(client.post("/api/menus", json={
        "name": "profile-menu", "base_price_per_guest": 100, "tablecloth_profile": "shabbat",
        "real_dishes_extra_per_guest": 7,
    }), 200, 201)
    assert menu["tablecloth_profile"] == "shabbat"
    assert menu["real_dishes_extra_per_guest"] == 7
    bad = client.post("/api/menus", json={"name": "bad-profile", "tablecloth_profile": "nope"})
    assert bad.status_code == 422


def test_server_computes_dish_quantity_and_warns_without_serving_size(client):
    e = create_event(client, name="qty-event", guest_count=50)
    dish = create_dish(client, name="qty-dish", serving_size=8)
    out = assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": dish["id"]}), 200, 201)
    row = next(d for d in out["dishes"] if d["dish_id"] == dish["id"])
    assert row["quantity"] == 7  # ceil(50 / 8)
    nosize = create_dish(client, name="no-size", serving_size=None)
    out = assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": nosize["id"]}), 200, 201)
    assert any("no-size" in w for w in out["warnings"])


def test_stock_timing_settings_round_trip(client):
    saved = assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "before", "hours": 5}), 200)
    assert saved["mode"] == "before" and saved["hours"] == 5
    assert client.put("/api/app-settings/stock-deduction", json={"mode": "xx", "hours": 1}).status_code == 422
    assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "next_day", "hours": 0}), 200)


def test_stock_plan_frozen_restore_and_deduct_again(client):
    product = create_product(client, name="plan-rice", quantity_in_stock=100, unit=UnitType.KG.value)
    dish = create_dish(client, name="plan-dish", serving_size=10, ingredients=[_ingredient(product["id"], 1)])
    future = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT20:00:00")
    e = create_event(client, name="plan-event", guest_count=20, date=future, event_time="20:00")
    assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": dish["id"]}), 200, 201)

    check = assert_ok(client.get(f"/api/events/{e['id']}/approval-check"), 200)
    assert "timing_messages" in check and not check["timing_messages"]

    assert_ok(client.patch(f"/api/events/{e['id']}/status", json={"status": "מאושר"}), 200)
    # Recipe edited after approval: completing still takes the frozen 2 kg (2 units × 1 kg).
    assert_ok(client.put(f"/api/dishes/{dish['id']}", json={"ingredients": [_ingredient(product["id"], 5)]}), 200)
    assert_ok(client.patch(f"/api/events/{e['id']}/status", json={"status": "הסתיים"}), 200)
    assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"] == pytest.approx(98)
    assert client.post(f"/api/events/{e['id']}/deduct-stock").status_code == 400

    assert_ok(client.post(f"/api/events/{e['id']}/restore-stock"), 200)
    assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"] == pytest.approx(100)
    # "הורד מלאי" after a restore uses the recipe as it is now (5 kg × 2).
    assert_ok(client.post(f"/api/events/{e['id']}/deduct-stock"), 200)
    assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"] == pytest.approx(90)


def test_before_timing_takes_stock_early_and_returns_it_on_cancel(client):
    product = create_product(client, name="early-oil", quantity_in_stock=10, unit=UnitType.KG.value)
    dish = create_dish(client, name="early-dish", serving_size=10, ingredients=[_ingredient(product["id"], 1)])
    soon = datetime.now() + timedelta(hours=2)
    e = create_event(client, name="early-event", guest_count=10, date=soon.strftime("%Y-%m-%dT%H:%M:00"), event_time=soon.strftime("%H:%M"))
    assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": dish["id"]}), 200, 201)
    assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "before", "hours": 5}), 200)
    try:
        assert_ok(client.patch(f"/api/events/{e['id']}/status", json={"status": "מאושר"}), 200)
        approved = assert_ok(client.get(f"/api/events/{e['id']}"), 200)  # reading events applies the rule
        assert approved["status"] == "מאושר" and approved["stock_deducted_at"]
        assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"] == pytest.approx(9)
        cancelled = assert_ok(client.patch(f"/api/events/{e['id']}/status", json={"status": "בוטל"}), 200)
        assert cancelled["stock_deducted_at"] is None
        assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"] == pytest.approx(10)
    finally:
        assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "next_day", "hours": 0}), 200)


def test_rolls_toggle_desserts_off_and_settings_echo(client):
    tool = create_tool(client, name="paper-cloth", sub_category="חד פעמי", price_per_unit=3)
    e = create_event(client, name="toggle-event", guest_count=40)
    summary = assert_ok(client.put(f"/api/events/{e['id']}/calculations/settings", json={
        "rolls_enabled": False, "tablecloth_tool_id": tool["id"],
        "roll_splits": None,
    }), 200)
    assert summary["settings"]["tablecloth_tool_id"] == tool["id"]
    assert not any(r["source_type"] == "rolls" for r in summary["product_requirements"])
    assert not any(r["source_type"] == "dessert" for r in summary["product_requirements"])
    cloths = [r for r in summary["tool_requirements"] if r["source_type"] == "tablecloths" and r["tool_id"] == tool["id"]]
    assert cloths and all(not r["is_reusable"] for r in cloths)
    assert summary["disposable_tools_cost"] > 0


def test_dishware_type_normalised_and_date_follows_time(client):
    e = create_event(client, name="dishware-event", dishware_type="disposable", date="2026-12-20T00:00:00", event_time="18:30")
    assert e["dishware_type"] == "חד פעמי"
    assert e["date"].startswith("2026-12-20T18:30")


def test_dashboard_counts_only_completed_income(client):
    dash = assert_ok(client.get("/api/dashboard/profitability"), 200)
    assert "forecast_revenue" in dash
    assert all(ev["status"] == "הסתיים" for ev in dash["events_profitability"])
