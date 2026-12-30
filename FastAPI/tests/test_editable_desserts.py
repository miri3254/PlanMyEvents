"""Desserts edited in Settings and chosen per event (user 2026-12-26)."""
import pytest

from tests.test_deep_crud_flows import assert_ok, client, create_event, create_menu_template, create_product  # noqa: F401 - shared client
from app.services import dessert_rules
from app.core.enums import UnitType


@pytest.fixture(autouse=True)
def default_desserts(client):
    """The database is shared by the module: every test starts from the built-in list."""
    client.put("/api/app-settings/desserts", json=dessert_rules.DEFAULT_CONFIG)


def _save(client, **changes):
    config = assert_ok(client.get("/api/app-settings/desserts"), 200)
    if "sets" not in changes:
        config.pop("sets")  # no sets sent = one set of the desserts that are ticked in advance
    return assert_ok(client.put("/api/app-settings/desserts", json={**config, **changes}), 200)


def _choose(client, event_id, **body):
    return assert_ok(client.put(f"/api/events/{event_id}/calculations/desserts", json={"enabled": True, **body}), 200)


def _rows(summary):
    return {r["name"]: r["quantity"] for r in summary["product_requirements"] if r["source_type"] == "dessert"}


def _price(client, event_id):
    return assert_ok(client.get(f"/api/events/{event_id}"), 200)["calculated_price"]


def _status(client, event_id, status):
    return assert_ok(client.patch(f"/api/events/{event_id}/status", json={"status": status}), 200)


def test_rules_split_own_amount_and_typed_quantity():
    config = {**dessert_rules.DEFAULT_CONFIG, "items": [
        *dessert_rules.DEFAULT_CONFIG["items"],
        {"id": 9, "name": "עוגה", "units_per_guest": 0.1, "client_price": 0, "is_default": False},
    ]}
    def amounts(choice, guests=70):
        return {r["item"]["id"]: r["quantity"] for r in dessert_rules.quantities(config, choice, guests)}
    assert amounts(None) == {1: 27, 2: 26, 3: 26, 4: 26}
    assert amounts({"selected": [1, 2, 9]}) == {1: 53, 2: 52, 9: 7}  # own amount is on top of the 105
    assert amounts({"selected": [1, 2, 3], "quantities": {"2": 45}}) == {1: 30, 2: 45, 3: 30}
    assert amounts({"selected": [1, 2], "quantities": {"1": 200}}) == {1: 200, 2: 0}
    assert amounts({"selected": []}) == {} and set(amounts(None, 0).values()) == {0}


def test_defaults_keep_the_previous_behaviour(client):
    e = create_event(client, name="dessert-default", guest_count=70)
    before = _price(client, e["id"])
    summary = _choose(client, e["id"])
    assert _rows(summary) == {"מוס": 27, "פחזנייה": 26, "טארטלטים": 26, "מקרונים": 26}
    assert summary["desserts"]["client_charge"] == 0 and _price(client, e["id"]) == before


def test_list_is_editable_and_ids_are_stable(client):
    items = assert_ok(client.get("/api/app-settings/desserts"), 200)["items"]
    saved = _save(client, per_guest=2, items=[{**items[0], "name": "מוס שוקולד"}, {"name": "  עוגת גבינה "}])
    assert [(i["id"], i["name"]) for i in saved["items"]][0] == (items[0]["id"], "מוס שוקולד")
    new_id = saved["items"][1]["id"]
    assert saved["items"][1]["name"] == "עוגת גבינה" and new_id not in [i["id"] for i in items]
    again = _save(client, items=[saved["items"][0], {"name": "אחר"}])
    assert again["items"][1]["id"] > new_id  # an event that chose the deleted one never gets the new one
    e = create_event(client, name="dessert-list", guest_count=10)
    assert _rows(_choose(client, e["id"])) == {"מוס שוקולד": 10, "אחר": 10}


@pytest.mark.parametrize("body", [
    {"items": [{"name": "א"}, {"name": "א"}]}, {"items": [{"name": "  "}]}, {"per_guest": -1}, {"price": -5},
    {"items": [{"name": "א", "client_price": -1}]}, {"pricing_mode": "x"}, {"items": [{"name": "א", "product_id": 999999}]},
])
def test_invalid_settings_are_refused(client, body):
    before = client.get("/api/app-settings/desserts").json()
    assert client.put("/api/app-settings/desserts", json={**before, **body}).status_code == 422
    assert client.get("/api/app-settings/desserts").json() == before


def test_client_pricing_modes_reach_drafts_and_the_form_preview(client):
    e = create_event(client, name="dessert-price", guest_count=80)
    base = _price(client, e["id"])
    _choose(client, e["id"])
    assert _save(client, pricing_mode="per_guest", price=12.5)["updated_drafts"] >= 1
    assert _price(client, e["id"]) == base + 1000
    preview = assert_ok(client.post("/api/events/price-preview", json={
        "event_id": e["id"], "guest_count": 100, "is_real_dishes": True}), 200)
    assert next(p for p in preview["parts"] if p["label"] == "קינוחים")["amount"] == 1250
    _save(client, pricing_mode="per_event", price=300)
    assert _price(client, e["id"]) == base + 300
    items = assert_ok(client.get("/api/app-settings/desserts"), 200)["items"]
    _save(client, pricing_mode="per_unit", items=[{**i, "client_price": p} for i, p in zip(items, (4, 3, 0, 0))])
    assert _price(client, e["id"]) == base + 30 * 4 + 30 * 3
    summary = _choose(client, e["id"], selected_ids=[items[0]["id"]], quantities={items[0]["id"]: 50})
    assert summary["desserts"]["client_charge"] == 200 and _price(client, e["id"]) == base + 200
    assert_ok(client.put(f"/api/events/{e['id']}", json={"guest_count": 90}), 200)  # typed quantity stays
    assert _rows(assert_ok(client.get(f"/api/events/{e['id']}/calculations/summary"), 200)) == {"מוס": 50}
    off = assert_ok(client.put(f"/api/events/{e['id']}/calculations/desserts", json={"enabled": False}), 200)
    assert not _rows(off) and off["desserts"]["client_charge"] == 0
    assert _rows(_choose(client, e["id"])) == {"מוס": 50}  # ticking it again keeps the earlier choice


def test_approved_event_keeps_its_desserts_until_back_to_draft(client):
    e = create_event(client, name="dessert-approved", guest_count=80)
    base = _price(client, e["id"])
    _save(client, pricing_mode="per_guest", price=10)
    _choose(client, e["id"])
    _status(client, e["id"], "מאושר")
    _save(client, price=99, per_guest=3, items=[{"name": "חדש"}])
    assert _price(client, e["id"]) == base + 800
    summary = assert_ok(client.get(f"/api/events/{e['id']}/calculations/summary"), 200)
    assert _rows(summary)["מוס"] == 30 and summary["desserts"]["client_charge"] == 800
    # An edit of the approved event re-freezes quantities, still by its own rules.
    ids = {o["name"]: o["id"] for o in summary["desserts"]["options"]}
    edited = _choose(client, e["id"], selected_ids=[ids["מוס"], ids["פחזנייה"]])
    assert _rows(edited) == {"מוס": 60, "פחזנייה": 60} and "המחיר לא השתנה" in edited["warnings"][0]
    _status(client, e["id"], "טיוטה")
    assert _price(client, e["id"]) == base  # its chosen desserts are gone from the list: nothing to charge
    assert _rows(_choose(client, e["id"], selected_ids=None)) == {"חדש": 240} and _price(client, e["id"]) == base + 99 * 80


def test_desserts_added_after_approval_use_the_settings_of_that_moment(client):
    e = create_event(client, name="dessert-late", guest_count=80)
    base = _price(client, e["id"])
    _status(client, e["id"], "מאושר")
    _save(client, pricing_mode="per_guest", price=5)
    summary = _choose(client, e["id"])
    assert _price(client, e["id"]) == base + 400 and "הסכום עודכן" in summary["warnings"][0]
    _save(client, price=50)
    assert _choose(client, e["id"])["desserts"]["client_charge"] == 400


def test_event_approved_before_the_change_keeps_the_old_rule(client):
    from tests.test_deep_crud_flows import TestingSession
    from app.models.dessert import EventDessertChoice
    e = create_event(client, name="dessert-legacy", guest_count=80)
    _choose(client, e["id"])
    _status(client, e["id"], "מאושר")
    with TestingSession() as db:
        db.query(EventDessertChoice).delete()
        db.commit()
    before = _price(client, e["id"])
    _save(client, pricing_mode="per_guest", price=50, items=[{"name": "חדש"}])
    assert_ok(client.put(f"/api/events/{e['id']}", json={"guest_count": 40}), 200)
    assert _rows(assert_ok(client.get(f"/api/events/{e['id']}/calculations/summary"), 200))["מוס"] == 15
    assert _price(client, e["id"]) == before / 2


def test_linked_product_is_used_and_protected(client):
    units = create_product(client, name="dessert-stock", unit=UnitType.UNIT.value, quantity_in_stock=30)
    kilos = create_product(client, name="dessert-kilo", unit=UnitType.KG.value, quantity_in_stock=30)
    _save(client, per_guest=1, items=[{"name": "אישי", "product_id": units["id"]}, {"name": "לפי משקל", "product_id": kilos["id"]}])
    e = create_event(client, name="dessert-stock-event", guest_count=80)
    summary = _choose(client, e["id"])
    rows = {r["name"]: r for r in summary["product_requirements"] if r["source_type"] == "dessert"}
    assert rows["dessert-stock"]["product_id"] == units["id"] and rows["dessert-stock"]["need_to_buy_quantity"] == 10
    assert rows["dessert-kilo"]["product_id"] is None  # 40 units are never deducted as 40 kg
    assert any("dessert-kilo" in w for w in summary["warnings"])
    refused = client.delete(f"/api/products/{units['id']}")
    assert refused.status_code == 409 and "קינוח" in refused.text


def test_completed_event_is_closed_and_unknown_event_is_404(client):
    assert client.put("/api/events/999999/calculations/desserts", json={"enabled": True}).status_code == 404
    e = create_event(client, name="dessert-done", guest_count=20)
    _status(client, e["id"], "מאושר")
    _status(client, e["id"], "הסתיים")
    assert client.put(f"/api/events/{e['id']}/calculations/desserts", json={"enabled": True}).status_code == 400


def _summary(client, event_id):
    return assert_ok(client.get(f"/api/events/{event_id}/calculations/summary"), 200)


def test_dessert_cost_lowers_the_profit_and_not_the_price(client):
    """User 2026-12-27: desserts are charged inside the per-guest price, and their cost counts in the profit."""
    priced = create_product(client, name="cost-mousse", unit=UnitType.UNIT.value, price_per_unit=3, quantity_in_stock=500)
    free = create_product(client, name="cost-unknown", unit=UnitType.UNIT.value, price_per_unit=0, estimated_price=0)
    _save(client, per_guest=1, items=[{"name": "מוס יקר", "product_id": priced["id"]}, {"name": "בלי מחיר", "product_id": free["id"]}])
    create_menu_template(client, name="dessert-cost-menu")
    e = create_event(client, name="dessert-cost", guest_count=80, menu_type="dessert-cost-menu")
    before, price = _summary(client, e["id"]), _price(client, e["id"])
    after = _choose(client, e["id"])
    assert after["desserts_cost"] == 40 * 3 and _price(client, e["id"]) == price  # counted although fully in stock
    assert after["production_cost"] == (before["production_cost"] or 0) + 120
    assert after["estimated_profit"] == after["revenue"] - after["production_cost"]
    assert any("cost-unknown" in w and "לא נכנסה לרווח" in w for w in after["warnings"])

    _status(client, e["id"], "מאושר")
    assert_ok(client.put(f"/api/products/{priced['id']}", json={"price_per_unit": 10}), 200)
    approved = _summary(client, e["id"])
    assert approved["desserts_cost"] == 120 and approved["production_cost"] == after["production_cost"]

    from tests.test_deep_crud_flows import TestingSession
    from app.models.event import Event
    from app.services.dashboard_service import DashboardService
    with TestingSession() as db:
        row = DashboardService(db)._calculate_event_profitability(db.get(Event, e["id"]))
    assert row["food_cost"] == 120 and row["total_cost"] == approved["production_cost"]


def test_no_dessert_cost_when_desserts_are_off(client):
    create_product(client, name="מקרונים", unit=UnitType.UNIT.value, price_per_unit=2)
    e = create_event(client, name="dessert-cost-off", guest_count=80)
    assert _choose(client, e["id"])["desserts_cost"] == 60  # matched by name: 30 × 2
    assert _choose(client, e["id"], enabled=False)["desserts_cost"] == 0


def _dessert_ids(client):
    return {i["name"]: i["id"] for i in assert_ok(client.get("/api/app-settings/desserts"), 200)["items"]}


def test_rules_percent_of_all_the_desserts_is_always_rounded_up():
    config = {**dessert_rules.DEFAULT_CONFIG, **dessert_rules.PERCENT_OF_TOTAL, "sets": [{"id": 1, "is_default": True, "items": [
        {"dessert_id": 1, "percent": 50}, {"dessert_id": 2, "percent": 33.3}, {"dessert_id": 3, "percent": None}]}]}
    rows = dessert_rules.quantities(config, None, 71)  # total ceil(71 × 1.5) = 107; 53.5 -> 54, 35.6 -> 36, 17 are left
    assert [r["quantity"] for r in rows] == [54, 36, 17] and rows[0]["formula"] == "50% מ־107 הקינוחים של האירוע"


def test_rules_an_event_approved_before_keeps_the_percent_of_the_guests():
    config = {**dessert_rules.DEFAULT_CONFIG, "sets": [
        {"id": 1, "name": "א", "is_default": True, "items": [
            {"dessert_id": 1, "percent": 50}, {"dessert_id": 2, "percent": 33.3}, {"dessert_id": 3, "percent": None}]},
        {"id": 2, "name": "ב", "items": [{"dessert_id": 4, "percent": 100}, {"dessert_id": 1, "percent": 10}]}]}
    def amounts(choice, guests=71):
        return {r["item"]["id"]: r["quantity"] for r in dessert_rules.quantities(config, choice, guests)}
    # total ceil(71 × 1.5) = 107; 35.5 -> 36, 23.643 -> 24, and the one without a percent gets the 47 that are left
    assert amounts(None) == {1: 36, 2: 24, 3: 47}
    assert amounts({"set_id": 2}) == {1: 8, 4: 71}
    assert amounts({"set_id": 99}) == amounts(None)  # a deleted set
    assert amounts({"set_id": 2, "quantities": {"1": 5}}) == {1: 5, 4: 71}
    assert amounts(None, 100) == {1: 50, 2: 34, 3: 66}
    assert amounts({"set_id": 2}, 0) == {1: 0, 4: 0}


def test_sets_are_saved_chosen_in_the_event_and_frozen_on_approval(client):
    before = assert_ok(client.get("/api/app-settings/desserts"), 200)
    assert [s["is_default"] for s in before["sets"]] == [True] and len(before["sets"][0]["items"]) == 4
    first = before["items"][0]
    sets = [{**before["sets"][0], "name": "יומיומי", "is_default": False},
            {"id": -1, "name": "חגיגי", "is_default": True, "items": [
                {"dessert_id": first["id"], "percent": 30}, {"dessert_id": -5, "percent": 85}, {"dessert_id": 777, "percent": 1}]}]
    items = [*before["items"], {"id": -5, "name": "פבלובה"}]
    preview = assert_ok(client.post("/api/app-settings/desserts/preview", json={
        "config": {**before, "items": items, "sets": sets}, "guests": 75}), 200)
    assert preview[1] == {"set_id": -1, "total": 34 + 97, "quantities": {str(first["id"]): 34, "-5": 97}}  # of 113
    saved = _save(client, items=items, sets=sets)
    new_id = _dessert_ids(client)["פבלובה"]
    festive = saved["sets"][1]
    assert festive["id"] > 1 and [e["dessert_id"] for e in festive["items"]] == [first["id"], new_id]
    assert [i["name"] for i in saved["items"] if i["is_default"]] == [first["name"], "פבלובה"]

    e = create_event(client, name="dessert-set", guest_count=75)
    assert _rows(_choose(client, e["id"])) == {first["name"]: 34, "פבלובה": 97}
    everyday = _choose(client, e["id"], set_id=saved["sets"][0]["id"])
    assert sum(_rows(everyday).values()) == 113 and everyday["desserts"]["set_id"] == saved["sets"][0]["id"]
    back = _choose(client, e["id"], set_id=festive["id"], selected_ids=None, quantities={})
    assert {o["name"]: o["percent"] for o in back["desserts"]["options"] if o["selected"]} == {first["name"]: 30, "פבלובה": 85}
    _status(client, e["id"], "מאושר")
    _save(client, sets=[{"name": "אחר", "is_default": True, "items": [{"dessert_id": new_id, "percent": 1}]}])
    assert _rows(assert_ok(client.get(f"/api/events/{e['id']}/calculations/summary"), 200)) == {first["name"]: 34, "פבלובה": 97}
    again = assert_ok(client.get("/api/app-settings/desserts"), 200)
    assert again["sets"][0]["id"] > festive["id"]  # an event that chose a deleted set never gets the new one


@pytest.mark.parametrize("sets", [
    [{"name": "א"}, {"name": "א"}], [{"name": " "}], [{"name": "א", "items": [{"dessert_id": 1, "percent": -1}]}],
])
def test_invalid_sets_are_refused(client, sets):
    before = client.get("/api/app-settings/desserts").json()
    assert client.put("/api/app-settings/desserts", json={**before, "sets": sets}).status_code == 422
    assert client.get("/api/app-settings/desserts").json() == before
