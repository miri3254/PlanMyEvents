"""Dish types (salad, first course...): a list the user edits in Settings (user 2026-12-28). A dish and the
default kit of a type keep the type's name, so renaming one moves them along; one in use cannot be deleted."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dish_types import DISH_TYPES, TRAY
from app.models.calculation import DishTypeServingTemplate
from app.models.dish import Dish
from app.models.lookup import LookupData
from app.utils.errors import AppException

CATEGORY = "dish_types"
MAX_LENGTH = 30  # dishes.dish_type is String(30)


def all_types(db: Session) -> list[str]:
    rows = db.query(LookupData.value).filter(LookupData.category == CATEGORY).order_by(LookupData.display_order, LookupData.id)
    return [value for (value,) in rows] or list(DISH_TYPES)


def check_known(db: Session, value: str | None) -> None:
    if value and value not in all_types(db):
        raise AppException(422, f"סוג המנה '{value}' לא נמצא ברשימה. אפשר להוסיף אותו במסך \"כלים\", בלשונית \"ברירות מחדל לפי סוג מנה\".")


def check_length(value: str) -> None:
    if len(value) > MAX_LENGTH:
        raise AppException(422, f"השם ארוך מדי. אפשר עד {MAX_LENGTH} תווים.")


def check_not_tray(value: str) -> None:
    if value == TRAY:
        raise AppException(409, f"הסוג '{TRAY}' קבוע, כי לפיו מזמינים מנה במגשים. אי אפשר לשנות או למחוק אותו.")


def renamed(db: Session, old: str, new: str) -> None:
    """Deleted dishes too: a restored one must not come back with an unknown type."""
    check_not_tray(old)
    for model in (Dish, DishTypeServingTemplate):
        db.query(model).filter(model.dish_type == old).update({model.dish_type: new}, synchronize_session=False)


def removed(db: Session, value: str) -> None:
    check_not_tray(value)
    count = db.query(Dish).filter(Dish.dish_type == value, Dish.is_deleted == False).count()  # noqa: E712
    if count:
        raise AppException(409, f"הסוג '{value}' בשימוש ב-{count} מנות. קודם בוחרים בהן סוג אחר.")
    db.query(DishTypeServingTemplate).filter(DishTypeServingTemplate.dish_type == value).delete(synchronize_session=False)
