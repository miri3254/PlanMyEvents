"""Editable product categories, their headings in the one shopping list, and the spare percent (user 2026-12-27)."""
import sqlite3

from tests.test_retest_findings_2026_12_26 import client, event_with_stock  # noqa: F401
from app.db import upgrade
from tests.test_deep_crud_flows import create_product
from tests.test_report_items_2026_12_27 import _new_file


def categories(client) -> list[str]:
    return client.get("/api/lookup").json()["product_categories"]


def test_client_categories_are_there_and_editable(client):
    names = categories(client)
    assert {"דגים", "בשרים", "מאפים קנויים", "לחמניות", "פיצוחים", "מוצרי מקרר", "חומרי ניקוי", 'חד"פ לאירועים',
            'חד"פ לאריזה', 'חד"פ למגשים', "מוצרי פרסום"} <= set(names)
    assert client.post("/api/lookup/product_categories", json={"value": "גבינות"}).status_code == 201
    product = create_product(client, name="צפתית", category="גבינות")
    index = categories(client).index("גבינות")
    assert client.delete(f"/api/lookup/product_categories/{index}").status_code == 409
    assert client.put(f"/api/lookup/product_categories/{index}", json={"value": "גבינות קשות"}).status_code == 200
    assert client.get(f"/api/products/{product['id']}").json()["category"] == "גבינות קשות"
    assert client.put(f"/api/products/{product['id']}", json={"category": "גבינות"}).status_code == 422
    assert client.put(f"/api/products/{product['id']}", json={"category": "דגים"}).status_code == 200
    assert client.delete(f"/api/lookup/product_categories/{index}").status_code == 200


def test_shopping_list_headings_and_spare_percent(client):
    event, _ = event_with_stock(client, "headings")
    items = {item["name"]: item for item in client.get(f"/api/events/{event['id']}/shopping-list").json()["items"]}
    assert all(item["category"] for item in items.values())
    assert items["כפפות"]["category"] == "ציוד נלווה" and items["לחמניות"]["category"] == "לחמניות"
    config = client.get("/api/app-settings/calculations").json()
    config = config.get("config", config)
    config["shopping"]["reserve_percent"] = 10
    assert client.put("/api/app-settings/calculations", json=config).status_code == 200
    after = {item["name"]: item for item in client.get(f"/api/events/{event['id']}/shopping-list").json()["items"]}
    rolls, before = after["לחמניות"], items["לחמניות"]
    assert rolls["quantity"] == before["quantity"]
    assert rolls["need_to_buy_quantity"] == -(-before["quantity"] * 110 // 100)


def test_existing_products_keep_their_category(tmp_path):
    path = _new_file(tmp_path / "old.db", "f6a7b8c9d0e1", names=("סלמון", "עוף", "כפפות"))
    with sqlite3.connect(path) as conn:
        for product, category in (("סלמון", "FISH"), ("עוף", "MEAT"), ("כפפות", "CLEANING")):
            conn.execute("UPDATE products SET category = ? WHERE name = ?", (category, product))
    upgrade.upgrade_file(path)
    with sqlite3.connect(path) as conn:
        assert dict(conn.execute("SELECT name, category FROM products")) == {"סלמון": "דגים", "עוף": "בשרים", "כפפות": "ניקיון ועזרים"}
