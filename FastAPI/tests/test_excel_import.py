"""Excel templates and import (user 2026-12-27): the name is the identifier, a check saves nothing, and a
file with an error saves nothing."""
from datetime import date, time
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.services.excel_io.columns import Column, RowError, read_cell
from app.services.excel_io.hebrew_date import hebrew_date
from app.services.excel_io.sheets import GROUPS, SHEETS
from tests.test_deep_crud_flows import assert_ok, client, create_event, create_product  # noqa: F401 - shared client


def book(**sheets) -> bytes:
    """{sheet title: [headers, row, row...]}; underscores in a title stand for spaces."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets.items():
        worksheet = workbook.create_sheet(title.replace("_", " "))
        for row in rows:
            worksheet.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def send(client, content, group="all", dry_run=False, status=200):
    return assert_ok(client.post(f"/api/excel/import?group={group}&dry_run={str(dry_run).lower()}", content=content,
                                 headers={"Content-Type": "application/octet-stream"}), status)


def saved(client, content, group="all"):
    answer = send(client, content, group)
    assert not answer["errors"], answer["errors"]
    assert answer["applied"], answer
    return {sheet["title"]: (sheet["created"], sheet["updated"]) for sheet in answer["sheets"]}


def items(client, path, name):
    rows = assert_ok(client.get(f"/api/{path}", params={"limit": 200}), 200)["items"]
    return [row for row in rows if row["name"] == name]


# ── cells ─────────────────────────────────────────────────────────────

def test_cells():
    def cell(kind, value, number_format="", **options):
        return read_cell(value, Column("x", "x", kind, **options), number_format)

    assert cell("number", "1,200.5 ₪") == 1200.5 and cell("int", 7.0) == 7
    assert cell("percent", 0.3, "0%") == 30 and cell("percent", 30) == 30 and cell("percent", "30%") == 30
    assert cell("phone", 501234567) == "0501234567" and cell("phone", "03-5551234") == "03-5551234"
    assert cell("text", 7290000000001.0) == "7290000000001" and cell("text", "  ") is None
    assert cell("date", "5/3/27").date() == cell("date", date(2027, 3, 5)).date() == date(2027, 3, 5)
    assert cell("time", 0.8125) == cell("time", time(19, 30)) == cell("time", "19:30") == "19:30"
    assert cell("bool", "כן") is True and cell("bool", False) is False
    assert cell("choice", "ק״ג", choices={'ק"ג': "kg"}) == "kg"
    for kind, value in (("number", "1,5"), ("number", "שתיים"), ("int", 1.5), ("date", "31/02/2027"), ("time", "25:00"),
                        ("bool", "אולי"), ("text", "#REF!"), ("number", "nan")):
        with pytest.raises(RowError):
            cell(kind, value)


def test_hebrew_date():
    assert hebrew_date(date(2026, 12, 27)) == "י״ז טבת תשפ״ז"
    assert hebrew_date(date(2024, 3, 24)) == "י״ד אדר ב׳ תשפ״ד"
    assert hebrew_date(date(2025, 9, 23)) == "א׳ תשרי תשפ״ו"


# ── templates ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("group", [*GROUPS, "all"])
def test_every_template_starts_with_an_example_that_is_never_saved(client, group):
    answer = client.get(f"/api/excel/template?group={group}")
    assert answer.status_code == 200
    workbook = load_workbook(BytesIO(answer.content))
    expected = [s for s in SHEETS if group in ("all", s.group)]
    assert workbook.sheetnames == [s.title for s in expected] + ["הסבר", "ערכים"]
    for sheet in expected:
        worksheet = workbook[sheet.title]
        assert [c.value for c in worksheet[1]] == [c.title for c in sheet.columns if not c.legacy]
        assert worksheet["A2"].value.startswith("דוגמה: ")
    result = send(client, answer.content, group)
    assert not result["errors"] and not result["applied"]
    assert all(s["example_skipped"] and not s["created"] and not s["updated"] for s in result["sheets"])


def test_the_example_values_can_be_read():
    for sheet in SHEETS:
        for column in sheet.columns:
            if column.example not in ("", None):
                read_cell(column.example, column)


def test_group_list(client):
    groups = assert_ok(client.get("/api/excel/groups"), 200)
    assert [g["title"] for g in groups] == list(GROUPS.values()) and all(g["sheets"] for g in groups)


# ── names, checks and errors ──────────────────────────────────────────

def test_check_saves_nothing_then_import_creates_and_updates_by_exact_name(client):
    content = book(מוצרים=[["שם המוצר *", "כמות במלאי", "מחיר לאריזה", "ספק"], ["xl-קמח", 10, 5, "ספק א"], ["xl-סוכר", 3, None, None]])
    check = send(client, content, dry_run=True)
    assert not check["applied"] and check["sheets"][0]["created_names"] == ["xl-קמח", "xl-סוכר"]
    assert not items(client, "products", "xl-קמח")
    assert saved(client, content) == {"מוצרים": (2, 0)}
    # An empty cell keeps the supplier and the price; a name that only looks alike is another product.
    assert saved(client, book(מוצרים=[["שם המוצר", "כמות במלאי", "ספק"], [" xl-קמח ", 25, None], ["xl-קמח מלא", 1, None]]),
                 "products") == {"מוצרים": (1, 1)}
    (flour,) = items(client, "products", "xl-קמח")
    assert (flour["quantity_in_stock"], flour["estimated_price"], flour["supplier"]) == (25, 5, "ספק א")


def test_a_name_that_repeats_in_the_file_updates_its_own_row(client):
    assert saved(client, book(מוצרים=[["שם המוצר", "כמות במלאי"], ["xl-כפול", 1], ["xl-כפול", 9]])) == {"מוצרים": (1, 1)}
    (row,) = items(client, "products", "xl-כפול")
    assert row["quantity_in_stock"] == 9


def test_one_error_keeps_the_whole_file_out_and_says_where(client):
    answer = send(client, book(
        מוצרים=[["שם המוצר", "יחידת מידה", "כמות במלאי"], ["xl-תקין", "גרם", 5], ["xl-שגוי", "גרגר", "הרבה"], [None, "גרם", 1], ["xl-שלילי", None, -2]],
        מרכיבי_מנות=[["שם המנה", "שם המוצר"], ["xl-אין מנה", "xl-תקין"]]))
    assert not answer["applied"] and answer["error_count"] == 5
    assert [(e["row"], e["column"]) for e in answer["errors"]] == [
        (3, "יחידת מידה"), (3, "כמות במלאי"), (4, "שם המוצר"), (5, "כמות במלאי"), (2, "שם המנה")]
    assert not items(client, "products", "xl-תקין")


def test_rows_that_wait_for_a_wrong_row_are_not_listed_as_errors(client):
    answer = send(client, book(
        מוצרים=[["שם המוצר", "כמות במלאי"], ["xl-חסום", "הרבה"]], מנות=[["שם המנה"], ["xl-מנה חסומה"]],
        מרכיבי_מנות=[["שם המנה", "שם המוצר"], ["xl-מנה חסומה", "xl-חסום"]]))
    assert not answer["applied"] and [(e["sheet"], e["row"]) for e in answer["errors"]] == [("מוצרים", 2)]


def test_two_existing_products_with_the_name_are_not_guessed(client):
    create_product(client, name="xl-תאומים")
    create_product(client, name="xl-תאומים")
    answer = send(client, book(מוצרים=[["שם המוצר", "כמות במלאי"], ["xl-תאומים", 4]]))
    assert "2 פריטים" in answer["errors"][0]["message"]


def test_disposable_and_real_tools_of_one_name_are_two_tools(client):
    head = ["שם הכלי", "סוג", "כמות במלאי", "יחידות באריזה", "מחיר לאריזה"]
    assert saved(client, book(כלים=[head, ["xl-כף", "חד פעמי", 100, 50, 10], ["xl-כף", "אמיתי", 20, None, None]])) == {"כלים": (2, 0)}
    assert saved(client, book(כלים=[head, ["xl-כף", "אמיתי", 30, None, None]])) == {"כלים": (0, 1)}
    assert {t["sub_category"]: (t["quantity_in_stock"], t["price_per_unit"]) for t in items(client, "tools", "xl-כף")} == {
        "חד פעמי": (100, 0.2), "אמיתי": (30, 0)}
    assert "סוג" in send(client, book(כלים=[head, ["xl-כף", None, 1, None, None]]))["errors"][0]["message"]


def test_files_and_sheets_that_do_not_fit(client):
    assert "xlsx" in send(client, b"not a workbook", status=422)["detail"]
    assert send(client, b"", status=422)
    products = [["שם המוצר", "מותג"], ["xl-גיליון", "א"]]
    assert "בהגדרות" in send(client, book(מוצרים=products), "tools", status=422)["detail"]
    # Renamed, but its columns belong to one sheet only.
    assert saved(client, book(Sheet1=products), "products") == {"מוצרים": (1, 0)}
    answer = send(client, book(מוצרים=[["שם המוצר", "עמודה שלי"], ["xl-גיליון", 1]]), dry_run=True)
    assert "עמודה שלי" in answer["warnings"][0]["message"] and not answer["errors"]
    assert "חסרות עמודות" in send(client, book(מוצרים=[["מותג"], ["א"]]))["errors"][0]["message"]


# ── one large file ────────────────────────────────────────────────────

MENU = dict(
    מוצרים=[["שם המוצר", "כשרות", "יחידת מידה"], ["xl-עוף", "בשרי", 'ק"ג']],
    כלים=[["שם הכלי", "סוג"], ["xl-קערה", "חד פעמי"], ["xl-קערה", "אמיתי"]],
    ערכות_הגשה=[["שם הערכה", "צורת הגשה", "סוג הכלי", "שם הכלי", "כמות"],
                ["xl-ערכה", "מרכזית", "חד פעמי", "xl-קערה", 1], ["xl-ערכה", None, "אמיתי", "xl-קערה", 2]],
    מנות=[["שם המנה", "סוג המנה", "כשרות", "יחידה אחת מספיקה לכמה סועדים", "ערכה להגשה מרכזית"],
          ["xl-עוף בתנור", "מנה עיקרית", "בשרי", 2, "xl-ערכה"], ["xl-אורז", "תוספת", "פרווה", 10, None]],
    מרכיבי_מנות=[["שם המנה", "שם המוצר", "כמות", "יחידת מידה"], ["xl-עוף בתנור", "xl-עוף", 0.5, None], ["xl-עוף בתנור", "xl-פפריקה", 1, "כפית"]],
    תפריטים=[["שם התפריט", "כשרות", "מחיר לסועד", "מינימום אורחים"], ["xl-תפריט", "בשרי", 100, 10]],
    סעודות_בתפריט=[["שם התפריט", "שם הסעודה"], ["xl-תפריט", "ערב"], ["xl-תפריט", "בוקר"]],
    קטגוריות_בתפריט=[["שם התפריט", "סעודה", "שם הקטגוריה", "כמה מנות לבחירה"],
                      ["xl-תפריט", "ערב", "עיקריות", 1], ["xl-תפריט", "בוקר", "עיקריות", 1], ["xl-תפריט", None, "תוספות", 2]],
    מנות_בתפריט=[["שם התפריט", "סעודה", "קטגוריה", "שם המנה", "שדרוג בתשלום", "תוספת מחיר"],
                  ["xl-תפריט", "ערב", "עיקריות", "xl-עוף בתנור", "כן", 7], ["xl-תפריט", None, "תוספות", "xl-אורז", None, None]],
    אירועים=[["שם האירוע", "תפריט", "תאריך", "שעה", "מספר אורחים", "סוג הכלים", "שם בעל האירוע", "טלפון בעל האירוע"],
             ["xl-אירוע", "xl-תפריט", date(2030, 3, 15), "19:30", 60, "כלים אמיתיים", "לוי", 501234567]],
    מנות_באירוע=[["שם האירוע", "שם המנה", "כמות"], ["xl-אירוע", "xl-עוף בתנור", None], ["xl-אירוע", "xl-אורז", 9]],
)


def test_large_file_links_everything_by_name_and_a_second_time_only_updates(client):
    first = saved(client, book(**MENU))
    assert all(updated == 0 for title, (_, updated) in first.items() if title != "ערכות הגשה"), first
    (dish,) = items(client, "dishes", "xl-עוף בתנור")
    assert [(i["name"], i["quantity"], i["unit"], bool(i["product_id"])) for i in dish["ingredients"]] == [
        ("xl-עוף", 0.5, 'ק"ג', True), ("xl-פפריקה", 1, "כפית", False)]
    sets = assert_ok(client.get(f"/api/dishes/{dish['id']}/serving-sets"), 200)
    assert {(s["template_name"], s["dishware_type"], s["items"][0]["quantity"]) for s in sets} == {
        ("xl-ערכה", "disposable", 1), ("xl-ערכה", "real", 2)}
    event_id = items(client, "events", "xl-אירוע")[0]["id"]
    event = assert_ok(client.get(f"/api/events/{event_id}"), 200)
    assert (event["menu_type"], event["status"], event["guest_count"], event["is_real_dishes"]) == ("xl-תפריט", "טיוטה", 60, True)
    assert event["date"].startswith("2030-03-15T19:30") and event["hebrew_date"] == hebrew_date(date(2030, 3, 15))
    assert (event["owners"][0]["name"], event["owners"][0]["phone"]) == ("לוי", "0501234567")
    assert sorted((d["dish_name"], d["quantity"], d["is_upgrade"], d["extra_charge"], d["is_draft"]) for d in event["dishes"]) == [
        ("xl-אורז", 9, False, None, False), ("xl-עוף בתנור", 30, True, 7, False)]
    assert event["calculated_price"] > 6000  # 60 × 100 and the upgrade

    second = saved(client, book(**MENU))
    assert all(created == 0 for created, _ in second.values()), second
    again = assert_ok(client.get(f"/api/events/{event_id}"), 200)
    assert again["calculated_price"] == event["calculated_price"] and len(again["dishes"]) == 2 and len(again["owners"]) == 1


def test_update_of_an_event_keeps_what_the_file_leaves_empty(client):
    saved(client, book(**MENU))
    assert saved(client, book(אירועים=[["שם האירוע", "מספר אורחים", "אימייל בעל האירוע"], ["xl-אירוע", 80, "a@b.co"]]), "events")
    event = assert_ok(client.get(f"/api/events/{items(client, 'events', 'xl-אירוע')[0]['id']}"), 200)
    assert (event["guest_count"], event["menu_type"], len(event["dishes"])) == (80, "xl-תפריט", 2)
    assert (event["owners"][0]["phone"], event["owners"][0]["email"]) == ("0501234567", "a@b.co")
    # Another menu would delete the chosen dishes, so it is refused.
    saved(client, book(תפריטים=[["שם התפריט", "כשרות"], ["xl-תפריט אחר", "בשרי"]]))
    answer = send(client, book(אירועים=[["שם האירוע", "תפריט"], ["xl-אירוע", "xl-תפריט אחר"]]))
    assert "במסך האירוע" in answer["errors"][0]["message"]


def test_an_approved_event_is_not_changed(client):
    event = create_event(client, name="xl-מאושר", guest_count=70)
    assert_ok(client.patch(f"/api/events/{event['id']}/status", json={"status": "מאושר"}), 200)
    answer = send(client, book(אירועים=[["שם האירוע", "מספר אורחים"], ["xl-מאושר", 200]]))
    assert not answer["applied"] and answer["sheets"][0]["unchanged"] == 1 and "מאושר" in answer["warnings"][0]["message"]
    assert assert_ok(client.get(f"/api/events/{event['id']}"), 200)["guest_count"] == 70


def test_tray_menu_event(client):
    saved(client, book(
        מנות=[["שם המנה"], ["xl-מגש סלטים"]],
        תפריטים=[["שם התפריט", "תפריט מגשים"], ["xl-מגשים", "כן"]],
        קטגוריות_בתפריט=[["שם התפריט", "שם הקטגוריה", "מחיר למגש"], ["xl-מגשים", "סלטים", 90]],
        מנות_בתפריט=[["שם התפריט", "קטגוריה", "שם המנה"], ["xl-מגשים", "סלטים", "xl-מגש סלטים"]],
        אירועים=[["שם האירוע", "תפריט", "תאריך", "מספר אורחים", "מספר מפות"], ["xl-אירוע מגשים", "xl-מגשים", "15/03/2030", 20, 3]],
        מנות_באירוע=[["שם האירוע", "שם המנה", "כמות"], ["xl-אירוע מגשים", "xl-מגש סלטים", 3]]))
    event = assert_ok(client.get(f"/api/events/{items(client, 'events', 'xl-אירוע מגשים')[0]['id']}"), 200)
    assert [(t["tray_count"], t["price_per_tray"]) for t in event["tray_selections"]] == [(3, 90)]
    assert len(event["dishes"]) == 1  # the dish is chosen too, so the preparation and tool lists know it
    assert event["calculation_settings"]["tray_tablecloths"] == 3
    saved(client, book(אירועים=[["שם האירוע", "מספר אורחים"], ["xl-אירוע מגשים", 25]]))
    event = assert_ok(client.get(f"/api/events/{event['id']}"), 200)
    assert event["calculation_settings"]["tray_tablecloths"] == 3  # an empty cell or missing column changes nothing
    answer = send(client, book(אירועים=[["שם האירוע", "מספר מפות"], ["xl-אירוע מגשים", -1]]))
    assert not answer["applied"]


def test_a_dish_that_does_not_fit_the_menu_is_refused_by_the_same_rule_as_the_screen(client):
    answer = send(client, book(
        מנות=[["שם המנה", "כשרות"], ["xl-גבינה", "חלבי"]], תפריטים=[["שם התפריט", "כשרות"], ["xl-בשרי", "בשרי"]],
        קטגוריות_בתפריט=[["שם התפריט", "שם הקטגוריה"], ["xl-בשרי", "ראשונות"]],
        מנות_בתפריט=[["שם התפריט", "קטגוריה", "שם המנה"], ["xl-בשרי", "ראשונות", "xl-גבינה"]]))
    assert not answer["applied"] and "לא ניתן לשבץ" in answer["errors"][0]["message"]


def test_table_settings_default_and_menu_choice(client):
    default = next(s for s in assert_ok(client.get("/api/table-settings"), 200) if s["group"] == "disposable" and s["is_default"])
    head = ["שם הסט", "סוג הסט", "פריט", "הכלי מהמלאי", "כמות"]
    tools = [["שם הכלי", "סוג"], ["xl-צלחת", "חד פעמי"], ["xl-צלחת", "אמיתי"], ["xl-מזלג", "אמיתי"]]
    assert saved(client, book(כלים=tools, עריכת_שולחן=[
        head, [default["name"], "חד פעמי", None, "xl-צלחת", None], ["xl-חגיגי", "אמיתי", "צלחת ראשונה", "xl-צלחת", 1], ["xl-חגיגי", "אמיתי", None, "xl-מזלג", 2]],
        תפריטים=[["שם התפריט", "עריכת שולחן אמיתית"], ["xl-תפריט ערוך", "xl-חגיגי"]]))["עריכת שולחן"] == (1, 2)
    kinds = {(s["group"], s["name"]): s for s in assert_ok(client.get("/api/table-settings"), 200)}
    assert [(i["tool_name"], i["quantity"]) for i in kinds["disposable", default["name"]]["items"]] == [("xl-צלחת", 1)]
    festive = kinds["real", "xl-חגיגי"]
    assert [(i["name"], i["quantity"]) for i in festive["items"]] == [("צלחת ראשונה", 1), ("xl-מזלג", 2)]
    assert festive["menu_names"] == ["xl-תפריט ערוך"] and not festive["is_default"]
    saved(client, book(עריכת_שולחן=[[*head, "ברירת מחדל"], ["xl-חגיגי", "אמיתי", None, "xl-מזלג", 3, "כן"]]), "table_settings")
    festive = next(s for s in assert_ok(client.get("/api/table-settings"), 200) if s["name"] == "xl-חגיגי")
    assert festive["is_default"] and [i["quantity"] for i in festive["items"]] == [1, 3]
    # Disposable napkins may stand in a real set.
    saved(client, book(כלים=[["שם הכלי", "סוג"], ["xl-מפית", "חד פעמי"]], עריכת_שולחן=[head, ["xl-חגיגי", "אמיתי", None, "xl-מפית", 1]]))
    # A real tool cannot stand in a disposable set.
    answer = send(client, book(עריכת_שולחן=[head, ["xl-חגיגי", "חד פעמי", None, "xl-מזלג", 1]]))
    assert "ככלי אמיתי" in answer["errors"][0]["message"]


# ── settings and desserts ─────────────────────────────────────────────

def test_settings_lists_and_desserts(client):
    before = assert_ok(client.get("/api/app-settings/desserts"), 200)
    content = book(
        קינוחים=[["שם הקינוח", "מחיר ללקוח ליחידה"], ["xl-מוס", 6], ["xl-עוגה", 9]],
        סטים_של_קינוחים=[["שם הסט", "שם הקינוח", "אחוז מסך הקינוחים", "ברירת מחדל"], ["xl-סט", "xl-מוס", 50, "כן"], ["xl-סט", "xl-עוגה", None, None]],
        הגדרות_כלליות=[["ההגדרה", "ערך"], ["מתי המלאי יורד", "לפני תחילת האירוע"], ["כמה שעות לפני או אחרי תחילת האירוע המלאי יורד", 5],
                        ["אזהרה על מספר אורחים מעל", 777], ["מפות לאירוע מגשים", 4], ["קינוחים: כמה יחידות לסועד", 2], ["קינוחים: מה הלקוח משלם", None]],
        רשימות=[["הרשימה", "ערך"], ["קטגוריות אירועים", "xl-קטגוריה"], ["קטגוריות אירועים", "xl-קטגוריה"], ["הערות משלוח מוכנות", "xl-הערה"]],
        המרות_יחידות=[["מיחידה", "ליחידה", "כמה זה"], ["צרור", "אריזה", 3]],
        הוראות_למוביל=[["הקטע", "הטקסט"], ["לפני היציאה", "שורה < אחת\nשורה שתיים"]])
    answer = send(client, content)
    assert answer["applied"], answer["errors"]
    after = assert_ok(client.get("/api/app-settings/desserts"), 200)
    ids = {item["name"]: item["id"] for item in after["items"]}
    assert {item["name"] for item in before["items"]} <= set(ids) and after["per_guest"] == 2
    (chosen,) = [s for s in after["sets"] if s["is_default"]]
    assert chosen["name"] == "xl-סט" and chosen["items"] == [
        {"dessert_id": ids["xl-מוס"], "percent": 50}, {"dessert_id": ids["xl-עוגה"], "percent": None}]
    timing = assert_ok(client.get("/api/app-settings/stock-deduction"), 200)
    assert (timing["mode"], timing["hours"]) == ("before", 5)
    assert assert_ok(client.get("/api/app-settings/guest-warning"), 200)["limit"] == 777
    assert assert_ok(client.get("/api/app-settings/tray-tablecloths"), 200)["quantity"] == 4
    assert_ok(client.put("/api/app-settings/tray-tablecloths", json={"quantity": 2}), 200)
    assert assert_ok(client.get("/api/lookup"), 200)["event_categories"].count("xl-קטגוריה") == 1
    assert "xl-הערה" in [n["note"] for n in assert_ok(client.get("/api/events/delivery-note-templates"), 200)]
    text = next(t for t in assert_ok(client.get("/api/document-texts/driver"), 200) if t["key"] == "driver_before")
    assert text["html"] == "<p>שורה &lt; אחת</p><p>שורה שתיים</p>"
    assert_ok(client.put("/api/app-settings/stock-deduction", json={"mode": "next_day", "hours": 0}), 200)


def test_a_wrong_setting_names_its_row(client):
    answer = send(client, book(הגדרות_כלליות=[["ההגדרה", "ערך"], ["קינוחים: כמה יחידות לסועד", 500], ["אזהרה על מספר אורחים מעל", 0]]))
    assert [(e["row"], e["column"]) for e in answer["errors"]] == [(2, "ערך"), (3, "ערך")]


# ── files over data that exists (user 2026-12-28: the client's own file failed) ──────────

def recipe(client, dish):
    dish_id = items(client, "dishes", dish)[0]["id"]
    return [(i["name"], i["quantity"], i["unit"]) for i in assert_ok(client.get(f"/api/dishes/{dish_id}"), 200)["ingredients"]]


def test_values_missing_from_a_list_are_added_to_it(client):
    content = book(
        מוצרים=[["שם המוצר", "קטגוריה"], ["xl-רוטב", "xl-רטבים"], ["xl-רוטב ב", "xl-רטבים"]],
        רשימות=[["הרשימה", "ערך"], ["קטגוריות מוצרים", "xl-מוכנים"]],
        מנות=[["שם המנה", "סוג המנה"], ["xl-מנה מסוג חדש", "xl-סוג"]])
    checked = send(client, content, dry_run=True)
    assert not checked["errors"] and [w["row"] for w in checked["warnings"] if w["sheet"] == "מוצרים"] == [2]
    assert "xl-רטבים" not in assert_ok(client.get("/api/lookup"), 200)["product_categories"]
    # The lists sheet is last in the file, and its values may be used by the sheets before it.
    saved(client, book(מוצרים=[["שם המוצר", "קטגוריה"], ["xl-מוכן", "xl-מוכנים"]], רשימות=[["הרשימה", "ערך"], ["קטגוריות מוצרים", "xl-מוכנים"]]))
    saved(client, content)
    lists = assert_ok(client.get("/api/lookup"), 200)
    assert lists["product_categories"].count("xl-רטבים") == lists["product_categories"].count("xl-מוכנים") == 1
    assert "xl-סוג" in lists["dish_types"]
    assert items(client, "products", "xl-רוטב")[0]["category"] == "xl-רטבים"


def test_a_product_that_is_twice_in_a_recipe(client):
    head = ["שם המנה", "שם המוצר", "כמות", "יחידת מידה"]
    twice = book(מוצרים=[["שם המוצר", "יחידת מידה", "כמות באריזה", "מחיר לאריזה"], ["xl-סוכר", "גרם", 1000, 10]],
                 מנות=[["שם המנה", "יחידה אחת מספיקה לכמה סועדים"], ["xl-עוגה", 1]],
                 מרכיבי_מנות=[head, ["xl-עוגה", "xl-סוכר", 100, "גרם"], ["xl-עוגה", "xl-סוכר", 200, "גרם"]])
    for _ in range(2):  # the same file again changes nothing
        saved(client, twice)
        assert recipe(client, "xl-עוגה") == [("xl-סוכר", 100, "גרם"), ("xl-סוכר", 200, "גרם")]
        assert items(client, "dishes", "xl-עוגה")[0]["base_price"] == pytest.approx(3)
    # One row with the whole amount: the split recipe already says the same.
    answer = send(client, book(מרכיבי_מנות=[head, ["xl-עוגה", "xl-סוכר", 0.3, 'ק"ג']],
                               המרות_יחידות=[["מיחידה", "ליחידה", "כמה זה"], ['ק"ג', "גרם", 1000]]))
    assert not answer["errors"] and not answer["warnings"] and answer["sheets"][0]["unchanged"] == 1
    assert len(recipe(client, "xl-עוגה")) == 2
    # Another amount: the file decides, and the check says so.
    changed = book(מרכיבי_מנות=[head, ["xl-עוגה", "xl-סוכר", 500, "גרם"]])
    assert send(client, changed, dry_run=True)["warnings"]
    saved(client, changed)
    assert recipe(client, "xl-עוגה") == [("xl-סוכר", 500, "גרם")]
    assert items(client, "dishes", "xl-עוגה")[0]["base_price"] == pytest.approx(5)
    # A price in the file reaches the cost of the dish, although the dish itself is not in the file.
    saved(client, book(מוצרים=[["שם המוצר", "מחיר לאריזה"], ["xl-סוכר", 20]]))
    assert items(client, "dishes", "xl-עוגה")[0]["base_price"] == pytest.approx(10)


def test_the_lists_of_the_dish_screen_load(client):
    """They failed after the import of the settings service was removed from the router (found 2026-12-28)."""
    dish_id = items(client, "dishes", "xl-עוגה")[0]["id"]
    for path in ("calculation-presets", "meat-kinds", f"{dish_id}/calculation-rules"):
        assert client.get(f"/api/dishes/{path}").status_code == 200, path
