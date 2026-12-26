"""Phone and e-mail of an event's contacts (item 34, 2026-12-26).

Lenient on purpose: the field may hold two numbers, an extension or a short note beside the number.
"""
from __future__ import annotations

import re

from app.utils.errors import AppException

MIN_PHONE_DIGITS = 7
_STAR_NUMBER = re.compile(r"\*\d{3,6}")
_EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;.]+(\.[^@\s,;.]+)+")


def _clean(value: str | None) -> str | None:
    return (value or "").strip() or None


def is_phone(text: str) -> bool:
    return sum(ch.isdigit() for ch in text) >= MIN_PHONE_DIGITS or bool(_STAR_NUMBER.search(text))


def is_email(text: str) -> bool:
    return bool(_EMAIL.fullmatch(text))


def check_contacts(data, known: set[str]) -> None:
    """Trim the contact fields of an event payload and refuse a wrong one, saying which.
    `known` holds the values the event already has: an old wrong one never blocks another edit."""
    known = {(value or "").strip() for value in known}

    def check(owner, field: str, label: str, valid, example: str) -> None:
        if field not in owner.model_fields_set:
            return
        text = _clean(getattr(owner, field))
        if text and text not in known and not valid(text):
            raise AppException(422, f"{label} לא תקין: '{text}'. {example}")
        setattr(owner, field, text)

    phone_help = f"יש להזין מספר עם {MIN_PHONE_DIGITS} ספרות לפחות, למשל 050-1234567."
    for index, owner in enumerate(data.owners or [], start=1):
        whose = "של בעל האירוע" + (f" {index}" if len(data.owners) > 1 else "")
        check(owner, "phone", f"הטלפון {whose}", is_phone, phone_help)
        check(owner, "email", f"האימייל {whose}", is_email, "יש להזין כתובת מלאה, למשל name@example.com.")
    check(data, "onsite_contact_phone", "הטלפון של איש הקשר במקום", is_phone, phone_help)
    check(data, "hall_owner_phone", "הטלפון של בעל האולם", is_phone, phone_help)


def known_contacts(event) -> set[str]:
    values = [event.onsite_contact_phone, event.hall_owner_phone]
    for owner in event.owners or []:
        values += [owner.phone, owner.email]
    return {value for value in values if value}
