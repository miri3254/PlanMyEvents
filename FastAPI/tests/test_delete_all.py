"""Emptying one table, or the whole system (user 2026-12-30)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db import upgrade
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.delete_all_service import SETTINGS_TABLES, _without_links
from tests.test_deep_crud_flows import assert_ok, create_dish, create_product
from tests.test_retest_findings_2026_12_26 import approve, event_with_stock, stock


@pytest.fixture
def client(tmp_path):
    """A database file, as in the real system, so the backups are real too."""
    engine = create_engine(f"sqlite:///{tmp_path / 'data.db'}", connect_args={"check_same_thread": False})
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys = ON"))
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)

    def override():
        db = session()
        try:
            yield db
        finally:
            db.close()

    before = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        c.folder = tmp_path
        yield c
    if before:
        app.dependency_overrides[get_db] = before
    else:
        app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _names(client, table):
    return {row["name"] for row in assert_ok(client.get(f"/api/{table}"), 200)["items"]}


def _preview(client, kind):
    return assert_ok(client.get(f"/api/delete-all/{kind}"), 200)


def _delete(client, kind, **body):
    return assert_ok(client.post(f"/api/delete-all/{kind}", json=body), 200)


def _backups(client):
    return sorted(f.name for f in client.folder.glob("backups/before_delete_*.db"))


def test_what_is_in_use_stays_until_its_user_is_deleted(client):
    used, free = create_product(client, name="בשימוש"), create_product(client, name="פנוי")
    create_dish(client, name="מנה", ingredients=[{"product_id": used["id"], "quantity": 1, "unit": used["unit"]}])
    seen = _preview(client, "products")
    assert seen["count"] == 1 and [row["name"] for row in seen["kept"]] == ["בשימוש"] and "מנה" in seen["kept"][0]["used_in"]
    assert _names(client, "products") == {"בשימוש", "פנוי"} and not _backups(client)  # looking changes nothing
    done = _delete(client, "products")
    assert done["deleted"] == 1 and _names(client, "products") == {"בשימוש"} and _backups(client) == [done["backup"]]
    assert _delete(client, "dishes")["deleted"] == 1
    assert _delete(client, "products")["deleted"] == 1 and not _names(client, "products")
    assert _delete(client, "products") == {"deleted": 0, "kept": [], "backup": None}  # nothing to delete, no backup
    assert len(_backups(client)) == 3


@pytest.mark.parametrize("give_back", [True, False])
def test_deleting_all_events_returns_stock_only_when_asked(client, give_back):
    row, product = event_with_stock(client, "delete-all", guests=50)
    before = stock(client, product)
    approve(client, row["id"])
    assert_ok(client.post(f"/api/events/{row['id']}/deduct-stock"), 200)
    taken = stock(client, product)
    assert taken < before and _preview(client, "events")["took_stock"] == 1
    assert _delete(client, "events", restore_stock=give_back)["deleted"] == 1
    assert not assert_ok(client.get("/api/events"), 200)["items"]
    assert stock(client, product) == (before if give_back else taken)


def test_sets_leave_an_empty_default(client):
    tool = assert_ok(client.post("/api/tools", json={"name": "צלחת", "category": "כלי הגשה", "sub_category": "חד פעמי"}), 201)
    sets = assert_ok(client.get("/api/table-settings"), 200)
    default = next(k for k in sets if k["group"] == "disposable")
    assert_ok(client.put(f"/api/table-settings/{default['id']}", json={"items": [{"tool_id": tool["id"], "quantity": 1}]}), 200)
    assert _preview(client, "tools")["count"] == 0 and _preview(client, "table_settings")["count"] == 1
    _delete(client, "table_settings")
    assert all(k["is_default"] and not k["items"] for k in assert_ok(client.get("/api/table-settings"), 200))
    assert _preview(client, "table_settings")["count"] == 0 and _delete(client, "tools")["deleted"] == 1


@pytest.mark.parametrize("reset", [False, True])
def test_everything(client, reset):
    row, product = event_with_stock(client, "everything", guests=50)
    assert_ok(client.put("/api/app-settings/guest-warning", json={"limit": 77}), 200)
    config = assert_ok(client.get("/api/app-settings/calculations"), 200)["config"]
    config["fixed_items"][0].update(product_id=product["id"], name=product["name"])
    assert_ok(client.put("/api/app-settings/calculations", json=config), 200)
    done = assert_ok(client.post("/api/delete-all", json={"reset_settings": reset}), 200)
    assert _backups(client) == [done["backup"]]
    for table in ("events", "dishes", "products", "tools"):
        assert not assert_ok(client.get(f"/api/{table}"), 200)["items"]
    assert (assert_ok(client.get("/api/app-settings/guest-warning"), 200)["limit"] == 77) is not reset
    if reset:  # the built-in conversions are back at once, not only after the next start
        assert assert_ok(client.get("/api/unit-conversions"), 200)["total"]
    # ids start again from 1: the row of Settings must not point at the new product
    new = create_product(client, name="מוצר אחר לגמרי")
    assert new["id"] <= product["id"]
    item = assert_ok(client.get("/api/app-settings/calculations"), 200)["config"]["fixed_items"][0]
    assert item["product_id"] is None and (item["name"] == product["name"]) is not reset


def test_no_backup_no_delete(client, monkeypatch):
    create_product(client, name="נשאר")

    def full_disk(*_):
        raise OSError("disk full")

    monkeypatch.setattr(upgrade, "backup_beside", full_disk)
    for url, body in (("/api/delete-all/products", {}), ("/api/delete-all", {"reset_settings": True})):
        assert "לא נמחק כלום" in assert_ok(client.post(url, json=body), 500)["detail"]
    assert _names(client, "products") == {"נשאר"}


def test_unknown_table_and_a_request_without_an_answer_about_settings(client):
    assert_ok(client.post("/api/delete-all/audit_logs", json={}), 404)
    assert_ok(client.post("/api/delete-all", json={}), 422)


def test_links_and_settings_tables():
    payload = {"a": [{"product_id": 1, "dish_ids": [1, 2]}, {"product_id": 2}], "n": 5}
    assert _without_links(payload, "product_id", {1}) == {"a": [{"product_id": None, "dish_ids": [1, 2]}, {"product_id": 2}], "n": 5}
    assert _without_links(payload, "dish_id", {1})["a"][0]["dish_ids"] == [2]
    assert _without_links(payload, "dish_id", None)["a"][0]["dish_ids"] == []
    assert SETTINGS_TABLES <= set(Base.metadata.tables)
