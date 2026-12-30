"""The workbook to download: the columns, an example in the first row, lists to choose from, and an explanation."""
from __future__ import annotations

from io import BytesIO

from sqlalchemy.orm import Session

from app.routers.lookup import get_lookup_data
from app.services import dish_type_list
from app.services.calculation_config import CalculationConfigService
from app.services.excel_io.columns import Column
from app.services.excel_io.importer import openpyxl_module
from app.services.excel_io.sheets import GROUPS, Sheet, sheets_of
from app.utils.errors import AppException

LAST_ROW = 2000  # lists and formats are ready down to this row
EXPLANATION = [
    "איך ממלאים את הקובץ",
    "השורה הראשונה בכל גיליון היא דוגמה, והיא מתחילה במילה \"דוגמה:\". היא לא נקלטת במערכת, ואפשר להשאיר אותה בקובץ.",
    "ממלאים מהשורה שמתחתיה. עמודה עם כוכבית היא חובה, ובמעבר על הכותרת מופיע הסבר.",
    "שם שכבר קיים במערכת, כתוב בדיוק אותו דבר, מתעדכן. שם אחר נוסף כחדש.",
    "תא ריק לא משנה ולא מוחק כלום. כדי למחוק ערך קיים עורכים אותו במסך עצמו.",
    "גיליון שלא צריך אפשר להשאיר ריק או למחוק. לא משנים את שמות הגיליונות והכותרות.",
    "לפני השמירה המערכת מציגה מה יתווסף ומה יתעדכן. אם יש שגיאה בקובץ, לא נשמר ממנו כלום.",
]


def _choices(column: Column, db: Session) -> list[str]:
    if column.kind == "bool":
        return ["כן", "לא"]
    if column.field == "event_category":
        return get_lookup_data(db).get("event_categories", [])
    if column.field == "category" and column.open_list:
        return get_lookup_data(db)["product_categories"]
    if column.field == "dish_type":
        return dish_type_list.all_types(db)
    if column.field == "tablecloth_profile":
        return [row["name"] for row in CalculationConfigService(db).get()["menu_rows"]]
    return list(column.choices or {})


def build_template(db: Session, group: str | None = None) -> bytes:
    if group not in (None, "", "all") and group not in GROUPS:
        raise AppException(404, "הנושא לא מוכר")
    openpyxl = openpyxl_module()
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    fill = PatternFill("solid", fgColor="E8590C")
    required_fill = PatternFill("solid", fgColor="B8430A")
    example_fill = PatternFill("solid", fgColor="FFF1E6")
    line = Border(bottom=Side(style="thin", color="E0D8CC"))
    lists: list[list[str]] = []

    def list_range(values: list[str]) -> str:
        if values not in lists:
            lists.append(values)
        letter = get_column_letter(lists.index(values) + 1)
        return f"'ערכים'!${letter}$1:${letter}${len(values)}"

    def add(sheet: Sheet) -> None:
        ws = workbook.create_sheet(sheet.title)
        ws.sheet_view.rightToLeft = True
        ws.freeze_panes = "B2"
        ws.row_dimensions[1].height = 32
        for number, (column, example) in enumerate(((c, e) for c, e in zip(sheet.columns, sheet.example) if not c.legacy), start=1):
            letter = get_column_letter(number)
            header = ws.cell(1, number, column.title)
            header.font = Font(bold=True, color="FFFFFF")
            header.fill = required_fill if column.required else fill
            header.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            notes = [text for text in ("חובה" if column.required else "", column.hint, sheet.hint if number == 1 else "") if text]
            if notes:
                header.comment = Comment(". ".join(note.rstrip(".") for note in notes), "PlanMyEvents", width=260, height=110)
            if isinstance(example, bool):
                example = "כן" if example else "לא"
            cell = ws.cell(2, number, example if example != "" else None)
            cell.font = Font(italic=True, color="7A6A58")
            cell.fill = example_fill
            cell.border = line
            ws.column_dimensions[letter].width = min(46, max(13, len(column.title) + 4, len(str(example or "")) + 4))
            if column.kind in ("text", "phone", "date", "time") and not sheet.prefilled:
                # As text, so Excel does not drop the zero of a phone or turn a day into a month.
                ws.column_dimensions[letter].number_format = "@"
                for row in range(2, 302):
                    ws.cell(row, number).number_format = "@"
            values = _choices(column, db)
            if values:
                rule = DataValidation(type="list", formula1=list_range(values), allow_blank=True)
                rule.showErrorMessage = not column.open_list
                rule.errorTitle, rule.error = "ערך לא מוכר", "יש לבחור ערך מהרשימה"
                ws.add_data_validation(rule)
                rule.add(f"{letter}3:{letter}{LAST_ROW}")
        for offset, label in enumerate(sheet.prefilled):
            ws.cell(3 + offset, 1, label)

    for sheet in sheets_of(group):
        add(sheet)

    help_sheet = workbook.create_sheet("הסבר")
    help_sheet.sheet_view.rightToLeft = True
    help_sheet.column_dimensions["A"].width = 30
    help_sheet.column_dimensions["B"].width = 90
    for number, text in enumerate(EXPLANATION, start=1):
        cell = help_sheet.cell(number, 1, text)
        cell.font = Font(bold=number == 1, size=14 if number == 1 else 11)
        help_sheet.merge_cells(start_row=number, start_column=1, end_row=number, end_column=2)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        help_sheet.row_dimensions[number].height = 26
    for number, sheet in enumerate(sheets_of(group), start=len(EXPLANATION) + 2):
        help_sheet.cell(number, 1, sheet.title).font = Font(bold=True)
        help_sheet.cell(number, 2, sheet.hint).alignment = Alignment(wrap_text=True)

    values_sheet = workbook.create_sheet("ערכים")
    values_sheet.sheet_state = "hidden"
    for number, values in enumerate(lists, start=1):
        for row, value in enumerate(values, start=1):
            values_sheet.cell(row, number, value)
    workbook.active = 0
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
