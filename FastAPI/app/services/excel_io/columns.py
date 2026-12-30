"""One column of a sheet, and how a typed cell becomes a value."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

MAX_CHOICES_IN_MESSAGE = 12


class RowError(Exception):
    """A row that cannot be saved. `field` names the column, when one column is to blame."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message, self.field = message, field


class BlockedRow(RowError):
    """A correct row that uses a name whose own row has an error. Only that error is worth reading."""


@dataclass(frozen=True)
class Column:
    header: str
    field: str
    kind: str = "text"  # text | phone | number | int | percent | bool | date | time | choice
    example: Any = None
    required: bool = False
    # choice: {what is written in the sheet: the stored value}. With `open_list` the values are only offered.
    choices: dict[str, Any] | None = None
    open_list: bool = False
    hint: str = ""
    old_header: str = ""  # the title of this column in files that were filled before it was renamed
    legacy: bool = False  # read from older files, no longer offered in the template

    @property
    def title(self) -> str:
        return f"{self.header} *" if self.required else self.header


def clean(text: Any) -> str:
    """Spaces and quote marks that look the same on the screen are the same."""
    text = str(text or "").replace("״", '"').replace("׳", "'").replace("\u00a0", " ")
    return " ".join(re.sub("[\u200e\u200f\u202a-\u202e\ufeff]", "", text).split())


def name_key(text: Any) -> str:
    return clean(text)


def _as_text(value: Any) -> str:
    if isinstance(value, bool):
        return "כן" if value else "לא"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def _as_number(value: Any, column: Column) -> float:
    if isinstance(value, bool) or isinstance(value, (date, time)):
        raise RowError(f"יש להזין מספר, ונמצא: {_as_text(value)}", column.field)
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[₪%\s]", "", str(value))
    # A comma only counts as a thousands separator ("1,200"), so "1,5" is asked about and not read as 15.
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", text):
        text = text.replace(",", "")
    if not re.fullmatch(r"-?(\d+(\.\d*)?|\.\d+)", text):
        raise RowError(f"יש להזין מספר, ונמצא: {_as_text(value)}", column.field)
    return float(text)


def _as_date(value: Any, column: Column) -> datetime:
    if isinstance(value, datetime):
        return value.replace(hour=0, minute=0, second=0, microsecond=0)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    match = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})", str(value).strip())
    if match:
        day, month, year = (int(part) for part in match.groups())
        try:
            return datetime(year + 2000 if year < 100 else year, month, day)
        except ValueError:
            pass
    raise RowError(f"התאריך לא תקין: {_as_text(value)}. יש לכתוב יום/חודש/שנה, למשל 15/03/2027", column.field)


def _as_time(value: Any, column: Column) -> str:
    if isinstance(value, (datetime, time)):
        return f"{value.hour:02d}:{value.minute:02d}"
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1:  # Excel's part of a day
        minutes = round(value * 24 * 60)
        return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(:\d{2})?", str(value).strip())
    if match and int(match[1]) < 24 and int(match[2]) < 60:
        return f"{int(match[1]):02d}:{match[2]}"
    raise RowError(f"השעה לא תקינה: {_as_text(value)}. יש לכתוב למשל 19:30", column.field)


def read_cell(value: Any, column: Column, number_format: str = "") -> Any:
    """The value to store, or None for an empty cell. Raises RowError for one that cannot be read."""
    if value is None or (isinstance(value, str) and not clean(value)):
        return None
    if isinstance(value, str) and re.fullmatch(r"#[A-Z/0!?]+", value.strip()):
        raise RowError(f"יש בתא שגיאה של אקסל ({value.strip()})", column.field)
    kind = column.kind
    if kind in ("number", "int", "percent"):
        number = _as_number(value, column)
        if kind == "percent" and isinstance(value, (int, float)) and "%" in (number_format or ""):
            number = round(number * 100, 6)  # the cell shows 30% and holds 0.3
        if kind != "int":
            return number
        if not number.is_integer():
            raise RowError(f"יש להזין מספר שלם, ונמצא: {_as_text(value)}", column.field)
        return int(number)
    if kind == "bool":
        text = clean(_as_text(value)).lower()
        if text in ("כן", "true", "1", "v", "✓", "x"):
            return True
        if text in ("לא", "false", "0"):
            return False
        raise RowError(f"יש לכתוב כן או לא, ונמצא: {_as_text(value)}", column.field)
    if kind == "date":
        return _as_date(value, column)
    if kind == "time":
        return _as_time(value, column)
    if kind == "phone":
        # Excel drops the leading zero of a phone that was typed as a number.
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            digits = _as_text(value)
            return f"0{digits}" if len(digits) in (8, 9) and not digits.startswith("0") else digits
        return _as_text(value)
    text = _as_text(value)
    if kind == "choice":
        # Words of older templates
        wanted = clean({"כלי לכל 8 סועדים": "כלי לכל שולחן", "כלי לכל 8 מקומות ערוכים": "כלי לכל שולחן ערוך",
                        "קטגוריות אירועים": "סוגי שמחה"}.get(text.strip(), text))
        for label, stored in (column.choices or {}).items():
            if clean(label) == wanted:
                return stored
        if column.open_list:
            return text
        labels = list(column.choices or {})
        shown = ", ".join(labels[:MAX_CHOICES_IN_MESSAGE]) + (" ועוד" if len(labels) > MAX_CHOICES_IN_MESSAGE else "")
        raise RowError(f"הערך '{text}' לא מוכר. אפשר לבחור: {shown}", column.field)
    return text
