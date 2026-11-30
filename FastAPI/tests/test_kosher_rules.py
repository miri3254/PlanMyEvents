"""Kosher compatibility between menus and dishes (user decision 2026-11-30)."""

import app.models  # noqa: F401 - registers all SQLAlchemy models
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.enums import KosherType
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.kosher_rules import is_dish_allowed_in_menu
from tests import test_deep_crud_flows as deep

engine_test = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine_test)


def override_get_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine_test)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine_test)


@pytest.mark.parametrize(
    "menu,dish,allowed",
    [
        ("חלבי", "חלבי", True), ("חלבי", "פרווה", True), ("חלבי", "בשרי", False),
        ("בשרי", "בשרי", True), ("בשרי", "פרווה", True), ("בשרי", "חלבי", False),
        ("בשרי", "DAIRY", False), ("חלבי", "PARVE", True),
        ("פרווה", "בשרי", False), ("פרווה", "חלבי", False), ("פרווה", "פרווה", True),
        (None, "בשרי", True),
        ("בשרי", None, True),
    ],
)
def test_compatibility_matrix(menu, dish, allowed):
    assert is_dish_allowed_in_menu(menu, dish) is allowed


def _category(client, template):
    return deep.assert_ok(
        client.post("/api/menus/categories", json={"template_id": template["id"], "name": "cat", "name_hebrew": "קטגוריה", "display_order": 1}),
        201,
    )


def test_menu_mapping_blocks_mismatch(client):
    dairy_menu = deep.create_menu_template(client, "kosher-dairy-menu", kosher_type=KosherType.DAIRY.value)
    category = _category(client, dairy_menu)
    meat = deep.create_dish(client, "kosher-meat-dish", kosher_type=KosherType.MEAT.value)
    parve = deep.create_dish(client, "kosher-parve-dish", kosher_type=KosherType.PARVE.value)

    blocked = client.post("/api/menus/dish-mappings", json={"dish_id": meat["id"], "category_id": category["id"]})
    assert blocked.status_code == 400
    assert "חלבי" in blocked.text

    deep.assert_ok(client.post("/api/menus/dish-mappings", json={"dish_id": parve["id"], "category_id": category["id"]}), 201)


def test_event_blocks_new_mismatched_dish(client):
    meat_menu = deep.create_menu_template(client, "kosher-meat-menu", kosher_type=KosherType.MEAT.value)
    event = deep.create_event(client, "kosher-event", menu_type=meat_menu["menu_type"])
    dairy = deep.create_dish(client, "kosher-dairy-dish", kosher_type=KosherType.DAIRY.value)
    parve = deep.create_dish(client, "kosher-parve-dish-2", kosher_type=KosherType.PARVE.value)

    blocked = client.post(f"/api/events/{event['id']}/dishes", json={"dish_id": dairy["id"], "quantity": 1})
    assert blocked.status_code == 400
    deep.assert_ok(client.post(f"/api/events/{event['id']}/dishes", json={"dish_id": parve["id"], "quantity": 1}), 200, 201)
