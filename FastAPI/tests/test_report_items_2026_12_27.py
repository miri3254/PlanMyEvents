"""The items the user kept from the report of 2026-12-27."""
import shutil
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import upgrade
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.event import Event
from app.models.product import Product
from app.services.backup_service import BackupService
from tests.test_deep_crud_flows import (  # noqa: F401 - shared client
    assert_ok, client, create_dish, create_event, create_product)
from tests.test_retest_findings_2026_12_26 import approve, day, event_with_stock, stock


def _put(client, event_id, code=200, **body):
    return assert_ok(client.put(f"/api/events/{event_id}", json=body), code)


def _post(client, event_id, action, code=200):
    return assert_ok(client.post(f"/api/events/{event_id}/{action}"), code)


def _event(client, event_id):
    return assert_ok(client.get(f"/api/events/{event_id}"), 200)


# ── 1. receipt: everything or nothing ─────────────────────────────────

def _row(product=None, name="", quantity=5, **over):
    return {"matched_product_id": product and product["id"], "name": name, "edited_name": name,
            "quantity": quantity, "unit_price": 1, "is_new": not product, **over}


@pytest.mark.parametrize("bad", [
    {"name": "x" * 400}, {"name": "כמות אפס", "quantity": 0}, {"name": "מחיר שלילי", "unit_price": -1},
    {"name": "לא קיים", "matched_product_id": 999999, "is_new": False}])
def test_receipt_with_a_bad_row_changes_nothing(client, bad):
    product = create_product(client, name="receipt-stock", quantity_in_stock=10)
    body = {"items": [_row(product, "receipt-stock"), _row(name="receipt-new"), {**_row(), **bad, "edited_name": bad["name"]}]}
    for _ in range(2):  # trying again adds nothing either
        detail = assert_ok(client.post("/api/receipts/inventory/bulk-update", json=body), 422)["detail"]
        assert "שורה 3" in detail and "שום מלאי לא השתנה" in detail
        assert stock(client, product) == 10
    assert not assert_ok(client.get("/api/products?search=receipt-new"), 200)["items"]


def test_receipt_adds_all_rows_also_to_negative_stock(client):
    product = create_product(client, name="receipt-below", quantity_in_stock=0)
    event, used = event_with_stock(client, "receipt-negative", guests=150)
    approve(client, event["id"])
    _post(client, event["id"], "deduct-stock")
    below = stock(client, used)
    body = {"items": [_row(product, "a"), _row(product, "a", 2.5), _row(used, "b"), _row(name=" receipt-good ")]}
    assert assert_ok(client.post("/api/receipts/inventory/bulk-update", json=body), 200) == {
        "success": True, "updated": 3, "created": 1}
    assert stock(client, product) == 7.5 and stock(client, used) == below + 5


# ── 3. two windows ────────────────────────────────────────────────────

def test_a_save_over_a_newer_version_is_refused(client):
    event = create_event(client, name="two-windows", guest_count=20)
    seen = _event(client, event["id"])["updated_at"]
    saved = _put(client, event["id"], guest_count=55, expected_updated_at=seen)
    detail = _put(client, event["id"], 409, name="שם אחר", expected_updated_at=seen)["detail"]
    assert "השתנה בינתיים" in detail
    after = _event(client, event["id"])
    assert (after["guest_count"], after["name"]) == (55, "two-windows")
    assert _put(client, event["id"], name="שם אחר", expected_updated_at=saved["updated_at"])["guest_count"] == 55


# ── 4. the event changed after its stock went down ────────────────────

def _deducted(client, name, guests=10):
    event, product = event_with_stock(client, name, guests=guests)
    approve(client, event["id"])
    _post(client, event["id"], "deduct-stock")
    return event["id"], product, stock(client, product)


def test_only_the_difference_goes_down_and_comes_back(client):
    event_id, product, after_ten = _deducted(client, "difference")
    assert _event(client, event_id)["stock_difference"] == []
    changed = _put(client, event_id, guest_count=30)
    assert any("עדכון המלאי" in w for w in changed["warnings"])
    rows = {r["name"]: r["amount"] for r in _event(client, event_id)["stock_difference"]}
    assert rows[product["name"]] == 20 and stock(client, product) == after_ten  # the sign stays, nothing moved yet

    _post(client, event_id, "update-stock")
    assert stock(client, product) == after_ten - 20 and _event(client, event_id)["stock_difference"] == []
    _post(client, event_id, "update-stock", 400)

    _put(client, event_id, guest_count=4)  # fewer guests: the rest comes back
    _post(client, event_id, "update-stock")
    assert stock(client, product) == after_ten + 6
    _post(client, event_id, "restore-stock")
    assert stock(client, product) == after_ten + 10  # exactly what was taken


def test_the_sign_stays_after_the_event_is_completed(client):
    event_id, product, before = _deducted(client, "difference-late")
    late = create_product(client, name="late-product", unit="יחידות", quantity_in_stock=100)
    dish = create_dish(client, name="late-dish", serving_size=1)
    client.post(f"/api/dishes/{dish['id']}/ingredients", json={"product_id": late["id"], "quantity": 1, "unit": "יחידות"})
    assert_ok(client.post(f"/api/events/{event_id}/dishes", json={"dish_id": dish["id"], "quantity": 10}), 200)
    assert_ok(client.patch(f"/api/events/{event_id}/status", json={"status": "הסתיים"}), 200)
    assert stock(client, late) == 100
    assert [r["name"] for r in _event(client, event_id)["stock_difference"]] == ["late-product"]
    _post(client, event_id, "update-stock")
    assert stock(client, late) == 90 and stock(client, product) == before


def test_returning_and_taking_again_leaves_no_difference(client):
    event_id, product, after = _deducted(client, "difference-restore")
    _put(client, event_id, guest_count=20)
    _post(client, event_id, "restore-stock")
    assert _event(client, event_id)["stock_difference"] == []
    _post(client, event_id, "deduct-stock")
    assert stock(client, product) == after - 10 and _event(client, event_id)["stock_difference"] == []


# ── 5 and 9. the final price ──────────────────────────────────────────

def test_a_gift_event_is_no_income(client):
    event = create_event(client, name="gift-event", guest_count=50, date=day(1))
    url = "/api/dashboard/profitability?period=month"
    assert_ok(client.patch(f"/api/events/{event['id']}/price", json={"final_price": 0}), 200)
    from app.services.dashboard_service import DashboardService
    db = next(app.dependency_overrides[get_db]())
    row = db.get(Event, event["id"])
    row.base_price_per_guest = 100
    assert DashboardService(db)._event_revenue(row) == 0
    row.final_price, row.calculated_price, row.total_price = None, None, None  # an old event without a price
    assert DashboardService(db)._event_revenue(row) == 5000
    db.rollback()
    assert client.get(url).status_code == 200


def test_the_final_price_is_locked_when_the_event_ended(client):
    event = create_event(client, name="price-lock", guest_count=10, date=day(1))
    url = f"/api/events/{event['id']}/price"
    assert_ok(client.patch(url, json={"final_price": 900}), 200)
    approve(client, event["id"])
    assert_ok(client.patch(url, json={"final_price": 950}), 200)
    assert_ok(client.patch(f"/api/events/{event['id']}/status", json={"status": "הסתיים"}), 200)
    assert "שהסתיים" in assert_ok(client.patch(url, json={"final_price": 1}), 400)["detail"]
    _put(client, event["id"], 400, final_price=1)
    _put(client, event["id"], final_price=950, notes="הערה")  # the same price is not a change
    assert _event(client, event["id"])["final_price"] == 950


# ── 2 and 6. files: restore and upgrade ───────────────────────────────

HEAD, OLD = "f2a3b4c5d6e8", "a1b2c3d4e5f6"


def _new_file(path, revision=HEAD, names=("קמח",)):
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        db.add_all([Product(name=name) for name in names])
        db.commit()
    engine.dispose()
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
    conn.execute("INSERT INTO alembic_version VALUES (?)", (revision,))
    if revision == OLD:
        conn.execute("ALTER TABLE events DROP COLUMN stock_plan")
    conn.commit()
    conn.close()
    return path


def _names(path):
    conn = sqlite3.connect(path)
    try:
        return sorted(row[0] for row in conn.execute("SELECT name FROM products"))
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def no_problem_left():
    yield
    upgrade.problem = None


def test_an_old_database_is_backed_up_and_upgraded_at_startup(tmp_path):
    path = _new_file(tmp_path / "old.db", OLD)
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem is None and upgrade.revisions(path) == [HEAD]
    assert upgrade.missing_columns(path) == [] and _names(path) == ["קמח"]
    backup, = (tmp_path / "backups").glob("before_upgrade_*.db")
    assert upgrade.revisions(backup) == [OLD]
    upgrade.prepare(f"sqlite:///{path}")  # the next start has nothing to do
    assert len(list((tmp_path / "backups").iterdir())) == 1


def test_a_failed_upgrade_keeps_the_data_and_says_so(tmp_path, monkeypatch, client):
    path = _new_file(tmp_path / "old.db", OLD)

    def half_way(config, _target):
        conn = sqlite3.connect(path)
        conn.execute("DELETE FROM products")
        conn.commit()
        conn.close()
        raise RuntimeError("stopped")

    monkeypatch.setattr(upgrade.command, "upgrade", half_way)
    upgrade.prepare(f"sqlite:///{path}")
    assert _names(path) == ["קמח"] and upgrade.revisions(path) == [OLD]
    answer = client.get("/api/events")
    assert answer.status_code == 503 and "עדכון המערכת לא הושלם" in answer.json()["detail"]
    assert client.get("/api/health").status_code == 200


def test_a_database_of_a_newer_version_is_not_touched(tmp_path):
    path = _new_file(tmp_path / "newer.db", "ffffffffffff")
    before = path.read_bytes()
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem and path.read_bytes() == before


@pytest.fixture
def restorable(tmp_path):
    """A running system on its own file, with later changes still waiting in the -wal file."""
    path = _new_file(tmp_path / "live.db", names=("ישן",))
    (tmp_path / "backups").mkdir()
    shutil.copy(path, tmp_path / "backups" / "auto_20261201.db")
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    keep = engine.raw_connection()
    keep.driver_connection.execute("PRAGMA journal_mode = WAL")
    db = sessionmaker(bind=engine, autoflush=False)()
    db.add(Product(name="חדש"))
    db.commit()
    assert (tmp_path / "live.db-wal").stat().st_size > 0
    service = BackupService(db)
    service.settings = type("S", (), {"DATABASE_URL": f"sqlite:///{path}"})()
    yield service, path
    keep.close()
    db.close()
    engine.dispose()


def test_restore_replaces_everything_and_keeps_the_present_data(restorable):
    service, path = restorable
    result = service.restore_from_list("auto_20261201.db")
    assert _names(path) == ["ישן"]
    assert _names(path.parent / "backups" / result["previous_backup"]) == ["חדש", "ישן"]
    service.restore_from_list(result["previous_backup"])  # and back again
    assert _names(path) == ["חדש", "ישן"]
    assert not list((path.parent / "backups").glob("*.partial*"))


def test_restore_of_an_older_backup_upgrades_it(restorable):
    service, path = restorable
    _new_file(path.parent / "older.db", OLD, names=("מלפני השדרוג",))
    service.restore_upload((path.parent / "older.db").read_bytes())
    assert _names(path) == ["מלפני השדרוג"] and upgrade.revisions(path) == [HEAD]


@pytest.mark.parametrize("content", [b"", b"not a database at all" * 100, "other"])
def test_a_wrong_file_changes_nothing(restorable, content, tmp_path):
    from app.utils.errors import AppException
    service, path = restorable
    if content == "other":
        conn = sqlite3.connect(tmp_path / "other.db")
        conn.execute("CREATE TABLE something (id INTEGER)")
        conn.commit()
        conn.close()
        content = (tmp_path / "other.db").read_bytes()
    with pytest.raises(AppException) as error:
        service.restore_upload(content)
    assert error.value.status_code == 422 and _names(path) == ["חדש", "ישן"]
    assert not list((path.parent / "backups").glob("*.partial*"))


@pytest.mark.parametrize("name", ["../live.db", "missing.db", "/etc/passwd", ""])
def test_restore_takes_only_files_of_the_list(restorable, name):
    from app.utils.errors import AppException
    with pytest.raises(AppException) as error:
        restorable[0].restore_from_list(name)
    assert error.value.status_code == 404


def test_two_clicks_take_the_difference_once(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"check_same_thread": False, "timeout": 20})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    previous = app.dependency_overrides.get(get_db)

    def own_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = own_db
    try:
        with TestClient(app) as c:
            event_id, product, after = _deducted(c, "difference-race")
            _put(c, event_id, guest_count=30)
            barrier, codes = threading.Barrier(5), []

            def click():
                barrier.wait()
                codes.append(c.post(f"/api/events/{event_id}/update-stock").status_code)

            threads = [threading.Thread(target=click) for _ in range(5)]
            [t.start() for t in threads]
            [t.join() for t in threads]
            assert sorted(codes) == [200, 400, 400, 400, 400] and stock(c, product) == after - 20
    finally:
        app.dependency_overrides[get_db] = previous
        engine.dispose()
