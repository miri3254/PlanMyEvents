"""Per-guest tool sets, tray spares and two dishware kinds only (user 2026-12-27)."""
import json
import sqlite3

import pytest
from alembic import command
from sqlalchemy import create_engine, text

from app.db import upgrade
from app.schemas.event import EventCreate, EventUpdate
from tests.test_deep_crud_flows import assert_ok, client, create_event, create_tool, ensure_menu  # noqa: F401


def kinds(client, group):
    return [k for k in assert_ok(client.get("/api/table-settings"), 200) if k["group"] == group]


def tools_of(client, event_id, source):
    summary = assert_ok(client.get(f"/api/events/{event_id}/calculations/summary"), 200)
    return {r["name"]: r["quantity"] for r in summary["tool_requirements"] if r["source_type"] == source}, summary["warnings"]


@pytest.fixture
def empty_defaults(client):
    yield
    for group in ("disposable", "real", "tray"):
        client.put(f"/api/table-settings/{kinds(client, group)[0]['id']}", json={"items": []})


def test_defaults_exist_empty_and_apply_by_dishware(client, empty_defaults):
    disposable, real = kinds(client, "disposable")[0], kinds(client, "real")[0]
    assert disposable["is_default"] and real["is_default"] and disposable["items"] == real["items"] == []
    ensure_menu(client, "ts-menu")
    paper, china = create_tool(client, name="ts-paper"), create_tool(client, name="ts-china", sub_category="אמיתי")
    e = create_event(client, name="ts-event", menu_type="ts-menu", guest_count=20, is_real_dishes=False)
    rows, warnings = tools_of(client, e["id"], "table_setting")
    assert rows == {} and any(w.startswith("עריכת שולחן") for w in warnings)
    assert_ok(client.put(f"/api/table-settings/{disposable['id']}", json={"items": [{"tool_id": paper["id"], "quantity": 2}]}), 200)
    assert_ok(client.put(f"/api/table-settings/{real['id']}", json={"items": [
        {"tool_id": china["id"], "quantity": 1, "quantity_basis": "serving_group"}]}), 200)
    assert tools_of(client, e["id"], "table_setting")[0] == {"ts-paper": 40}
    assert_ok(client.put(f"/api/events/{e['id']}", json={"is_real_dishes": True, "dishware_type": "כלים אמיתיים"}), 200)
    assert tools_of(client, e["id"], "table_setting")[0] == {"ts-china": 3}  # 20 places = 3 groups of 8


def test_menu_can_use_another_kind_and_falls_back_when_it_is_deleted(client, empty_defaults):
    menu_name = "ts-kind-menu"
    ensure_menu(client, menu_name)
    menu = assert_ok(client.get(f"/api/menus/by-type/{menu_name}"), 200)
    a, b = create_tool(client, name="ts-a"), create_tool(client, name="ts-b")
    default = kinds(client, "disposable")[0]
    client.put(f"/api/table-settings/{default['id']}", json={"items": [{"tool_id": a["id"], "quantity": 1}]})
    kind = assert_ok(client.post("/api/table-settings", json={
        "name": "חגיגי", "group": "disposable", "items": [{"tool_id": b["id"], "quantity": 1}]}), 201)
    assert client.post("/api/table-settings", json={"name": " חגיגי ", "group": "disposable"}).status_code == 409
    assert_ok(client.put(f"/api/menus/{menu['id']}", json={"disposable_setting_id": kind["id"]}), 200)
    e = create_event(client, name="ts-kind-event", menu_type=menu_name, guest_count=10, is_real_dishes=False)
    assert tools_of(client, e["id"], "table_setting")[0] == {"ts-b": 10}
    assert next(k for k in kinds(client, "disposable") if k["id"] == kind["id"])["menu_names"] == [menu_name]
    assert client.delete(f"/api/tools/{b['id']}").status_code == 409
    assert client.delete(f"/api/table-settings/{default['id']}").status_code == 409
    assert_ok(client.delete(f"/api/table-settings/{kind['id']}"), 200)
    assert tools_of(client, e["id"], "table_setting")[0] == {"ts-a": 10}


def test_tray_menu_counts_only_its_spare_per_guest(client, empty_defaults):
    menu = assert_ok(client.post("/api/menus", json={"name": "ts-trays", "is_tray_menu": True}), 200, 201)
    plate, spare = create_tool(client, name="ts-plate"), create_tool(client, name="ts-spare")
    client.put(f"/api/table-settings/{kinds(client, 'disposable')[0]['id']}", json={"items": [{"tool_id": plate["id"], "quantity": 1}]})
    client.put(f"/api/table-settings/{kinds(client, 'tray')[0]['id']}", json={"items": [{"tool_id": spare["id"], "quantity": 1}]})
    # Sweet halves the set places, never the spares; and a tray event has no real dishware spare.
    assert_ok(client.put(f"/api/menus/{menu['id']}", json={"tablecloth_profile": "sweet"}), 200)
    e = create_event(client, name="ts-tray-event", menu_type="ts-trays", guest_count=30, is_real_dishes=True)
    assert tools_of(client, e["id"], "table_setting")[0] == {}
    assert tools_of(client, e["id"], "tray_spare")[0] == {"ts-spare": 30}
    for path in ("waiter-pdf", "catering-pdf"):
        assert client.get(f"/api/events/{e['id']}/{path}").content.startswith(b"%PDF")


def test_mixed_dishware_is_gone():
    base = {"name": "x", "menu_type": "m", "date": "2027-01-01T10:00:00"}
    assert EventCreate(**base, dishware_type="משולב").dishware_type == "חד פעמי"
    assert EventUpdate(dishware_type="mixed").dishware_type == "חד פעמי"


def test_a_new_system_has_no_ready_made_desserts():
    from app.services import dessert_rules
    assert dessert_rules.EMPTY_CONFIG["items"] == []


def _old_file(path, fill):
    """A database as the previous version left it."""
    path.parent.mkdir(exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    from app.db.base import Base
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE table_setting_kinds"))
        for field in ("disposable_setting_id", "real_setting_id", "tray_setting_id"):
            conn.execute(text(f"ALTER TABLE menu_templates DROP COLUMN {field}"))
        conn.execute(text("ALTER TABLE menu_templates ADD COLUMN table_setting_items JSON"))
        fill(conn)
    engine.dispose()
    command.stamp(upgrade._config(path), "c3d4e5f6a7b8")
    return path


def _menu(conn, id_, items, tray=0):
    conn.execute(text("INSERT INTO menu_templates (id, created_at, updated_at, is_deleted, menu_type, name, tablecloth_profile, "
                      "min_guests, is_tray_menu, kosher_type, table_setting_items) VALUES (:i, '2026-01-01', '2026-01-01', 0, :n, :n, "
                      "'regular', 1, :t, 'פרווה', :s)"),
                 {"i": id_, "n": f"menu{id_}", "t": tray, "s": None if items is None else json.dumps(items)})


def test_upgrade_keeps_what_every_menu_sets(tmp_path):
    common = [{"name": "צלחת", "quantity": 1, "disposable_tool_id": 5, "real_tool_id": 6}]
    other = [{"name": "צלחת", "quantity": 1, "disposable_tool_id": 5, "real_tool_id": 7}]

    def fill(conn):
        for id_, items in ((1, other), (2, common), (3, common), (4, None), (5, [])):
            _menu(conn, id_, items)
        _menu(conn, 6, common, tray=1)
        conn.execute(text("INSERT INTO products (created_at, updated_at, is_deleted, name, unit, category, kosher_type, quantity_in_stock, "
                          "min_stock_level) VALUES ('2026-01-01', '2026-01-01', 0, 'קמח', 'KG', 'OTHER', 'PARVE', 0, 0)"))

    path = _old_file(tmp_path / "old.db", fill)
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem is None
    conn = sqlite3.connect(path)
    default = {g: (i, json.loads(items)) for i, g, items in conn.execute('SELECT id, "group", items FROM table_setting_kinds WHERE is_default')}
    assert default["disposable"][1][0]["tool_id"] == 5 and default["real"][1][0]["tool_id"] == 6 and default["tray"][1] == []
    chosen = {i: (d, r) for i, d, r in conn.execute("SELECT id, disposable_setting_id, real_setting_id FROM menu_templates")}
    assert chosen[2] == chosen[3] == chosen[4] == chosen[6] == (None, None)
    assert chosen[1][0] is None
    items = dict(conn.execute("SELECT id, items FROM table_setting_kinds"))
    assert json.loads(items[chosen[1][1]])[0]["tool_id"] == 7
    assert json.loads(items[chosen[5][0]]) == json.loads(items[chosen[5][1]]) == []  # was emptied on purpose
    payload, = conn.execute("SELECT payload FROM dessert_config").fetchone()
    assert [i["name"] for i in json.loads(payload)["items"]] == ["מוס", "פחזנייה", "טארטלטים", "מקרונים"]
    conn.close()


def test_upgrade_of_an_empty_file_adds_no_desserts(tmp_path):
    path = _old_file(tmp_path / "empty.db", lambda conn: None)
    upgrade.prepare(f"sqlite:///{path}")
    assert upgrade.problem is None
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM dessert_config").fetchone() == (0,)
    conn.close()


def test_tray_event_has_its_own_number_of_tablecloths(client):
    client.post("/api/menus", json={"name": "ts-trays", "is_tray_menu": True})
    e = create_event(client, name="ts-cloths", menu_type="ts-trays", guest_count=200, is_real_dishes=False)
    url, default = f"/api/events/{e['id']}/calculations", "/api/app-settings/tray-tablecloths"
    settings = assert_ok(client.get(f"{url}/summary"), 200)["settings"]

    def save(**changes):
        return assert_ok(client.put(f"{url}/settings", json={**settings, **changes}), 200)

    def total():
        return sum(tools_of(client, e["id"], "tablecloths")[0].values())

    assert total() == 2  # whatever the number of guests
    assert_ok(client.put(default, json={"quantity": 5}), 200)
    assert total() == 5
    save(tray_tablecloths=3)
    assert total() == 3
    save(tray_tablecloths=0)
    assert total() == 0 and client.get(f"/api/events/{e['id']}/catering-pdf").content.startswith(b"%PDF")
    save(tray_tablecloths=3, tablecloth_split={"rows": [{"shape": "round", "quantity": 1, "mode": "replace"}]})
    assert tools_of(client, e["id"], "tablecloths")[0] == {"מפות מלבן": 3}  # one kind only, rows of other kinds do not count
    save(tray_tablecloths=3, table_shape="round")
    assert tools_of(client, e["id"], "tablecloths")[0] == {"מפות עגול": 3}
    save(tray_tablecloths=None)
    assert total() == 5  # back to the default
    menu = next(m for m in assert_ok(client.get("/api/menus"), 200) if m["is_tray_menu"] and m["menu_type"] == e["menu_type"])
    menu_url = f"/api/menus/{menu['id']}"
    assert assert_ok(client.put(menu_url, json={"tray_tablecloths": 4}), 200)["tray_tablecloths"] == 4
    assert total() == 4  # the number of the menu comes before Settings
    save(tray_tablecloths=1)
    assert total() == 1  # and the number of the event before both
    save(tray_tablecloths=None)
    assert client.put(menu_url, json={"tray_tablecloths": -1}).status_code == 422
    assert_ok(client.put(menu_url, json={"tray_tablecloths": None}), 200)
    assert total() == 5
    assert client.put(default, json={"quantity": -1}).status_code == 422
    assert_ok(client.put(default, json={"quantity": 2}), 200)
    regular = create_event(client, name="ts-regular", menu_type="ts-menu", guest_count=80)
    assert sum(tools_of(client, regular["id"], "tablecloths")[0].values()) == 12
