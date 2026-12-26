"""Last of the 2026-12-10 system-test findings: 34 (phone/e-mail), 38 (names, stock), 39 (Hebrew errors)."""
import re

import pytest

from tests.test_deep_crud_flows import (  # noqa: F401 - shared isolated client
    TestingSession, assert_ok, client, create_dish, create_event, create_product, create_tool,
)
from app.models.event import Event

LATIN = re.compile("[A-Za-z]")


def refused(response, status=422):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, str) and re.search("[א-ת]", detail), detail
    return detail


@pytest.mark.parametrize("change, word", [
    ({"owners": [{"name": "א", "phone": "abc"}]}, "הטלפון"),
    ({"owners": [{"name": "א", "email": "not-an-email"}]}, "האימייל"),
    ({"owners": [{"name": "א"}, {"name": "ב", "phone": "12"}]}, "בעל האירוע 2"),
    ({"onsite_contact_phone": "אין"}, "איש הקשר"),
    ({"hall_owner_phone": "123"}, "בעל האולם"),
])
def test_wrong_contact_is_refused(client, change, word):
    e = create_event(client, name="contacts")
    base = {"name": "x", "menu_type": "qa-menu", "date": "2030-01-01T10:00:00", "guest_count": 10}
    assert word in refused(client.post("/api/events", json={**base, **change}))
    assert word in refused(client.put(f"/api/events/{e['id']}", json=change))


def test_real_life_contacts_are_accepted(client):
    e = create_event(client, name="contacts-ok")
    for phone in ("050-1234567", "+972 50 123 4567", "02-5551234 שלוחה 3", "0501234567 / 0521234567", "*2700", "", None):
        saved = assert_ok(client.put(f"/api/events/{e['id']}", json={
            "floor": -3, "hall_owner_phone": phone, "owners": [{"name": "א", "phone": phone, "email": " a.b@mail.co.il "}]}), 200)
        assert (saved["hall_owner_phone"], saved["owners"][0]["phone"]) == (phone or None, phone or None)
        assert (saved["floor"], saved["owners"][0]["email"]) == (-3, "a.b@mail.co.il")


def test_old_wrong_contact_does_not_block_other_edits(client):
    e = create_event(client, name="old-contact", owners=[{"name": "א", "phone": "0501234567"}])
    with TestingSession() as db:
        row = db.get(Event, e["id"])
        row.owners[0].phone, row.hall_owner_phone = "לשאול", "123"
        db.commit()
    payload = {"notes": "edited", "hall_owner_phone": "123", "owners": [{"name": "א", "phone": "לשאול"}]}
    assert assert_ok(client.put(f"/api/events/{e['id']}", json=payload), 200)["notes"] == "edited"
    assert_ok(client.post(f"/api/events/{e['id']}/meals", json={"menu_type": "qa-menu", "guest_count": 20}), 200, 201)


def test_blank_names_are_refused_and_spaces_trimmed(client):
    product, tool = create_product(client, name="blank-p"), create_tool(client, name="blank-t")
    dish, event = create_dish(client, name="blank-d"), create_event(client, name="blank-e")
    menu = assert_ok(client.post("/api/menus", json={"name": "  blank-m  "}), 201)
    assert menu["name"] == "blank-m"
    for path in (f"products/{product['id']}", f"tools/{tool['id']}", f"dishes/{dish['id']}",
                 f"events/{event['id']}", f"menus/{menu['id']}"):
        assert refused(client.put(f"/api/{path}", json={"name": "   "})) == "יש למלא שם."
    for path in ("products", "tools", "dishes", "menus"):
        assert "שם" in refused(client.post(f"/api/{path}", json={"name": "   "}))
    refused(client.post("/api/menus/sub-meals", json={"template_id": menu["id"], "name": " "}))
    refused(client.post("/api/menus/categories", json={"template_id": menu["id"], "name": "k", "name_hebrew": " "}))


def warnings_for(client, **params):
    return assert_ok(client.get("/api/app-settings/save-check", params=params), 200)["warnings"]


def test_double_name_warns_and_still_saves(client):
    first = create_product(client, name="קמח לבן")
    assert "קמח לבן" in warnings_for(client, kind="product", name=" קמח  לבן ")[0]
    second = create_product(client, name="קמח לבן")
    assert first["id"] != second["id"]
    # An unchanged name does not ask again, and a deleted item is not a double.
    assert warnings_for(client, kind="product", item_id=second["id"], name="קמח לבן") == []
    for item in (first, second):
        assert_ok(client.delete(f"/api/products/{item['id']}"), 200)
    assert warnings_for(client, kind="product", name="קמח לבן") == []

    create_dish(client, name="double-dish")
    assert warnings_for(client, kind="dish", name="Double-Dish")
    tool = create_tool(client, name="double-tool")
    assert warnings_for(client, kind="tool", name="double-tool", sub_category=tool["sub_category"])
    other = "חד פעמי" if tool["sub_category"] == "אמיתי" else "אמיתי"
    assert warnings_for(client, kind="tool", name="double-tool", sub_category=other) == []


def test_unusual_stock_warns_by_the_setting(client):
    product = create_product(client, name="stock-p", quantity_in_stock=5)
    args = {"kind": "product", "item_id": product["id"]}
    assert warnings_for(client, **args, stock=100_000) == []
    assert "stock-p: 2,000,000" in warnings_for(client, **args, stock=2_000_000)[0]
    assert_ok(client.put("/api/app-settings/stock-warning", json={"limit": 10}), 200)
    assert warnings_for(client, **args, stock=11)
    assert warnings_for(client, **args, stock=5) == []
    assert assert_ok(client.get("/api/app-settings/guest-warning"), 200)["limit"] == 1000
    assert_ok(client.put("/api/app-settings/stock-warning", json={"limit": 100_000}), 200)


def test_validation_errors_are_hebrew(client):
    e = create_event(client, name="hebrew-errors")
    cases = [
        ("post", "/api/events", {}),
        ("post", "/api/products", {"name": "x", "quantity_in_stock": -1, "price_per_unit": "abc"}),
        ("post", "/api/tools", {"name": "x", "quantity_in_stock": 1.5, "package_quantity": 0}),
        ("post", "/api/dishes", {"name": "x" * 300}),
        ("put", f"/api/events/{e['id']}", {"date": "not-a-date", "guest_count": 0}),
        ("put", "/api/app-settings/guest-warning", {"limit": None}),
        ("post", "/api/products", {"name": "x", "drink_type": "cola"}),
        ("get", "/api/events/abc", None),
    ]
    for method, url, body in cases:
        detail = refused(client.request(method, url, json=body))
        assert not LATIN.search(detail), (url, detail)
    refused(client.post("/api/products", content="{bad", headers={"Content-Type": "application/json"}))
    refused(client.get("/api/no-such-page"), 404)
    refused(client.post("/api/lookup/menu_types", json={"value": "x"}), 400)
    detail = refused(client.post("/api/products", json={"name": "", "quantity_in_stock": -1}))
    assert detail == "יש למלא שם. כמות במלאי: הערך חייב להיות 0 או יותר."


def test_row_errors_say_which_row(client):
    base = {"name": "x", "menu_type": "qa-menu", "date": "2030-01-01T10:00:00", "guest_count": 10}
    detail = refused(client.post("/api/events", json={**base, "boxes": [{"box_type": "א"}, {"box_type": "ב", "quantity": 0}]}))
    assert detail == "ארגז 2: כמות: הערך חייב להיות 1 או יותר."
    assert "בעל אירוע ריק" in refused(client.post("/api/events", json={**base, "owners": [{}]}))
