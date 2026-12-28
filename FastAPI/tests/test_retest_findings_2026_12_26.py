"""Findings of the full retest of 2026-12-26 (stock taken twice, reservations, menu names, value checks)."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from tests.test_deep_crud_flows import (  # noqa: F401 - shared isolated client
    TestingSession, assert_ok, client, create_dish, create_event, create_product, create_tool, ensure_menu,
)
from tests.test_system_findings_final import refused
from app.db.base import Base
from app.models.calculation import ToolReservation
from app.models.event import Event
from app.models.product import Product
from app.models.tool import Tool
from app.services.backup_service import daily_backup
from app.services.calculation_config import DEFAULTS
from app.services.dashboard_service import DashboardService
from app.services.event_documents_service import EventDocumentsService
from app.services.event_service import EventService
from scripts.check_double_deductions import find


def day(offset: int, hour: int = 20) -> str:
    return f"{datetime.now() + timedelta(days=offset):%Y-%m-%d}T{hour:02d}:00:00"


def approve(client, event_id: int) -> dict:
    return assert_ok(client.patch(f"/api/events/{event_id}/status", json={"status": "מאושר"}), 200)


def event_with_stock(client, name: str, guests: int = 10, **overrides) -> tuple[dict, dict]:
    """An event whose only dish uses one unit of a product per guest."""
    product = create_product(client, name=f"{name}-p", unit="יחידות", quantity_in_stock=1000)
    dish = create_dish(client, name=f"{name}-d", serving_size=1)
    assert_ok(client.post(f"/api/dishes/{dish['id']}/ingredients", json={
        "product_id": product["id"], "quantity": 1, "unit": "יחידות"}), 200, 201)
    event = create_event(client, name=name, guest_count=guests, **overrides)
    assert_ok(client.post(f"/api/events/{event['id']}/dishes", json={"dish_id": dish["id"], "quantity": guests}), 200, 201)
    return event, product


def stock(client, product: dict) -> float:
    return assert_ok(client.get(f"/api/products/{product['id']}"), 200)["quantity_in_stock"]


def reservations(event_id: int) -> list[tuple[int, str]]:
    with TestingSession() as db:
        return [(r.quantity, f"{r.reserved_for_date:%Y-%m-%d}") for r in db.query(ToolReservation).filter(
            ToolReservation.event_id == event_id, ToolReservation.status == "active")]


# ── Stock ─────────────────────────────────────────────────────────────

def test_simultaneous_requests_take_the_stock_once(tmp_path):
    """The dashboard asks five things at once; each used to deduct the same event."""
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"check_same_thread": False, "timeout": 30})
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    with Session() as db:
        product = Product(name="p", quantity_in_stock=100)
        tool = Tool(name="t", quantity_in_stock=50)
        db.add_all([product, tool])
        db.flush()
        db.add(Event(name="race", event_category="x", menu_type="m", guest_count=5, status="מאושר",
                     date=datetime.now() - timedelta(days=2),
                     stock_plan={"products": {str(product.id): 30}, "tools": {str(tool.id): 7}, "warnings": []}))
        db.commit()
    barrier, errors = threading.Barrier(6), []

    def request():
        with Session() as db:
            barrier.wait()
            try:
                EventService(db).complete_past_approved_events()
            except Exception as e:  # noqa: BLE001 - reported below
                errors.append(e)

    threads = [threading.Thread(target=request) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    with Session() as db:
        assert db.query(Product).one().quantity_in_stock == 70
        assert db.query(Tool).one().quantity_in_stock == 43
        assert db.query(Event).one().status == "הסתיים"
    engine.dispose()


def test_returned_stock_does_not_go_down_again_by_itself(client):
    event, product = event_with_stock(client, "held", date=day(1))
    approve(client, event["id"])
    usual = assert_ok(client.get("/api/app-settings/stock-deduction"), 200)
    assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "before", "hours": 100}), 200)
    try:
        client.get("/api/events")
        assert stock(client, product) == 990
        assert_ok(client.post(f"/api/events/{event['id']}/restore-stock"), 200)
        client.get("/api/events")
        assert stock(client, product) == 1000
        assert_ok(client.post(f"/api/events/{event['id']}/deduct-stock"), 200)
        assert stock(client, product) == 990
        refused(client.post(f"/api/events/{event['id']}/deduct-stock"), 400)
        assert stock(client, product) == 990
    finally:
        client.put("/api/app-settings/stock-deduction", json={"mode": usual["mode"], "hours": usual["hours"]})


@pytest.mark.parametrize("give_back, expected", [(True, 1000), (False, 990)])
def test_delete_can_return_the_stock(client, give_back, expected):
    event, product = event_with_stock(client, f"delete-{give_back}", date=day(1))
    approve(client, event["id"])
    assert_ok(client.post(f"/api/events/{event['id']}/deduct-stock"), 200)
    assert_ok(client.delete(f"/api/events/{event['id']}?restore_stock={str(give_back).lower()}"), 200)
    assert stock(client, product) == expected


def test_approval_counts_what_other_events_will_take(client):
    first, product = event_with_stock(client, "promise-1", guests=600, date=day(20))
    approve(client, first["id"])
    second = create_event(client, name="promise-2", guest_count=600, date=day(25))
    empty = assert_ok(client.get(f"/api/events/{second['id']}/approval-check"), 200)
    assert any("לא נבחרו מנות" in m for m in empty["timing_messages"])
    dish_id = assert_ok(client.get(f"/api/events/{first['id']}"), 200)["dishes"][0]["dish_id"]
    assert_ok(client.post(f"/api/events/{second['id']}/dishes", json={"dish_id": dish_id, "quantity": 600}), 200, 201)
    check = assert_ok(client.get(f"/api/events/{second['id']}/approval-check"), 200)
    row = next(r for r in check["food_shortages"] if r["name"] == product["name"])
    assert (row["available"], row["shortage"]) == (400, 200)


# ── Reservations ──────────────────────────────────────────────────────

def test_reservations_follow_the_event(client):
    tool = create_tool(client, name="reserve-real", quantity_in_stock=20)
    event = create_event(client, name="reserve", date=day(40))
    approve(client, event["id"])
    # A tool added after the approval is reserved too.
    assert_ok(client.put(f"/api/events/{event['id']}/calculations/manual-tools", json={
        "rows": [{"tool_id": tool["id"], "quantity": 15, "is_reusable": True}]}), 200)
    assert (15, day(40)[:10]) in reservations(event["id"])
    # The date moves: so does the reservation, and a clash on the new day is said.
    other = create_event(client, name="reserve-other", date=day(45))
    assert_ok(client.put(f"/api/events/{other['id']}/calculations/manual-tools", json={
        "rows": [{"tool_id": tool["id"], "quantity": 10, "is_reusable": True}]}), 200)
    approve(client, other["id"])
    moved = assert_ok(client.put(f"/api/events/{event['id']}", json={"date": day(45)}), 200)
    assert {d for _, d in reservations(event["id"])} == {day(45)[:10]}
    assert any("בתאריך החדש" in w and "reserve-real (חסר 5)" in w for w in moved["warnings"])
    # A deleted event keeps nothing.
    assert_ok(client.delete(f"/api/events/{event['id']}"), 200)
    assert reservations(event["id"]) == []


def test_completed_event_is_closed_for_dates_and_tools(client):
    event = create_event(client, name="closed", date=day(3))
    approve(client, event["id"])
    assert_ok(client.patch(f"/api/events/{event['id']}/status", json={"status": "הסתיים"}), 200)
    refused(client.put(f"/api/events/{event['id']}", json={"date": day(9)}), 400)
    refused(client.put(f"/api/events/{event['id']}/calculations/manual-tools", json={"rows": []}), 400)
    assert_ok(client.put(f"/api/events/{event['id']}", json={"notes": "ok"}), 200)


def test_merged_tool_keeps_the_events_record(client):
    keep = create_tool(client, name="merge-keep", sub_category="חד פעמי", quantity_in_stock=100)
    gone = create_tool(client, name="merge-gone", sub_category="חד פעמי", quantity_in_stock=100)
    event = create_event(client, name="merge", date=day(2))
    assert_ok(client.put(f"/api/events/{event['id']}/calculations/manual-tools", json={
        "rows": [{"tool_id": gone["id"], "quantity": 30, "is_reusable": False}]}), 200)
    approve(client, event["id"])
    assert_ok(client.post(f"/api/events/{event['id']}/deduct-stock"), 200)
    assert_ok(client.post(f"/api/tools/{gone['id']}/merge-into/{keep['id']}"), 200)
    assert assert_ok(client.get(f"/api/tools/{keep['id']}"), 200)["quantity_in_stock"] == 170
    assert_ok(client.post(f"/api/events/{event['id']}/restore-stock"), 200)
    assert assert_ok(client.get(f"/api/tools/{keep['id']}"), 200)["quantity_in_stock"] == 200


# ── Events ────────────────────────────────────────────────────────────

def test_event_fields_can_be_emptied(client):
    event = create_event(client, name="clear", date=day(30, 18), event_time="18:00", address="רחוב 1", city="עיר")
    saved = assert_ok(client.put(f"/api/events/{event['id']}", json={"event_time": None, "address": None, "city": None}), 200)
    assert (saved["event_time"], saved["address"], saved["city"]) == (None, None, None)
    assert saved["date"].endswith("T12:00:00")
    refused(client.put(f"/api/events/{event['id']}", json={"name": None}))
    refused(client.put(f"/api/events/{event['id']}", json={"status": "הסתיים"}))


def test_deleting_the_main_meal_keeps_the_others(client):
    main = create_event(client, name="meals")
    second = assert_ok(client.post(f"/api/events/{main['id']}/meals", json={"menu_type": "qa-menu", "guest_count": 20}), 200, 201)
    third = assert_ok(client.post(f"/api/events/{main['id']}/meals", json={"menu_type": "qa-menu", "guest_count": 30}), 200, 201)
    assert "הסעודות האחרות נשארו" in assert_ok(client.delete(f"/api/events/{main['id']}"), 200)["message"]
    left = assert_ok(client.get(f"/api/events/{third['id']}"), 200)
    assert {m["id"] for m in left["meals"]} == {second["id"], third["id"]}


def test_kosher_change_is_said(client):
    dairy, meat = create_product(client, name="k-dairy", kosher_type="חלבי"), create_product(client, name="k-meat", kosher_type="בשרי")
    dish = create_dish(client, name="k-dish", kosher_type="פרווה")
    event = create_event(client, name="kosher")  # qa-menu is a meat menu
    assert_ok(client.post(f"/api/events/{event['id']}/dishes", json={"dish_id": dish["id"], "quantity": 1}), 200, 201)
    assert_ok(client.put(f"/api/dishes/{dish['id']}", json={"kosher_type": "חלבי"}), 200)
    assert any("כשרות" in w and "k-dish" in w for w in assert_ok(client.get(f"/api/events/{event['id']}"), 200)["warnings"])
    assert assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["kosher_warning"] is None
    for product in (dairy, meat):
        assert_ok(client.post(f"/api/dishes/{dish['id']}/ingredients", json={"product_id": product["id"], "quantity": 1, "unit": 'ק"ג'}), 200, 201)
    assert "בשרי" in assert_ok(client.get(f"/api/dishes/{dish['id']}"), 200)["kosher_warning"]
    refused(client.put(f"/api/dishes/{dish['id']}", json={"kosher_type": "אחר"}))


# ── Menus and products ────────────────────────────────────────────────

def test_menu_names_are_unique_and_reusable_after_delete(client):
    first = assert_ok(client.post("/api/menus", json={"name": "ערב מיוחד"}), 201)
    assert "כבר קיים תפריט" in refused(client.post("/api/menus", json={"name": " ערב  מיוחד "}), 409)
    other = assert_ok(client.post("/api/menus", json={"name": "ערב אחר"}), 201)
    refused(client.put(f"/api/menus/{other['id']}", json={"name": "ערב מיוחד"}), 409)
    # Renamed: its old name still belongs to the events registered under it.
    assert_ok(client.put(f"/api/menus/{first['id']}", json={"name": "ערב חדש"}), 200)
    assert "השם הקודם" in refused(client.post("/api/menus", json={"name": "ערב מיוחד"}), 409)
    assert_ok(client.delete(f"/api/menus/{first['id']}"), 200, 204)
    again = assert_ok(client.post("/api/menus", json={"name": "ערב מיוחד"}), 201)
    assert again["name"] == "ערב מיוחד"


def test_menu_values_are_checked(client):
    menu = assert_ok(client.post("/api/menus", json={"name": "בדיקת ערכים"}), 201)
    for change in ({"base_price_per_guest": -1}, {"min_guests": -5}, {"kosher_type": "אחר"}, {"name": None}):
        refused(client.put(f"/api/menus/{menu['id']}", json=change))


def test_typed_product_price_is_kept(client):
    product = create_product(client, name="price", package_quantity=1, price_per_unit=10, estimated_price=10)
    # The form sends every field back, with only the shown price changed.
    saved = assert_ok(client.put(f"/api/products/{product['id']}", json={"price_per_unit": 10, "estimated_price": 99}), 200)
    assert (saved["estimated_price"], saved["price_per_unit"]) == (99, None)
    assert assert_ok(client.get(f"/api/products/{product['id']}"), 200)["estimated_price"] == 99
    saved = assert_ok(client.put(f"/api/products/{product['id']}", json={"estimated_price": None}), 200)
    assert saved["estimated_price"] is None


# ── Documents, backup, report script ──────────────────────────────────

def test_table_setting_text_follows_the_menu(client):
    from app.models.menu import MenuTemplate
    from app.services.table_setting_service import TableSettingService
    with TestingSession() as db:
        menu = MenuTemplate(name="setting-text", menu_type="setting-text", is_tray_menu=False, tablecloth_profile="regular")
        db.add(menu)
        db.flush()
        event = type("E", (), {"id": 0, "is_real_dishes": False, "menu_type": "setting-text", "is_morning_split": False})()
        ctx = {"template": menu, "is_sweet": False}
        docs, sets = EventDocumentsService(db), TableSettingService(db)
        assert docs._setting_text(event, ctx) is None  # the standard text of Settings
        menu.disposable_setting_id = sets.create({"name": "text", "group": "disposable", "items": [
            {"name": "צלחת גדולה", "quantity": 1}, {"name": "כוס", "quantity": 2}, {"name": "סכין", "quantity": 0}]})["id"]
        assert docs._setting_text(event, ctx) == "לכל מקום: צלחת גדולה + 2 כוס"
        db.flush()
        menu.is_tray_menu = True
        assert "לא עורכים שולחן" in docs._setting_text(event, ctx)


def test_plain_print_is_a_pdf(client):
    event, _ = event_with_stock(client, "plain")
    for path in ("waiter-pdf", "catering-pdf", "delivery-sheet/pdf", "return-sheet/pdf"):
        color, plain = (client.get(f"/api/events/{event['id']}/{path}{q}") for q in ("", "?plain=true"))
        assert (color.status_code, plain.status_code) == (200, 200)
        assert plain.content.startswith(b"%PDF") and len(plain.content) < len(color.content)


def test_daily_backup_once_a_day_and_old_ones_removed(tmp_path):
    source = tmp_path / "planmyevents.db"
    with sqlite3.connect(source) as conn:
        conn.execute("CREATE TABLE a (x)")
        conn.execute("INSERT INTO a VALUES (5)")
    url = f"sqlite:///{source}"
    by_hand = tmp_path / "backups" / "planmyevents_backup_20200101_000000.db"
    first = daily_backup(url, datetime(2026, 1, 1))
    by_hand.write_bytes(b"mine")
    assert daily_backup(url, datetime(2026, 1, 1, 23)) is None
    with sqlite3.connect(first) as conn:
        assert conn.execute("SELECT x FROM a").fetchone() == (5,)
    AUTO_KEEP = DEFAULTS["general"]["backups_kept"]
    for n in range(2, AUTO_KEEP + 3):
        daily_backup(url, datetime(2026, 1, n))
    left = sorted(p.name for p in (tmp_path / "backups").glob("auto_*.db"))
    assert len(left) == AUTO_KEEP and left[0] == "auto_20260103.db" and by_hand.exists()
    assert daily_backup("sqlite://") is None


def test_double_deduction_report():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, entity_type, entity_id, details, created_at)")
    conn.execute("CREATE TABLE events (id, name, date, stock_plan)")
    conn.execute("CREATE TABLE products (id, name)")
    conn.execute("CREATE TABLE tools (id, name)")
    conn.execute("INSERT INTO products VALUES (3, 'קמח')")
    conn.executemany("INSERT INTO events VALUES (?, ?, '2026-12-20', ?)",
                     [(1, "כפול", json.dumps({"deducted": {"products": {"3": 5}}})), (2, "תקין", None)])
    taken, back = json.dumps({"stock_deducted": True}), json.dumps({"restored_stock": {"3": 5}})
    conn.executemany("INSERT INTO audit_logs (entity_type, entity_id, details) VALUES ('event', ?, ?)",
                     [(1, taken), (1, "null"), (1, taken), (2, taken), (2, back), (2, taken)])
    assert find(conn) == [{"id": 1, "name": "כפול", "date": "2026-12-20", "extra": 1, "items": ["קמח"]}]


def test_inventory_counts_items_per_category(client):
    create_product(client, name="count-me")
    with TestingSession() as db:
        summary = DashboardService(db).get_inventory_summary()
        assert sum(row["item_count"] for row in summary["value_by_category"]) == summary["total_products"]
