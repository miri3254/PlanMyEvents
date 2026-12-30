"""Branded event documents (caterer instructions 2026-11, docs/catering-todo/sources/)."""
import pytest

from tests.test_calculation_config import _save, sweet_menu
from tests.test_event_calculations import db, event  # noqa: F401 - fixture reuse
from app.models.dessert import DessertConfig
from app.services import dessert_rules
from app.models.calculation import EventCalculationSettings
from app.models.dish import Dish, DishIngredient
from app.models.event import EventBox, EventDish
from app.models.menu import MenuTemplate
from app.models.product import Product
from app.core.enums import UnitType
from app.services.event_documents_service import EventDocumentsService
from app.services.calculation_config import CalculationConfigService
from app.services.event_service import EventService


def _event_with_dishes(db, guests=80, menu="תפריט בשרי", kosher="בשרי"):
    db.add(MenuTemplate(name=menu, menu_type=menu, kosher_type=kosher, base_price_per_guest=1))
    e = event(db, guests, menu)
    for name, size in (("צ'ולנט בשרי", 20), ("מרק כתום", 1), ("סלט כרוב", 8)):
        dish = Dish(name=name, serving_size=size, serving_description="הוראת הגשה")
        db.add(dish)
        db.flush()
        db.add(EventDish(event_id=e.id, dish_id=dish.id, quantity=-(-guests // size)))
    e.seating_sides = [{"side": "גברים", "places": 50, "arrangement": "ארוכים"}]
    db.add(EventBox(event_id=e.id, box_type="קרטון", quantity=3))
    db.commit()
    db.refresh(e)
    return e


@pytest.mark.parametrize("method", ["serving_instructions", "packing_list", "delivery_sheet", "return_sheet"])
def test_documents_render_branded_and_small(db, method):
    e = _event_with_dishes(db)
    pdf = getattr(EventDocumentsService(db), method)(e).getvalue()
    assert pdf.startswith(b"%PDF")
    assert len(pdf) < 1_000_000  # downscaled letterhead, not the 3.6 MB source PNG


def _tools_of(db, e):
    svc = EventDocumentsService(db)
    return svc._waiter_tools(e, svc._context(e))


def _goes_with(db, **dishes):
    """Chooses in Settings the dish that each fixed item goes out with."""
    ids = {name: dish_id for dish_id, name in db.query(Dish.id, Dish.name)}

    def change(config):
        for item in config["fixed_items"]:
            if dishes.get(item["key"]):
                item["dish_ids"] = [ids[dishes[item["key"]]]]
    _save(db, change)


def test_waiter_tools_follow_dishes_and_kosher(db):
    e = _event_with_dishes(db)
    assert not any("מצקת למרק" in n for n, _, _ in _tools_of(db, e)[0])  # no dish was chosen for it yet, whatever the names are
    _goes_with(db, cholent_spoon="צ'ולנט בשרי", soup_ladle="מרק כתום", steel_tray=None)
    svc = EventDocumentsService(db)
    ctx = svc._context(e)
    per_event, per_waiter = svc._waiter_tools(e, ctx)
    names = [n for n, _, _ in per_event]
    assert "כף לצ'ולנט" in names and "מצקת למרק" in names  # only because those dishes are served
    assert not any("נירוסטה" in n for n, _, _ in per_waiter)  # meat event, but no schnitzel/fish dish
    assert all(q == str(ctx["waiters"]) for _, q, _ in per_waiter)


def test_schnitzel_tray_only_with_schnitzel(db):
    e = _event_with_dishes(db)
    dish = Dish(name="שניצל", serving_size=1)
    db.add(dish)
    db.flush()
    db.add(EventDish(event_id=e.id, dish_id=dish.id, quantity=80))
    db.commit()
    db.refresh(e)
    _goes_with(db, steel_tray="שניצל")
    _, per_waiter = _tools_of(db, e)
    assert any("נירוסטה" in n for n, _, _ in per_waiter)


def test_waiter_sheet_has_no_guessed_contents(db):
    e = _event_with_dishes(db)
    svc = EventDocumentsService(db)
    rows = [r for group in svc.dishes(e, svc._context(e)).values() for r in group]
    soup = next(r for r in rows if r["name"] == "מרק כתום")
    assert "קרוטונים" not in soup["instructions"] and "הרכב" not in soup["instructions"]
    assert soup["instructions"] == "הוראת הגשה"


def test_spare_regular_vs_sweet(db):
    svc = EventDocumentsService(db)
    regular = _event_with_dishes(db)
    rows = svc._spare_rows(regular, svc._context(regular))
    assert [q for _, q, _ in rows] == ["1"] * 5
    sweet = event(db, 100, "שולחן מתוק")
    rows = svc._spare_rows(sweet, svc._context(sweet))
    assert rows[0][1] == "50"  # plates per portion beyond the setting (100 - 50 places)
    assert sum(1 for _, _, unit in rows if unit == "חבילה") == 4


def test_tablecloth_split_and_warning(db):
    e = event(db, 80)
    db.add(EventCalculationSettings(event_id=e.id, tablecloth_split={"rectangle": 8, "square": 3}))
    db.commit()
    summary = EventService(db).calculations.summarize(e)
    cloths = {r.name: r.quantity for r in summary.tool_requirements if r.source_type == "tablecloths"}
    # Old format is read as rows (user 2026-11-30): 3 square taken out of the 12 -> 9 rectangle.
    assert cloths == {"מפות מלבן": 9, "מפות מרובע": 3}


def test_tablecloth_main_type_with_added_and_replaced_rows(db):
    e = event(db, 80)  # 10 + spare 2 = 12
    db.add(EventCalculationSettings(event_id=e.id, table_shape="round", tablecloth_split={"rows": [
        {"shape": "square", "quantity": 4, "mode": "replace"},
        {"shape": "rectangle", "quantity": 2, "mode": "add"},
    ]}))
    db.commit()
    summary = EventService(db).calculations.summarize(e)
    cloths = {r.name: r.quantity for r in summary.tool_requirements if r.source_type == "tablecloths"}
    assert cloths == {"מפות עגול": 8, "מפות מרובע": 4, "מפות מלבן": 2}
    settings = db.query(EventCalculationSettings).filter_by(event_id=e.id).one()
    settings.tablecloth_split = {"rows": [{"shape": "square", "quantity": 20, "mode": "replace"}]}
    db.commit()
    summary = EventService(db).calculations.summarize(e)
    cloths = {r.name: r.quantity for r in summary.tool_requirements if r.source_type == "tablecloths"}
    assert cloths == {"מפות עגול": 0, "מפות מרובע": 20}
    assert any("הורדו מהסוג העיקרי" in w for w in summary.warnings)


def test_shopping_list_uses_product_name(db):
    flour = Product(name="קמח", unit=UnitType.UNIT, quantity_in_stock=0, package_quantity=1)
    db.add(flour)
    dish = Dish(name="עוגה", serving_size=10)
    db.add(dish)
    db.flush()
    db.add(DishIngredient(dish_id=dish.id, product_id=flour.id, quantity=2, unit=UnitType.UNIT))
    e = event(db, 20)
    db.add(EventDish(event_id=e.id, dish_id=dish.id, quantity=2))
    db.commit()
    items = EventService(db).get_shopping_list(e.id)["items"]
    assert any(i["name"] == "קמח" for i in items)
    assert not any(i["name"].startswith("product_") for i in items)


def test_desserts_split_and_toggle(db):
    e = event(db, 70)
    db.add(DessertConfig(payload=dessert_rules.DEFAULT_CONFIG))
    # User 2026-12-10 (item 17): no desserts until "לכלול קינוחים" is ticked.
    assert not [r for r in EventService(db).calculations.summarize(e).product_requirements if r.source_type == "dessert"]
    EventService(db).calculations.get_settings(e.id).desserts_enabled = True
    db.commit()
    rows = {r.name: r.quantity for r in EventService(db).calculations.summarize(e).product_requirements if r.source_type == "dessert"}
    assert rows == {"מוס": 27, "פחזנייה": 26, "טארטלטים": 26, "מקרונים": 26}  # ceil(70 × 1.5) = 105
    EventService(db).calculations.get_settings(e.id).desserts_enabled = False  # summarize already created the row
    db.commit()
    assert not [r for r in EventService(db).calculations.summarize(e).product_requirements if r.source_type == "dessert"]


def test_other_drinks_and_extra_tablecloths(db):
    e = event(db, 80)
    db.add(EventCalculationSettings(
        event_id=e.id,
        other_drinks=[{"name": "מים בטעמים", "quantity": 12, "notes": "תות"}, {"name": "", "quantity": 3}],
        tablecloth_split={"rectangle": 8, "square": 4, "extra": [{"name": "מפת מזרח", "quantity": 2}]},
    ))
    db.commit()
    summary = EventService(db).calculations.summarize(e)
    other = [r for r in summary.product_requirements if r.source_type == "drink_other"]
    assert [(r.name, r.quantity) for r in other] == [("מים בטעמים", 12)]
    cloths = {r.name: r.quantity for r in summary.tool_requirements if r.source_type == "tablecloths"}
    assert cloths == {"מפות מלבן": 8, "מפות מרובע": 4, "מפת מזרח": 2}


def test_document_title_is_family_plus_menu(db):
    e = event(db, 10, "תפריט בשרי")
    e.name = "כהן"
    assert EventDocumentsService.display_name(e) == "כהן – תפריט בשרי"


def test_driver_texts_default_settings_and_event_copy(db):
    """User 2026-11-30: driver instructions are rich text; Settings default, per-event copy wins."""
    from app.services.document_text_service import DocumentTextService

    e = _event_with_dishes(db)
    svc = DocumentTextService(db)
    assert "לקחת ארגז אחד בכל פעם" in svc.resolve("driver_stage_1", e.id)  # built-in (caterer email)
    svc.set_default("driver_stage_3", '<p>לנסוע <b>לאט</b> <span style="background-color: yellow">מאוד</span><script>x</script></p>')
    assert svc.resolve("driver_stage_3", e.id) == "<p>לנסוע <b>לאט</b> <mark>מאוד</mark>x</p>"
    svc.replace_event_overrides(e.id, {"driver_stage_3": "<p>רק לאירוע הזה</p>", "unknown": "<p>x</p>"})
    db.commit()
    assert svc.event_overrides(e.id) == {"driver_stage_3": "<p>רק לאירוע הזה</p>"}
    assert svc.resolve("driver_stage_3", None) == "<p>לנסוע <b>לאט</b> <mark>מאוד</mark>x</p>"
    svc.replace_event_overrides(e.id, {"driver_stage_3": None})  # back to the default
    assert svc.event_overrides(e.id) == {}
    svc.reset_default("driver_stage_3")
    assert "להאט בסיבובים" in svc.resolve("driver_stage_3", None)
    for method in ("delivery_sheet", "return_sheet"):
        assert getattr(EventDocumentsService(db), method)(e).getvalue().startswith(b"%PDF")


def test_rich_text_renders_styles_and_numbers():
    from app.utils import branded_pdf as B
    from app.utils.rich_text import plain_text

    html = "<ol><li>אחד <b>מודגש</b></li><li><s>מחוק</s> <mark>מודגש בצבע</mark> <u>קו</u></li></ol><p>טלפון 050-1234567</p>"
    assert plain_text(html).splitlines() == ["1. אחד מודגש", "2. מחוק מודגש בצבע קו", "טלפון 050-1234567"]
    paragraphs = B.rich(html)
    assert len(paragraphs) == 3
    for paragraph in paragraphs:
        paragraph.wrap(400, 800)  # the lines are built for the width they are drawn in
    assert "HebrewBold" in paragraphs[0].text and "strike" in paragraphs[1].text and "050-1234567" in paragraphs[2].text


def test_owner_without_name_is_accepted():
    from app.schemas.event import EventOwnerCreate

    assert EventOwnerCreate(phone="050-1234567").name == ""
    with pytest.raises(ValueError):
        EventOwnerCreate(name=" ")


def test_price_preview_follows_menu_guests_and_dishware(db):
    from app.schemas.event import EventPricePreviewRequest

    db.add(MenuTemplate(name="תפריט א", menu_type="תפריט א", kosher_type="בשרי",
                        base_price_per_guest=100, real_dishes_extra_per_guest=10, min_guests=80))
    db.commit()
    svc = EventService(db)
    out = svc.preview_pricing(EventPricePreviewRequest(menu_type="תפריט א", guest_count=50, is_real_dishes=True))
    assert out["estimated_total"] == 100 * 50 + 10 * 50
    assert out["min_guests"] == 80 and out["below_minimum"]
    e = _event_with_dishes(db)  # 3 dishes on "תפריט בשרי"
    out = svc.preview_pricing(EventPricePreviewRequest(event_id=e.id, menu_type="תפריט א", guest_count=90))
    assert out["dishes_to_remove"] == 3 and out["estimated_total"] == 9000 and not out["below_minimum"]


def test_sweet_pies_default_zero_and_cigars_order_only(db):
    # User 2026-12-07 + workbook "חישוב מנות שולחן מתוק" C13:D14: cigars = portions/2 to order,
    # 0 portions in the calculation; pies are orderable but default to 0 and take no share.
    e = event(db, 250, "שולחן מתוק")
    dishes = {}
    for name in ("נודלס", "אורז", "סיגרים", "פשטידת קישואים"):
        dish = Dish(name=name, serving_size=1)
        db.add(dish)
        db.flush()
        dishes[name] = dish
        db.add(EventDish(event_id=e.id, dish_id=dish.id, quantity=1))
    sweet_menu(db, {dishes["נודלס"]: 3, dishes["אורז"]: 3, dishes["סיגרים"]: 2, dishes["פשטידת קישואים"]: 0})
    db.refresh(e)
    rows = {r.name: r for r in EventService(db).calculations.summarize(e).product_requirements if str(r.source_type).startswith("sweet_hot")}
    assert rows["סיגרים"].quantity == 125
    assert rows["פשטידת קישואים"].quantity == 0
    assert rows["נודלס"].quantity == rows["אורז"].quantity  # pies took no share of the hot group


def test_sweet_pie_order_quantity_typed_in_wizard(db):
    e = event(db, 250, "שולחן מתוק")
    pie = Dish(name="פשטידת קישואים", serving_size=1)
    db.add(pie)
    db.flush()
    db.add(EventDish(event_id=e.id, dish_id=pie.id, quantity=1))
    db.add(EventCalculationSettings(event_id=e.id, dish_order_quantities={str(pie.id): 40}))
    db.commit()
    db.refresh(e)
    row = next(r for r in EventService(db).calculations.summarize(e).product_requirements if r.name == "פשטידת קישואים")
    assert row.quantity == 40
