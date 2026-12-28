"""Every event document as PDF/Word with and without the letterhead, the waiter sheet layout, the event
summary, one shopping list with Excel, and the waiter texts of Settings (user 2026-12-27)."""
from io import BytesIO

import pytest
from docx import Document
from openpyxl import load_workbook

from app.services.calculation_config import DEFAULTS, guide_row
from app.models.event import Event
from app.services.event_documents_service import EVENT_DOCUMENTS
from tests.test_retest_findings_2026_12_26 import TestingSession, client, event_with_stock  # noqa: F401


def words(content: bytes) -> str:
    document = Document(BytesIO(content))
    return "\n".join(node.text or "" for node in document.element.body.iter() if node.tag.endswith("}t"))


def get(client, event, kind, **params):
    response = client.get(f"/api/events/{event['id']}/documents/{kind}", params=params)
    assert response.status_code == 200, response.text
    return response.content


@pytest.mark.parametrize("kind", list(EVENT_DOCUMENTS))
def test_every_document_with_and_without_background(client, kind):
    event, _ = event_with_stock(client, f"doc {kind}")
    for output, magic in (("pdf", b"%PDF"), ("docx", b"PK")):
        color, plain = get(client, event, kind, format=output), get(client, event, kind, format=output, plain=True)
        assert color.startswith(magic) and plain.startswith(magic) and len(plain) < len(color)


def test_unknown_document_and_excel_only_for_shopping(client):
    event, _ = event_with_stock(client, "bad")
    assert client.get(f"/api/events/{event['id']}/documents/nothing").status_code == 404
    assert client.get(f"/api/events/{event['id']}/documents/waiter?format=xlsx").status_code == 404


def test_waiter_sheet_layout_notes_and_procedures(client):
    event, _ = event_with_stock(client, "waiter")
    with TestingSession() as db:
        row = db.get(Event, event["id"])
        row.notes = "כניסה מהחצר"
        row.dishes[0].is_gift = True
        row.dishes[0].dish.serving_description = "לפזר שקדים מעל"
        db.commit()
    text = words(get(client, event, "waiter", format="docx"))
    order = ["כניסה מהחצר", 'סכו"ם', "עריכה", "מתנה ללקוח", "לפזר שקדים מעל", "חד פעמיות", "כלי עבודה למלצר", "נהלי עבודה למלצר"]
    positions = [text.index(part) for part in order]
    assert positions == sorted(positions)
    assert "נהלי עבודה למלצר" not in words(get(client, event, "waiter", format="docx", procedures=False))
    assert "מתנה ללקוח" in words(get(client, event, "delivery", format="docx"))


def test_waiter_texts_are_edited_in_settings(client):
    event, _ = event_with_stock(client, "texts")
    assert client.get("/api/document-texts/nothing").status_code == 404
    assert client.put("/api/document-texts/waiter/waiter_golden", json={"html": "<p>לחייך תמיד</p>"}).status_code == 200
    assert "לחייך תמיד" in words(get(client, event, "waiter", format="docx"))
    assert client.delete("/api/document-texts/waiter/waiter_golden").status_code == 200
    assert "לחייך תמיד" not in words(get(client, event, "waiter", format="docx"))
    assert client.post("/api/lookup/event_summary_questions", json={"value": "האם היה חם?"}).status_code in (200, 201)
    summary = words(get(client, event, "summary", format="docx"))
    assert "האם היה חם?" in summary and "אילו מנות נגמרו עד הסוף?" in summary


def test_shopping_excel_is_one_flat_list(client):
    event, _ = event_with_stock(client, "excel")
    sheet = load_workbook(BytesIO(get(client, event, "shopping", format="xlsx"))).active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0][:3] == ("קטגוריה", "מוצר", "נדרש") and sheet.sheet_view.rightToLeft
    names = [(row[1], row[3]) for row in rows[1:]]
    assert "כפפות" in [name for name, _ in names] and len(names) == len(set(names))


def test_assembly_text_is_offered_only_for_known_dishes(client):
    assert client.get("/api/dishes/assembly-text", params={"name": "סלט כרוב"}).json()["text"].startswith("לשים בקערת גלאס")
    texts = DEFAULTS["assembly_texts"]
    assert guide_row(texts, "צ'ולנט") and guide_row(texts, "מרק עגבניות") is None and guide_row(texts, "עוף בשרי") is None


def test_two_menus_in_one_event_share_every_document(client):
    first, stock = event_with_stock(client, "friday")
    from tests.test_deep_crud_flows import create_menu_template
    menu = create_menu_template(client, "shabbat day")
    second = client.post(f"/api/events/{first['id']}/meals", json={"menu_type": menu["menu_type"], "guest_count": 40}).json()
    with TestingSession() as db:
        dish = db.get(Event, first["id"]).dishes[0].dish_id
    assert client.post(f"/api/events/{second['id']}/dishes", json={"dish_id": dish, "quantity": 1}).status_code in (200, 201)

    def bought(**params) -> dict:
        sheet = load_workbook(BytesIO(get(client, first, "shopping", format="xlsx", **params))).active
        return {row[1]: row[2:7] for row in sheet.iter_rows(min_row=2, values_only=True)}

    one, both = bought(), bought(all_meals=True)
    other = {i["name"]: i["quantity"] for i in client.get(f"/api/events/{second['id']}/shopping-list").json()["items"]}
    assert both["לחמניות"][0] == one["לחמניות"][0] + other["לחמניות"]
    for quantity, _unit, in_stock, buy, _packages in both.values():
        assert buy == pytest.approx(max(0, quantity - in_stock))  # the stock is taken off once, not per meal
    for kind in EVENT_DOCUMENTS:
        text = words(get(client, first, kind, format="docx", all_meals=True))
        assert "40 סועדים" in text, kind
        assert get(client, first, kind, all_meals=True).startswith(b"%PDF")

    total = client.get(f"/api/events/{first['id']}").json()["meals_total_price"]
    price = next(m["price"] for m in client.get(f"/api/events/{first['id']}").json()["meals"] if m["id"] == second["id"])
    assert client.patch(f"/api/events/{second['id']}/status", json={"status": "בוטל"}).status_code == 200
    assert client.get(f"/api/events/{first['id']}").json()["meals_total_price"] == pytest.approx(total - price)
