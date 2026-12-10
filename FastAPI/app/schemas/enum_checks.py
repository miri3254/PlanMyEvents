"""Shared checks: a Hebrew enum value must be one the database column accepts.

A value outside the enum used to be stored anyway and then crashed every list
that contained the row, so it is rejected here, before anything is saved.
"""
from enum import Enum
from typing import Optional, Type


def check_enum_value(value: Optional[str], enum_cls: Type[Enum], label: str) -> Optional[str]:
    if value is None:
        return value
    if isinstance(value, enum_cls):
        return value.value
    text = str(value).strip()
    for member in enum_cls:
        if text in (member.value, member.name):
            return member.value
    allowed = ", ".join(m.value for m in enum_cls)
    raise ValueError(f"{label} לא תקין: '{text}'. ערכים אפשריים: {allowed}")
