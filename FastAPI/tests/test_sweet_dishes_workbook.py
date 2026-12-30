"""Client workbook of 2026-11-08, sheets "חישוב מנות שולחן מתוק" and "חישוב כלים אמיתיים"
(user 2026-12-27: everything follows this file)."""
import pytest

from app.models.dish import Dish
from app.models.event import EventDish
from app.services.event_documents_service import EventDocumentsService
from app.services.event_service import EventService
from tests.test_calculation_config import sweet_menu
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse

# "One unit for every X guests" of the sheet; 0 = typed in the event. "צ'ולנט / תפו"א פיקנטי" is one shared row.
AMOUNTS = {"בלינצ'ס": 1.5, "סיגרים": 2, "פשטידת": 0}

SHEET = {  # D5:D16 for 250 portions, rounded up
    "בלינצ'ס שמנת": 167, "טורטיות ירקות ופירה": 84, "פילו ירקות": 84, "נודלס": 84, "אורז עם ירקות": 84,
    "קוגל איטריות": 84, "קוגל תפוחי אדמה": 84, "סיגרים": 125, "פשטידת קישואים": 0, "צ'ולנט": 84,
}


def _sweet(db, names, guests=250):
    e = event(db, guests, "שולחן מתוק")
    dishes = {}
    for name in names:
        dishes[name] = dish = Dish(name=name, serving_size=1)
        db.add(dish)
        db.flush()
        db.add(EventDish(event_id=e.id, dish_id=dish.id, quantity=guests))
    _, _, rows = sweet_menu(db, {dish: None if "סלט" in name else next((x for key, x in AMOUNTS.items() if key in name), 3)
                                 for name, dish in dishes.items()})
    if 'תפו"א פיקנטי' in dishes and len(names) > 1:
        rows[dishes['תפו"א פיקנטי'].id].shares_with_id = rows[dishes["צ'ולנט"].id].id
    db.commit()
    db.refresh(e)
    return e


def _rows(db, e):
    return {r.name: r.quantity for r in EventService(db).calculations.summarize(e).product_requirements
            if r.source_type.startswith("sweet_hot")}


def test_full_sheet(db):
    assert _rows(db, _sweet(db, SHEET)) == SHEET


@pytest.mark.parametrize("name", [n for n in SHEET if n != "פשטידת קישואים"])
def test_quantity_does_not_depend_on_the_other_dishes(db, name):
    assert _rows(db, _sweet(db, [name])) == {name: SHEET[name]}


def test_whole_division_is_not_rounded_up(db):
    assert _rows(db, _sweet(db, ["בלינצ'ס", "נודלס"], guests=240)) == {"בלינצ'ס": 160, "נודלס": 80}


def test_two_dishes_of_one_sheet_row_share_it(db):
    # The sheet has one row for "צ'ולנט / תפו"א פיקנטי".
    assert _rows(db, _sweet(db, ["צ'ולנט", 'תפו"א פיקנטי'])) == {"צ'ולנט": 42, 'תפו"א פיקנטי': 42}


def test_documents_show_the_order_quantity_once(db):
    e = _sweet(db, ["בלינצ'ס", "סלט חסה"])
    svc = EventDocumentsService(db)
    ctx = svc._context(e)
    rows = {r["name"]: r for group in svc.dishes(e, ctx).values() for r in group}
    assert rows["בלינצ'ס"]["quantity"] == "167 יחידות" and rows["בלינצ'ס"]["addons"] == ""
    assert rows["סלט חסה"]["quantity"] == "250 יחידות"  # not a row of the sheet
    assert svc.packing_list(e).getvalue().startswith(b"%PDF")
