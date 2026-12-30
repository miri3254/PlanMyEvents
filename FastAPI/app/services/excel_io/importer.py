"""Checks a filled workbook and saves it: everything, or nothing.

The whole file runs through the ordinary services inside one database transaction. A check (dry run) and a
file with an error end in a rollback, so the check shows exactly what the import will do.
"""
from __future__ import annotations

from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import upgrade
from app.services.dish_service import DishService
from app.services.excel_io.columns import Column, BlockedRow, RowError, clean, name_key, read_cell
from app.services.excel_io.handlers import CREATED, SKIPPED, UPDATED, Handlers, readable
from app.services.excel_io.sheets import EXAMPLE_PREFIX, GROUPS, SHEETS, Sheet, sheets_of
from app.utils.app_logging import logger
from app.utils.errors import AppException
from app.utils.validation_messages import hebrew_detail

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 10_000  # per sheet
MAX_LISTED = 200  # problems and names sent to the screen
BACKUP_PREFIX = "before_import"
BACKUPS_KEPT = 10
# The sheet whose name column is the item itself: a row that failed there explains the rows that use it.
NAME_KINDS = {"products": "product", "tools": "tool", "dishes": "dish", "menus": "menu", "events": "event", "kits": "kit"}


def openpyxl_module():
    """Loaded only when Excel is used, so a computer that did not install it yet still starts."""
    try:
        import openpyxl
    except ImportError as exc:
        raise AppException(503, "כרגע אי אפשר לעבוד עם קובצי אקסל. כדאי לפנות לתמיכה") from exc
    return openpyxl


def _header(value) -> str:
    return clean(value).rstrip("* ").strip()


def _open(content: bytes):
    if not content:
        raise AppException(422, "הקובץ ריק.")
    if len(content) > MAX_FILE_BYTES:
        raise AppException(413, "הקובץ גדול מדי (עד 20MB).")
    openpyxl = openpyxl_module()
    try:
        return openpyxl.load_workbook(BytesIO(content), data_only=True)
    except (BadZipFile, KeyError, ValueError, OSError, TypeError) as exc:
        logger.info(f"Excel import: unreadable file: {exc}")
        raise AppException(422, "לא ניתן לקרוא את הקובץ. צריך קובץ אקסל בסיומת xlsx "
                                "(באקסל: שמירה בשם, חוברת עבודה של Excel).") from exc


def _by_header(sheet: Sheet) -> dict[str, Column]:
    return {_header(text): column for column in sheet.columns for text in (column.old_header, column.header) if text}


def _headers(worksheet) -> dict[int, str]:
    """{column number: header} of the first row."""
    first = next(worksheet.iter_rows(min_row=1, max_row=1), ())
    return {cell.column: _header(cell.value) for cell in first if cell.value is not None and _header(cell.value)}


def _match_sheets(workbook, group: str | None, notes: list[dict]) -> list[tuple[Sheet, object]]:
    wanted = sheets_of(group)
    by_title = {name_key(sheet.title): sheet for sheet in SHEETS}
    found: dict[str, tuple[Sheet, object]] = {}
    for worksheet in workbook.worksheets:
        if worksheet.sheet_state != "visible" or name_key(worksheet.title) == name_key("הסבר"):
            continue
        headers = set(_headers(worksheet).values())
        if not headers:
            continue
        sheet = by_title.get(name_key(worksheet.title))
        if sheet is None:  # a sheet that was renamed is known by its columns
            fits = [s for s in wanted if headers <= set(_by_header(s))
                    and {_header(c.header) for c in s.columns if c.required} <= headers]
            sheet = fits[0] if len(fits) == 1 else None
        if sheet is None:
            notes.append({"sheet": worksheet.title, "row": None, "column": None,
                          "message": "הגיליון לא מוכר ולא נקלט. שם הגיליון צריך להיות כמו בתבנית."})
        elif sheet not in wanted:
            notes.append({"sheet": worksheet.title, "row": None, "column": None,
                          "message": f"הגיליון שייך ל{GROUPS[sheet.group]} ולא נקלט כאן. קובץ עם כמה נושאים מייבאים בהגדרות."})
        elif sheet.key in found:
            notes.append({"sheet": worksheet.title, "row": None, "column": None,
                          "message": f"יש בקובץ שני גיליונות של {sheet.title}. נקלט רק הראשון."})
        else:
            found[sheet.key] = (sheet, worksheet)
    return [found[sheet.key] for sheet in SHEETS if sheet.key in found]


class _Report:
    def __init__(self):
        self.sheets: list[dict] = []
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    @staticmethod
    def _line(sheet: Sheet, row: int | None, field: str | None, message: str) -> dict:
        column = next((c.header for c in sheet.columns if c.field == field), None)
        return {"sheet": sheet.title, "row": row, "column": column, "message": message.strip()}

    def error(self, sheet: Sheet, row: int | None, message: str, field: str | None = None) -> None:
        self.errors.append(self._line(sheet, row, field, message))

    def warn(self, sheet: Sheet, row: int | None, message: str) -> None:
        line = self._line(sheet, row, None, message)
        if line not in self.warnings:
            self.warnings.append(line)

    def answer(self, applied: bool) -> dict:
        return {
            "applied": applied, "sheets": self.sheets,
            "errors": self.errors[:MAX_LISTED], "error_count": len(self.errors),
            "warnings": self.warnings[:MAX_LISTED], "warning_count": len(self.warnings),
        }


def _validation_problems(exc: ValidationError) -> list[tuple[str | None, str]]:
    """(field, text) of each problem; the column is shown beside the text, so the text does not name it."""
    result = []
    for error in exc.errors():
        loc = error.get("loc") or ()
        field = next((part for part in reversed(loc) if isinstance(part, str)), None)
        result.append((field, hebrew_detail([{**error, "loc": ()}]).rstrip(".")))
    return result


def _read_row(sheet: Sheet, cells: dict[int, object], columns: dict) -> tuple[dict, list[RowError]]:
    values, problems = {}, []
    for number, column in columns.items():
        cell = cells.get(number)
        if cell is None:
            continue
        try:
            value = read_cell(cell.value, column, cell.number_format)
        except RowError as exc:
            problems.append(exc)
            continue
        if value is not None:
            values[column.field] = value
    broken = {problem.field for problem in problems}
    problems += [RowError("חסר ערך, וזאת עמודת חובה", column.field) for column in sheet.columns
                 if column.required and column.field not in values and column.field not in broken]
    return values, problems


def _run_sheet(db: Session, handlers: Handlers, sheet: Sheet, worksheet, report: _Report) -> None:
    headers = _headers(worksheet)
    by_header = _by_header(sheet)
    columns = {number: by_header[text] for number, text in headers.items() if text in by_header}
    for text in headers.values():
        if text not in by_header:
            report.warn(sheet, 1, f"העמודה '{text}' לא מוכרת ולא נקלטה")
    missing = [column.header for column in sheet.columns if column.required and column not in columns.values()]
    if missing:
        report.error(sheet, 1, f"חסרות עמודות חובה: {', '.join(missing)}. כדאי להוריד את התבנית שוב ולהעתיק אליה את הנתונים")
        return
    first = sheet.columns[0]
    counts, names, read = Counter(), {CREATED: [], UPDATED: []}, 0
    for row in worksheet.iter_rows(min_row=2):
        cells = {cell.column: cell for cell in row if cell.value is not None and str(cell.value).strip()}
        if not cells:
            continue
        label = next((clean(cells[n].value) for n, column in columns.items() if column is first and n in cells), "")
        number = row[0].row
        if label.startswith(EXAMPLE_PREFIX):
            counts["example"] += 1
            continue
        if sheet.prefilled and len(cells) == 1 and label:
            continue  # a setting that was left without a value
        read += 1
        if read > MAX_ROWS:
            report.error(sheet, number, f"יש יותר מ־{MAX_ROWS:,} שורות בגיליון. צריך לחלק אותו לכמה קבצים")
            break
        values, problems = _read_row(sheet, cells, columns)
        handlers.warnings = []
        if not problems:
            try:
                result = getattr(handlers, sheet.handler)(dict(values))
                counts[result] += 1
                if result in names and label not in names[result]:
                    names[result].append(label)
            except RowError as exc:
                problems.append(exc)
            except ValidationError as exc:
                problems += [RowError(message, field) for field, message in _validation_problems(exc)]
            except Exception as exc:  # noqa: BLE001 - every row is reported, and an error rolls everything back
                text = readable(exc)
                if text is None:
                    logger.error(f"Excel import, {sheet.key} row {number}: {exc}", exc_info=True)
                    text = "השורה לא נקלטה בגלל תקלה. הפרטים נרשמו ביומן"
                problems.append(RowError(text))
        if problems:
            db.rollback()
            if sheet.key in NAME_KINDS:
                handlers.failed.add((NAME_KINDS[sheet.key], name_key(label)))
            for problem in problems:
                if isinstance(problem, BlockedRow):
                    continue  # the error it waits for is already in the list
                report.error(sheet, number, problem.message, problem.field)
        else:
            for message in handlers.warnings:
                report.warn(sheet, number, message)
    report.sheets.append({
        "key": sheet.key, "title": sheet.title, "created": counts[CREATED], "updated": counts[UPDATED],
        "unchanged": counts[SKIPPED], "example_skipped": counts["example"] > 0,
        "created_names": names[CREATED][:MAX_LISTED], "updated_names": names[UPDATED][:MAX_LISTED],
    })


def _recipe_rows(sheets: list[tuple[Sheet, object]]) -> dict[tuple[str, str], list[dict]]:
    """The rows of the recipes sheet by (dish, product), read ahead: see Handlers.ingredient."""
    result: dict[tuple[str, str], list[dict]] = {}
    for sheet, worksheet in sheets:
        if sheet.key != "ingredients":
            continue
        by_header = _by_header(sheet)
        columns = {number: by_header[text] for number, text in _headers(worksheet).items() if text in by_header}
        for row in worksheet.iter_rows(min_row=2):
            values, problems = _read_row(sheet, {cell.column: cell for cell in row if cell.value is not None}, columns)
            if not problems and not clean(values["dish"]).startswith(EXAMPLE_PREFIX):
                result.setdefault((name_key(values["dish"]), name_key(values["product"])), []).append(values)
    return result


def _run(db: Session, sheets: list[tuple[Sheet, object]], report: _Report) -> None:
    handlers = Handlers(db)
    handlers.recipe_rows = _recipe_rows(sheets)
    # The lists and the units come first: the other sheets use values that the same file adds to them.
    sheets = sorted(sheets, key=lambda pair: pair[0].key not in ("lists", "units"))
    dessert_sheets = [sheet for sheet, _ in sheets if sheet.key in ("desserts", "dessert_sets", "general")]
    for sheet, worksheet in sheets:
        # A change of a price or of a recipe line updates the cost of the dish. Once at the end of the
        # sheet gives the same result, without calculating the same dish again for every row.
        db.info["dish_costs_later"] = waiting = set()
        try:
            _run_sheet(db, handlers, sheet, worksheet, report)
        finally:
            del db.info["dish_costs_later"]
        if waiting:
            DishService(db).recalc_costs(waiting)
            db.commit()
        if dessert_sheets and sheet is dessert_sheets[-1]:
            try:
                handlers.save_desserts()
            except (AppException, ValidationError) as exc:
                db.rollback()
                report.error(sheet, None, readable(exc) or "הקינוחים לא נשמרו: אחד הערכים לא תקין")


def _backup() -> str | None:
    url = get_settings().DATABASE_URL
    if not url.startswith("sqlite:///") or ":memory:" in url:
        return None
    live = Path(url.replace("sqlite:///", "", 1))
    if not live.is_file():
        return None
    name = upgrade.backup_beside(live, BACKUP_PREFIX).name
    for old in sorted((live.parent / "backups").glob(f"{BACKUP_PREFIX}_*.db"))[:-BACKUPS_KEPT]:
        old.unlink()
    return name


def import_workbook(db: Session, content: bytes, group: str | None = None, dry_run: bool = True) -> dict:
    if group not in (None, "", "all") and group not in GROUPS:
        raise AppException(404, "הנושא לא מוכר")
    report = _Report()
    sheets = _match_sheets(_open(content), group, report.warnings)
    if not sheets:
        raise AppException(422, "לא נמצא בקובץ גיליון שמתאים לכאן. " + (
            report.warnings[0]["message"] if report.warnings else "צריך להוריד את התבנית ולמלא אותה."))
    engine = db.get_bind()
    db.close()  # let go of this request's own read of the data
    backup = None
    with engine.connect() as connection:
        transaction = connection.begin()
        # Opened by hand: the driver opens it only at the first change, and then a savepoint would save by itself.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        # Each commit() of a service closes a savepoint inside the transaction; nothing is final until the end.
        inner = Session(bind=connection, autoflush=False, join_transaction_mode="create_savepoint")
        try:
            _run(inner, sheets, report)
            order = [sheet.key for sheet in SHEETS]
            report.sheets.sort(key=lambda sheet: order.index(sheet["key"]))
            changes = any(sheet["created"] or sheet["updated"] for sheet in report.sheets)
            apply = not dry_run and not report.errors and changes
            if apply:
                backup = _backup()  # reads the data as it was: nothing of this import is final yet
        except SQLAlchemyError:
            transaction.rollback()
            raise
        finally:
            inner.close()
        if apply:
            transaction.commit()
            logger.info(f"Excel import saved: {[(s['key'], s['created'], s['updated']) for s in report.sheets]}")
        elif transaction.is_active:
            transaction.rollback()
    return {**report.answer(apply), "backup": backup}
