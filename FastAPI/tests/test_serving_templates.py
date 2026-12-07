"""Serving templates in Settings, dish type defaults and auto quantities (user 2026-12-07)."""
import pytest
from fastapi import HTTPException

from tests.test_serving_alternatives import setup  # noqa: F401 - fixture reuse
from app.models.tool import Tool
from app.services.event_calculation_service import EventCalculationService
from app.services.serving_template_service import ServingTemplateService, WORKBOOK_TEMPLATES
from app.routers.dishes import update_serving_set, get_serving_sets
from app.schemas.calculation import DishServingSetCreate


def _serving(db, event):
    return {r.name: r.quantity for r in EventCalculationService(db).summarize(event).tool_requirements if r.source_type == "serving"}


def _template(db, tool, mode="central", kind="disposable"):
    spoon = Tool(name="כף יפה")
    db.add(spoon); db.flush()
    return ServingTemplateService(db).create({"name": "אובל + כף", "serving_mode": mode, "items": [
        {"tool_id": tool.id, "dishware_type": kind}, {"tool_id": spoon.id, "dishware_type": kind}]})


def test_linked_template_auto_quantity_and_live_edit(setup):
    db, menu, dish, tool, event, ed = setup  # sweet menu, 81 guests → 41 places → 6 groups of 8
    template = _template(db, tool)
    ServingTemplateService(db).apply_to_dish(dish.id, template["id"])
    assert _serving(db, event) == {"אובל": 6, "כף יפה": 6}
    # Editing the template in Settings changes every linked dish.
    svc = ServingTemplateService(db)
    svc.update(template["id"], {"name": "אובל בלבד", "serving_mode": "personal", "items": [{"tool_id": tool.id, "dishware_type": "disposable"}]})
    assert _serving(db, event) == {"אובל": 41}
    sets = get_serving_sets(dish.id, db)
    assert sets[0]["template_name"] == "אובל בלבד" and [i["name"] for i in sets[0]["items"]] == ["אובל"]


def test_apply_refuses_duplicate_mode_and_custom_edit_unlinks(setup):
    db, menu, dish, tool, event, ed = setup
    template = _template(db, tool)
    created = ServingTemplateService(db).apply_to_dish(dish.id, template["id"])
    with pytest.raises(HTTPException):
        ServingTemplateService(db).apply_to_dish(dish.id, template["id"])
    updated = update_serving_set(dish.id, created[0].id, DishServingSetCreate(
        name="משלי", dishware_type="disposable", serving_mode="central", is_default=True,
        items=[dict(tool_id=tool.id, quantity=1, quantity_basis="auto")]), db)
    assert updated.template_id is None
    assert _serving(db, event) == {"אובל": 6}


def test_dish_type_default_used_only_without_own_sets(setup):
    db, menu, dish, tool, event, ed = setup
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    svc.set_dish_type_defaults([{"dish_type": "מנה ראשונה", "template_id": template["id"]}])
    assert _serving(db, event) == {}  # dish has no type yet
    dish.dish_type = "מנה ראשונה"; db.commit()
    assert _serving(db, event) == {"אובל": 6, "כף יפה": 6}
    # Real dishes: the template has no real tools → nothing, never the disposable ones.
    event.is_real_dishes = True; db.commit()
    assert _serving(db, event) == {}


def test_delete_template_removes_links(setup):
    db, menu, dish, tool, event, ed = setup
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    svc.apply_to_dish(dish.id, template["id"])
    svc.set_dish_type_defaults([{"dish_type": "סלט", "template_id": template["id"]}])
    svc.delete(template["id"])
    assert get_serving_sets(dish.id, db) == []
    assert all(row["template_id"] is None for row in svc.dish_type_defaults())


def test_validation_requires_inventory_tools(setup):
    db, *_ = setup
    with pytest.raises(HTTPException):
        ServingTemplateService(db).create({"name": "x", "serving_mode": "central", "items": [{"tool_id": 999, "dishware_type": "real"}]})
    with pytest.raises(HTTPException):
        ServingTemplateService(db).create({"name": "x", "serving_mode": "central", "items": []})


def test_workbook_import_is_repeatable_and_reuses_tools(setup):
    db, *_ = setup
    db.add(Tool(name="כף יפה — חד פעמי", sub_category="חד פעמי")); db.commit()
    svc = ServingTemplateService(db)
    first = svc.import_workbook()
    assert first["templates_created"] == len(WORKBOOK_TEMPLATES)
    again = svc.import_workbook()
    assert again["templates_created"] == 0 and again["tools_created"] == 0
    assert db.query(Tool).filter(Tool.name == "כף יפה — חד פעמי").count() == 1
    soup = next(t for t in svc.list() if t["name"].startswith("מרק"))
    assert soup["serving_mode"] == "personal"
    assert {i["quantity_basis"] for i in soup["items"]} == {"auto", "serving_group"}
