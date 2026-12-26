"""Unusual guest count: above this number the event form warns, never blocks (item 9, 2026-12-26).

Edited in Settings. The default is the maximum the quick "new event" dialog already used.
Stored as one lookup_data row: category "guest_count_warning".
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.lookup import LookupData

CATEGORY = "guest_count_warning"
DEFAULT_LIMIT = 1000


def _row(db: Session, category: str):
    return db.query(LookupData).filter(LookupData.category == category).first()


def get_limit(db: Session, category: str = CATEGORY, default: int = DEFAULT_LIMIT) -> int:
    row = _row(db, category)
    try:
        return max(1, int(row.value)) if row else default
    except (TypeError, ValueError):
        return default


def set_limit(db: Session, limit: int, category: str = CATEGORY, default: int = DEFAULT_LIMIT) -> int:
    row = _row(db, category)
    if row:
        row.value = str(int(limit))
    else:
        db.add(LookupData(category=category, value=str(int(limit)), display_order=0, is_default=0))
    db.commit()
    return get_limit(db, category, default)


def warning(limit: int, guests: int | None) -> str | None:
    if (guests or 0) > limit:
        return f"מספר אורחים חריג: {guests:,}. כדאי לוודא שלא נוספה ספרה בטעות (האזהרה מופיעה מעל {limit:,})."
    return None
