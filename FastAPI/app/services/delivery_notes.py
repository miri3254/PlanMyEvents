"""The ready-made delivery notes ticked in an event, edited in Settings (user 2026-12-27).

The screen sends the whole list. A text that is no longer in it is only hidden: events that already ticked
it keep it as it was, so rewording a note never changes the sheet of an existing event.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.event import DeliveryNoteTemplate


def get_notes(db: Session) -> list[DeliveryNoteTemplate]:
    return (db.query(DeliveryNoteTemplate)
            .filter(DeliveryNoteTemplate.is_deleted == False)  # noqa: E712
            .order_by(DeliveryNoteTemplate.display_order, DeliveryNoteTemplate.id).all())


def save_notes(db: Session, notes: list[str]) -> list[DeliveryNoteTemplate]:
    rows = {row.note: row for row in db.query(DeliveryNoteTemplate).all()}  # with the hidden ones: the text is unique
    wanted = list(dict.fromkeys(notes))
    for row in rows.values():
        row.is_deleted = row.note not in wanted
    for order, note in enumerate(wanted):
        if note in rows:
            rows[note].display_order = order
        else:
            db.add(DeliveryNoteTemplate(note=note, display_order=order))
    db.commit()
    return get_notes(db)
