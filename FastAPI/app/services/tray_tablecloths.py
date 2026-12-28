"""Tablecloths of a tray event (user 2026-12-27): not calculated from the guests. Each event has its own
number; until one is typed it is the number of its menu (menu_templates.tray_tablecloths, user 2026-12-28),
and when the menu has none, the default, 2, edited in Settings.
Stored as one lookup_data row: category "tray_tablecloths_default".
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.lookup import LookupData

CATEGORY = "tray_tablecloths_default"
DEFAULT = 2
MAXIMUM = 1000


def _row(db: Session) -> LookupData | None:
    return db.query(LookupData).filter(LookupData.category == CATEGORY).first()


def get_default(db: Session) -> int:
    row = _row(db)
    try:
        return max(0, int(row.value)) if row else DEFAULT
    except (TypeError, ValueError):
        return DEFAULT


def set_default(db: Session, quantity: int) -> int:
    row = _row(db)
    if row:
        row.value = str(int(quantity))
    else:
        db.add(LookupData(category=CATEGORY, value=str(int(quantity)), display_order=0, is_default=0))
    db.commit()
    return get_default(db)
