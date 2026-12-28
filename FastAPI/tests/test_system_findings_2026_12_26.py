"""Second round of the 2026-12-10 system-test findings: 9, 11, 13, 25, 26, 27, 30, 31, 33 and rolls on by default."""
from datetime import datetime, timedelta
from io import BytesIO

import pytest

from tests.test_deep_crud_flows import (  # noqa: F401 - shared isolated client
    TestingSession, assert_ok, client, create_dish, create_event, create_product, create_tool, ensure_menu,
)
from app.core.enums import UnitType
from app.models.event import Event
from app.models.product import Product
from app.services.event_documents_service import EventDocumentsService


def test_rolls_are_on_by_default(client):
    e = create_event(client, name="rolls-default", guest_count=40)
    summary = assert_ok(client.get(f"/api/events/{e['id']}/calculations/summary"), 200)
    assert summary["settings"]["rolls_enabled"] is True
    assert any(r["source_type"] == "rolls" and r["quantity"] > 0 for r in summary["product_requirements"])
    meal = assert_ok(client.post(f"/api/events/{e['id']}/meals", json={"menu_type": "qa-menu", "guest_count": 20}), 200, 201)
    summary = assert_ok(client.get(f"/api/events/{meal['id']}/calculations/summary"), 200)
    assert summary["settings"]["rolls_enabled"] is True


def test_event_needs_real_menu_and_hour(client):
    e = create_event(client, name="valid-event", event_time="9:05")
    assert e["event_time"] == "09:05"
    base = {"name": "bad", "menu_type": "qa-menu", "date": "2030-01-01T10:00:00", "guest_count": 10}
    for change in ({"menu_type": "אין כזה"}, {"event_time": "25:99"}, {"event_time": "ערב"}):
        assert client.post("/api/events", json={**base, **change}).status_code == 422, change
        assert client.put(f"/api/events/{e['id']}", json=change).status_code == 422, change
    again = assert_ok(client.get(f"/api/events/{e['id']}"), 200)
    assert (again["menu_type"], again["event_time"]) == ("qa-menu", "09:05")


def test_old_event_with_bad_values_stays_editable(client):
    e = create_event(client, name="old-bad-event")
    with TestingSession() as db:
        row = db.get(Event, e["id"])
        row.menu_type, row.event_time = "תפריט שנמחק", "25:99"
        db.commit()
    payload = {"menu_type": "תפריט שנמחק", "event_time": "25:99", "notes": "edited"}
    assert assert_ok(client.put(f"/api/events/{e['id']}", json=payload), 200)["notes"] == "edited"


def test_unusual_guests_and_past_date_warn_only(client):
    e = create_event(client, name="huge-event", guest_count=100000)
    assert any("100,000" in w for w in e["warnings"])
    assert_ok(client.put("/api/app-settings/guest-warning", json={"limit": 200000}), 200)
    assert not any("חריג" in w for w in assert_ok(client.get(f"/api/events/{e['id']}"), 200)["warnings"])
    assert_ok(client.put("/api/app-settings/guest-warning", json={"limit": 1000}), 200)
    past = create_event(client, name="past-event", date=f"{datetime.now() - timedelta(days=3):%Y-%m-%d}T20:00:00")
    assert any("כבר עבר" in w for w in past["warnings"])


def test_delete_in_use_is_refused_with_places(client):
    product = create_product(client, name="used-flour", unit=UnitType.KG.value)
    free = create_product(client, name="free-flour", unit=UnitType.KG.value)
    tool = create_tool(client, name="used-plate")
    dish = create_dish(client, name="used-dish", ingredients=[{"product_id": product["id"], "quantity": 1, "unit": UnitType.KG.value}])
    assert_ok(client.post(f"/api/dishes/{dish['id']}/serving-sets", json={
        "name": "own", "set_type": "serving", "items": [{"tool_id": tool["id"], "quantity": 1, "quantity_basis": "table"}]}), 201)
    ensure_menu(client, "used-menu")
    menu = assert_ok(client.get("/api/menus/by-type/used-menu"), 200)
    e = create_event(client, name="uses-dish", menu_type="used-menu")
    assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": dish["id"]}), 200, 201)

    for url, where in ((f"/api/products/{product['id']}", "used-dish"), (f"/api/tools/{tool['id']}", "used-dish"),
                       (f"/api/dishes/{dish['id']}", "uses-dish"), (f"/api/menus/{menu['id']}", "uses-dish")):
        response = client.delete(url)
        assert response.status_code == 409 and where in response.json()["detail"], url
    bulk = assert_ok(client.delete("/api/products/bulk", params={"ids": f"{product['id']},{free['id']}"}), 200)
    assert bulk["count"] == 1 and "used-flour" in bulk["message"]

    assert_ok(client.delete(f"/api/events/{e['id']}"), 200)
    for url in (f"/api/menus/{menu['id']}", f"/api/dishes/{dish['id']}", f"/api/products/{product['id']}", f"/api/tools/{tool['id']}"):
        assert_ok(client.delete(url), 200)


def test_seating_sides_warning(client):
    sides = [{"side": "גברים", "places": 40}, {"side": "נשים", "places": 40}]
    e = create_event(client, name="sides", guest_count=80, seating_sides=sides)
    assert not any("לפי צד" in w for w in e["warnings"])
    changed = assert_ok(client.put(f"/api/events/{e['id']}", json={"guest_count": 100}), 200)
    assert any("(80)" in w and "(100)" in w for w in changed["warnings"])
    assert changed["seating_sides"] == sides  # a manual split is never overwritten


def test_quota_warning_ignores_upgrades_and_gifts(client):
    ensure_menu(client, "quota-menu")
    menu = assert_ok(client.get("/api/menus/by-type/quota-menu"), 200)
    category = assert_ok(client.post("/api/menus/categories", json={
        "template_id": menu["id"], "name": "main", "name_hebrew": "עיקריות", "quota": 1}), 200, 201)
    e = create_event(client, name="quota-event", menu_type="quota-menu")
    dishes = [create_dish(client, name=f"quota-{i}") for i in range(3)]
    rows = [{"dish_id": d["id"], "category_id": category["id"], "is_upgrade": i == 1} for i, d in enumerate(dishes)]
    ok = assert_ok(client.post(f"/api/events/{e['id']}/dishes/bulk", json={"dishes": rows[:2], "replace": True}), 200, 201)
    assert not any("עיקריות" in w for w in ok["warnings"])
    over = assert_ok(client.post(f"/api/events/{e['id']}/dishes/bulk", json={"dishes": rows, "replace": True}), 200, 201)
    assert sum("עיקריות" in w for w in over["warnings"]) == 1
    check = assert_ok(client.get(f"/api/events/{e['id']}/approval-check"), 200)
    assert check["quota_warnings"] and check["has_issues"]


def test_negative_stock_is_worth_zero(client):
    before = assert_ok(client.get("/api/dashboard/inventory"), 200)
    p = create_product(client, name="below-zero", price_per_unit=10, quantity_in_stock=0)
    with TestingSession() as db:
        db.get(Product, p["id"]).quantity_in_stock = -500
        db.commit()
    after = assert_ok(client.get("/api/dashboard/inventory"), 200)
    assert after["total_value"] == before["total_value"]
    assert after["negative_stock_count"] == before["negative_stock_count"] + 1


def test_product_kosher_change_reaches_its_dishes_only_when_changed(client):
    product = create_product(client, name="kosher-prod", kosher_type="פרווה", unit=UnitType.KG.value)
    dish = create_dish(client, name="kosher-dish", kosher_type="בשרי",
                       ingredients=[{"product_id": product["id"], "quantity": 1, "unit": UnitType.KG.value}])
    kosher = assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["kosher_type"]
    assert_ok(client.put(f"/api/products/{product['id']}", json={"kosher_type": "פרווה", "notes": "x"}), 200)
    assert assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["kosher_type"] == kosher
    assert_ok(client.put(f"/api/products/{product['id']}", json={"kosher_type": "חלבי"}), 200)
    assert assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["kosher_type"] == "חלבי"


def test_documents_split_a_shared_tool_and_cover_all_meals(client):
    from pypdf import PdfReader

    tool = create_tool(client, name="shared-plate", quantity_in_stock=1000)
    dish = create_dish(client, name="plate-dish", serving_size=1)
    assert_ok(client.post(f"/api/dishes/{dish['id']}/serving-sets", json={
        "name": "s", "set_type": "serving", "is_default": True,
        "items": [{"tool_id": tool["id"], "quantity": 1, "quantity_basis": "guest"}]}), 201)
    ensure_menu(client, "setting-menu")
    menu = assert_ok(client.get("/api/menus/by-type/setting-menu"), 200)
    kind = assert_ok(client.post("/api/table-settings", json={"name": "docs-set", "group": "real", "items": [
        {"tool_id": tool["id"], "quantity": 1}]}), 201)
    assert_ok(client.put(f"/api/menus/{menu['id']}", json={"real_setting_id": kind["id"]}), 200)
    e = create_event(client, name="docs-event", menu_type="setting-menu", guest_count=40)
    assert_ok(client.post(f"/api/events/{e['id']}/dishes", json={"dish_id": dish["id"]}), 200, 201)
    meal = assert_ok(client.post(f"/api/events/{e['id']}/meals", json={"menu_type": "setting-menu", "guest_count": 30}), 200, 201)

    with TestingSession() as db:
        svc = EventDocumentsService(db)
        event = db.get(Event, e["id"])
        ctx = svc._context(event)
        total = next(r for r in ctx["summary"].tool_requirements if r.tool_id == tool["id"]).quantity
        setting = [r for r in svc._reqs(ctx, "tool", ("table_setting", "event_tool_set")) if r["name"] == "shared-plate"]
        serving = [r for r in svc._reqs(ctx, "tool", ("serving", "tray_packaging")) if r["name"] == "shared-plate"]
        assert (setting[0]["quantity"], serving[0]["quantity"], total) == (40, 40, 80)
        assert [m.id for m in svc.meals(db.get(Event, meal["id"]))] == [m.id for m in svc.meals(event)]
        assert len(svc.meals(event)) == 2 and svc._shared_tools(svc.meals(event))
    for path in ("waiter-pdf", "catering-pdf"):
        single = client.get(f"/api/events/{e['id']}/{path}")
        both = client.get(f"/api/events/{e['id']}/{path}", params={"all_meals": "true"})
        assert single.status_code == both.status_code == 200
        assert len(PdfReader(BytesIO(both.content)).pages) > len(PdfReader(BytesIO(single.content)).pages)


@pytest.mark.parametrize("width", [60, 122, 300])
def test_hebrew_lines_keep_word_order(width):
    from bidi.algorithm import get_display
    from app.utils import branded_pdf as B

    text = "ראשונה שנייה שלישית רביעית חמישית שישית שביעית שמינית"
    paragraph = B.rtl(text, B.styles()["cell"], 9999)
    paragraph.wrap(width, 800)
    # What ReportLab really draws, line by line, turned back to reading order.
    drawn = [" ".join(line[1]) if isinstance(line, tuple) else " ".join(w.text for w in line.words)
             for line in paragraph.blPara.lines]
    assert " ".join(get_display(line) for line in drawn).split() == text.split()
