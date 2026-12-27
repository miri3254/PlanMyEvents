"""Driver sheet rich text: built-in default -> Settings default -> per-event copy (user 2026-11-30)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.driver_instructions import DRIVER_TEXT_SECTIONS
from app.core.waiter_instructions import WAITER_TEXT_SECTIONS
from app.models.document_text import DocumentText
from app.utils.errors import AppException
from app.utils.rich_text import sanitize


TEXT_GROUPS = {"driver": DRIVER_TEXT_SECTIONS, "waiter": WAITER_TEXT_SECTIONS}
TEXT_SECTIONS = {**DRIVER_TEXT_SECTIONS, **WAITER_TEXT_SECTIONS}


class DocumentTextService:
    def __init__(self, db: Session):
        self.db = db

    def _rows(self, event_id: int | None) -> dict[str, DocumentText]:
        query = self.db.query(DocumentText).filter(DocumentText.is_deleted == False)  # noqa: E712
        query = query.filter(DocumentText.event_id.is_(None)) if event_id is None else query.filter(DocumentText.event_id == event_id)
        return {row.key: row for row in query.all()}

    @staticmethod
    def _check_key(key: str) -> None:
        if key not in TEXT_SECTIONS:
            raise AppException(404, f"טקסט לא מוכר: {key}")

    @staticmethod
    def _group(key: str) -> str:
        return next(name for name, sections in TEXT_GROUPS.items() if key in sections)

    # ── defaults (Settings) ──
    def defaults(self, group: str = "driver") -> list[dict]:
        if group not in TEXT_GROUPS:
            raise AppException(404, "קבוצת הטקסטים לא מוכרת")
        saved = self._rows(None)
        return [
            {"key": key, "title": title, "html": saved[key].html if key in saved else html, "is_custom": key in saved}
            for key, (title, html) in TEXT_GROUPS[group].items()
        ]

    def default_html(self, key: str) -> str:
        row = self._rows(None).get(key)
        return row.html if row else TEXT_SECTIONS[key][1]

    def set_default(self, key: str, html: str) -> list[dict]:
        self._check_key(key)
        clean = sanitize(html)
        row = self._rows(None).get(key)
        if clean == sanitize(TEXT_SECTIONS[key][1]):
            if row:
                self.db.delete(row)
        elif row:
            row.html = clean
        else:
            self.db.add(DocumentText(key=key, event_id=None, html=clean))
        self.db.commit()
        return self.defaults(self._group(key))

    def reset_default(self, key: str) -> list[dict]:
        self._check_key(key)
        row = self._rows(None).get(key)
        if row:
            self.db.delete(row)
            self.db.commit()
        return self.defaults(self._group(key))

    # ── per event ──
    def event_overrides(self, event_id: int) -> dict[str, str]:
        return {key: row.html for key, row in self._rows(event_id).items() if key in DRIVER_TEXT_SECTIONS}

    def replace_event_overrides(self, event_id: int, texts: dict[str, str | None] | None) -> None:
        """None/empty or equal to the current default -> the event follows the default again."""
        if texts is None:
            return
        rows = self._rows(event_id)
        for key, html in texts.items():
            if key not in DRIVER_TEXT_SECTIONS:
                continue
            clean = sanitize(html) if html else ""
            row = rows.get(key)
            if not clean or clean == sanitize(self.default_html(key)):
                if row:
                    self.db.delete(row)
            elif row:
                row.html = clean
            else:
                self.db.add(DocumentText(key=key, event_id=event_id, html=clean))
        self.db.flush()

    def resolve(self, key: str, event_id: int | None) -> str:
        if event_id is not None:
            row = self._rows(event_id).get(key)
            if row:
                return row.html
        return self.default_html(key)
