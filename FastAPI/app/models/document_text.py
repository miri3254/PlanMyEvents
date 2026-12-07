"""Caterer-editable rich text for printed documents (driver sheets), user 2026-11-30.

event_id NULL  = the default from Settings (overrides the built-in text in core/driver_instructions.py).
event_id set   = this event's own edited copy (wins over the default).
"""
from sqlalchemy import Column, ForeignKey, Integer, String, Text, UniqueConstraint

from app.db.base import BaseModel


class DocumentText(BaseModel):
    __tablename__ = "document_texts"
    __table_args__ = (UniqueConstraint("key", "event_id", name="uq_document_texts_key_event"),)

    key = Column(String(100), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=True, index=True)
    html = Column(Text, nullable=False, default="")
