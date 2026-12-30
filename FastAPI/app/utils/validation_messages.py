"""Hebrew text for request validation errors (item 39, 2026-12-26).

FastAPI answers a bad request with a list of English technical errors. The screens show `detail`
as it is, so it is turned here, once for every endpoint, into one Hebrew sentence per problem.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

MAX_MESSAGES = 5

FIELD_LABELS = {
    "name": "שם", "name_hebrew": "שם", "category": "קטגוריה", "sub_category": "סוג כלי", "unit": "יחידת מידה",
    "kosher_type": "כשרות", "quantity": "כמות", "quantity_in_stock": "כמות במלאי", "min_stock_level": "מלאי מינימום",
    "price_per_unit": "מחיר ליחידה", "estimated_price": "מחיר משוער", "package_quantity": "כמות באריזה",
    "package_price": "מחיר לאריזה", "drink_type": "סוג שתייה", "base_price": "עלות", "client_price": "מחיר ללקוח",
    "serving_size": "מספיק ל־", "yield_quantity": "כמות שיוצאת מהמתכון", "yield_unit": "יחידת הכמות שיוצאת",
    "dish_type": "סוג מנה", "tray_guests": "לכמה סועדים מגש מספיק", "tray_portions": "כמה מנות מגש מכיל", "dish_id": "מנה", "product_id": "מוצר", "tool_id": "כלי", "category_id": "קטגוריה",
    "menu_type": "תפריט", "template_id": "תפריט", "event_category": "סוג השמחה", "date": "תאריך",
    "event_time": "שעת האירוע", "hebrew_date": "תאריך עברי", "guest_count": "מספר אורחים", "address": "כתובת",
    "city": "עיר", "venue_name": "שם האולם", "floor": "קומה", "access_code": "קוד כניסה",
    "phone": "טלפון", "email": "אימייל", "onsite_contact_name": "איש קשר במקום",
    "onsite_contact_phone": "טלפון איש קשר במקום", "hall_owner_name": "בעל האולם",
    "hall_owner_phone": "טלפון בעל האולם", "dishware_type": "סוג הכלים", "final_price": "מחיר סופי",
    "status": "סטטוס", "min_guests": "מינימום אורחים", "base_price_per_guest": "מחיר לסועד",
    "real_dishes_extra_per_guest": "תוספת כלים אמיתיים לסועד", "tray_price": "מחיר למגש",
    "tray_cost": "עלות למגש", "units_per_guest": "יחידות לסועד", "tray_quantity": "כמות מגשים", "quota": "מספר מנות לבחירה",
    "extra_charge": "תוספת מחיר", "display_order": "סדר הצגה",
    "box_type": "סוג ארגז", "notes": "הערות", "value": "ערך", "limit": "סף האזהרה", "hours": "מספר שעות",
    "tray_tablecloths": "מספר מפות", "serving_mode": "צורת הגשה", "quantity_basis": "בסיס הכמות", "ids": "פריטים",
}
ROW_LABELS = {
    "owners": "בעל אירוע", "ingredients": "מרכיב", "items": "שורה", "rows": "שורה", "boxes": "ארגז",
    "disposable_setting_id": "עריכת שולחן בחד פעמי", "real_setting_id": "עריכת שולחן בכלים אמיתיים", "tray_setting_id": "חד פעמי ספייר",
}
_HEBREW = re.compile("[\u0590-\u05FF]")


def has_hebrew(text: Any) -> bool:
    return bool(_HEBREW.search(str(text or "")))


def _place(loc: Iterable[Any]) -> tuple[str, str]:
    """('בעל אירוע 2', 'טלפון') for ('body', 'owners', 1, 'phone'); unknown field names stay out."""
    parts = list(loc)[1:]
    rows = []
    for index, part in enumerate(parts):
        if isinstance(part, int):
            parent = parts[index - 1] if index else None
            rows.append(f"{ROW_LABELS.get(parent, 'שורה')} {part + 1}")
    names = [p for p in parts if isinstance(p, str)]
    return ", ".join(rows), FIELD_LABELS.get(names[-1], "") if names else ""


def _number(value: Any) -> str:
    return f"{value:,g}" if isinstance(value, (int, float)) and abs(value) < 1_000_000 else str(value)


def _problem(error: dict, label: str) -> str:
    kind, ctx = error.get("type", ""), error.get("ctx") or {}
    subject = f"{label}: " if label else ""
    if kind == "value_error":
        text = str(ctx.get("error") or "")
        return text if has_hebrew(text) else f"{subject}ערך לא תקין"
    if kind == "missing" or (kind in ("string_too_short", "too_short") and ctx.get("min_length") == 1):
        return f"יש למלא {label}" if label else "חסר מידע חובה"
    if error.get("input") is None:
        return f"{subject}יש להזין ערך"
    if kind == "string_too_long":
        return f"{subject}הטקסט ארוך מדי (עד {ctx.get('max_length')} תווים)"
    if kind == "greater_than_equal":
        return f"{subject}הערך חייב להיות {_number(ctx.get('ge'))} או יותר"
    if kind == "greater_than":
        return f"{subject}הערך חייב להיות גדול מ־{_number(ctx.get('gt'))}"
    if kind == "less_than_equal":
        return f"{subject}הערך חייב להיות {_number(ctx.get('le'))} או פחות"
    if kind == "less_than":
        return f"{subject}הערך חייב להיות קטן מ־{_number(ctx.get('lt'))}"
    if kind == "int_from_float":
        return f"{subject}יש להזין מספר שלם"
    if kind.startswith(("int_", "float_", "decimal_", "finite_")):
        return f"{subject}יש להזין מספר"
    if kind.startswith(("date", "time")):
        return f"{subject}התאריך או השעה לא תקינים"
    if kind in ("literal_error", "enum", "string_pattern_mismatch"):
        return f"{subject}הערך שנבחר לא מוכר"
    return f"{subject}ערך לא תקין"


def hebrew_detail(errors: Iterable[dict]) -> str:
    messages: list[str] = []
    for error in errors:
        if error.get("type") == "json_invalid":
            return "הנתונים שנשלחו לא תקינים. כדאי לרענן את המסך ולנסות שוב."
        row, label = _place(error.get("loc") or ())
        text = _problem(error, label)
        text = f"{row}: {text}" if row else text
        if text not in messages:
            messages.append(text)
    extra = len(messages) - MAX_MESSAGES
    shown = ". ".join(messages[:MAX_MESSAGES]) or "הנתונים לא תקינים"
    return f"{shown}. ועוד {extra} שגיאות." if extra > 0 else f"{shown}."


# Answers the framework itself gives, always in English.
STATUS_MESSAGES = {
    400: "הבקשה לא תקינה", 401: "נדרשת התחברות", 403: "אין הרשאה לפעולה הזאת",
    404: "המידע המבוקש לא נמצא", 405: "הפעולה לא נתמכת", 409: "הפעולה מתנגשת עם נתונים קיימים",
    413: "הקובץ גדול מדי", 422: "הנתונים לא תקינים",
}


def hebrew_http_detail(status_code: int, detail: Any) -> Any:
    if not isinstance(detail, str) or has_hebrew(detail):
        return detail
    return STATUS_MESSAGES.get(status_code, "אירעה תקלה. אפשר לנסות שוב." if status_code >= 500 else "הפעולה נכשלה")


def with_reason(message: str, error: Exception) -> str:
    """'שגיאה בעדכון המלאי: …' with the reason only when it is readable; the rest is in the log."""
    return f"{message}: {error}" if has_hebrew(error) else f"{message}. יש לנסות שוב."
