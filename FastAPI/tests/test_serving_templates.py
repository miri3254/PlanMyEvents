"""Serving templates in Settings, dish type defaults and auto quantities (user 2026-12-07)."""
import pytest
from fastapi import HTTPException

from tests.test_serving_alternatives import setup  # noqa: F401 - fixture reuse
from app.models.tool import Tool
from app.services.calculation_config import CalculationConfigService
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
    # The dish linked it for central serving and keeps that mode (user 2026-12-09).
    assert _serving(db, event) == {"אובל": 6}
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
    svc.set_dish_type_defaults([{"dish_type": "מנה ראשונה", "central_template_id": template["id"]}])
    assert _serving(db, event) == {}  # dish has no type yet
    dish.dish_type = "מנה ראשונה"; db.commit()
    assert _serving(db, event) == {"אובל": 6, "כף יפה": 6}
    # Real dishes: the template has no real tools → nothing, never the disposable ones.
    event.is_real_dishes = True; db.commit()
    assert _serving(db, event) == {}


def test_guests_per_table_in_settings_changes_the_shared_tools_only(setup):
    """User 2026-12-30: the number of guests at a table is edited in Settings; central tools must follow it."""
    db, menu, dish, tool, event, ed = setup  # sweet menu, 81 guests → 41 places
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    svc.set_dish_mode(dish.id, "central", template["id"])
    svc.set_dish_mode(dish.id, "personal", template["id"])
    for per_table, tables in ((8, 6), (10, 5), (12, 4)):
        config = CalculationConfigService(db).get()
        config["tables"]["guests_per_table"] = per_table
        CalculationConfigService(db).save(config)
        ed.serving_mode = "central"; db.commit()
        assert _serving(db, event) == {"אובל": tables, "כף יפה": tables}
        ed.serving_mode = "personal"; db.commit()
        assert _serving(db, event) == {"אובל": 41, "כף יפה": 41}


def test_quantity_of_a_kit_tool_and_zero_means_none(setup):
    db, menu, dish, tool, event, ed = setup  # 6 set tables
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    svc.apply_to_dish(dish.id, template["id"])
    items = [{key: item[key] for key in ("tool_id", "dishware_type", "quantity", "quantity_basis")} for item in template["items"]]
    items[0]["quantity"] = 2
    items[1]["quantity"] = 0
    saved = svc.update(template["id"], {"name": "אובל + כף", "serving_mode": "central", "items": items})
    assert [item["quantity"] for item in saved["items"]] == [2, 0]
    assert _serving(db, event) == {"אובל": 12}


def test_delete_template_removes_links(setup):
    db, menu, dish, tool, event, ed = setup
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    svc.apply_to_dish(dish.id, template["id"])
    svc.set_dish_type_defaults([{"dish_type": "סלט", "central_template_id": template["id"]}])
    svc.delete(template["id"])
    assert get_serving_sets(dish.id, db) == []
    assert all(row["central_template_id"] is None for row in svc.dish_type_defaults())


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


def test_autofill_types_from_menu_then_name_and_defaults_idempotent(setup):
    from app.models.dish import Dish
    from app.models.menu import MenuCategory, DishMenuMapping
    from app.models.calculation import DishTypeServingTemplate
    db, menu, dish, tool, event, ed = setup  # dish "בלינצס", no menu link → by name: מנה ראשונה
    salads = MenuCategory(template_id=menu.id, name="c1", name_hebrew="סלטים", display_order=1)
    sides = MenuCategory(template_id=menu.id, name="c2", name_hebrew="לחמים ותוספות", display_order=2)
    hummus = Dish(name="מנה מיוחדת")              # name says nothing; menu says salad
    rice = Dish(name="אורז אגוזים וחמוציות")      # linked to a side category
    typed = Dish(name="עוגת גבינה", dish_type="סלט")  # a user choice is never overwritten
    unknown = Dish(name="משהו אחר")
    db.add_all([salads, sides, hummus, rice, typed, unknown]); db.flush()
    db.add_all([DishMenuMapping(dish_id=hummus.id, category_id=salads.id), DishMenuMapping(dish_id=rice.id, category_id=sides.id)])
    db.commit()
    svc = ServingTemplateService(db)
    stats = svc.autofill()
    db.refresh(dish); db.refresh(hummus); db.refresh(rice); db.refresh(typed)
    assert (hummus.dish_type, rice.dish_type, dish.dish_type, typed.dish_type) == ("סלט", "תוספת", "מנה ראשונה", "סלט")
    assert stats["by_menu"] == 2 and stats["by_name"] == 1 and stats["unknown"] == ["משהו אחר"]
    assert set(stats["defaults_set"]) == {"המוציא", "מנה ראשונה", "מנה עיקרית", "תוספת", "קינוח"}
    # The default now drives the first course's tools (personal plate + fork per set place: 41).
    assert _serving(db, event) == {"צלחת שקופה פשוטה — חד פעמי": 41, "מזלג פשוט — חד פעמי": 41}
    again = svc.autofill()
    assert again["by_menu"] == again["by_name"] == 0 and again["defaults_set"] == [] and again["templates_created"] == 0
    assert db.query(DishTypeServingTemplate).count() == 5


def test_name_rules_head_word_wins():
    from app.services.serving_template_service import _match, NAME_TYPE_RULES, CATEGORY_TYPE_RULES
    assert _match("צ'ולנט בשרי", NAME_TYPE_RULES, head_first=True) == "תוספת"
    assert _match("סיגרי פילו וחלבה", NAME_TYPE_RULES, head_first=True) == "תוספת"
    assert _match("אורז אגוזים וחמוציות", NAME_TYPE_RULES, head_first=True) == "תוספת"
    assert _match("חזה עוף ממולא", NAME_TYPE_RULES, head_first=True) == "מנה עיקרית"
    assert _match("לחמים ותוספות", CATEGORY_TYPE_RULES) == "תוספת"


def test_type_defaults_per_mode_and_fallback_note(setup):
    db, menu, dish, tool, event, ed = setup
    central = _template(db, tool)
    personal = ServingTemplateService(db).create({"name": "צלחת אישית", "serving_mode": "personal",
                                                  "items": [{"tool_id": tool.id, "dishware_type": "disposable"}]})
    svc = ServingTemplateService(db)
    dish.dish_type = "מנה ראשונה"
    svc.set_dish_type_defaults([{"dish_type": "מנה ראשונה", "central_template_id": central["id"]}])
    ed.serving_mode = "personal"; db.commit()
    calc = EventCalculationService(db)
    warnings = []
    rows = calc._calculate_serving_sets(event, None, [], warnings)
    assert {r.name: r.quantity for r in rows} == {"אובל": 6, "כף יפה": 6} and warnings  # central used, with a note
    svc.set_dish_type_defaults([{"dish_type": "מנה ראשונה", "personal_template_id": personal["id"]}])
    assert svc.dish_type_defaults()[[r["dish_type"] for r in svc.dish_type_defaults()].index("מנה ראשונה")] == {
        "dish_type": "מנה ראשונה", "personal_template_id": personal["id"], "central_template_id": central["id"]}
    warnings = []
    assert {r.name: r.quantity for r in calc._calculate_serving_sets(event, None, [], warnings)} == {"אובל": 41}
    assert not warnings


def test_dish_mode_choice_customize_and_clear(setup):
    db, menu, dish, tool, event, ed = setup
    template = _template(db, tool)
    svc = ServingTemplateService(db)
    rows = svc.set_dish_mode(dish.id, "central", template["id"])
    assert {r.dishware_type for r in rows} == {"disposable", "real"} and all(r.template_id for r in rows)
    assert _serving(db, event) == {"אובל": 6, "כף יפה": 6}
    own = svc.customize_dish_mode(dish.id, "central")
    assert all(r.template_id is None for r in own)
    assert len(next(r for r in own if r.dishware_type == "disposable").items) == 2
    assert _serving(db, event) == {"אובל": 6, "כף יפה": 6}  # same tools, now the dish's own copy
    svc.set_dish_mode(dish.id, "central", None)
    assert get_serving_sets(dish.id, db) == [] and _serving(db, event) == {}
