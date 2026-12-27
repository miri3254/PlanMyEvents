"""Editable desserts (user 2026-12-26). The payload shapes are described in services/dessert_rules.py."""
from sqlalchemy import Column, ForeignKey, Integer, JSON

from app.db.base import BaseModel


class DessertConfig(BaseModel):
    """One row: the dessert list, units per guest and client pricing from Settings. No row = the defaults."""
    __tablename__ = "dessert_config"

    payload = Column(JSON, nullable=False)


class EventDessertChoice(BaseModel):
    """What one event chose, plus a frozen copy of the Settings ("config") while it is approved."""
    __tablename__ = "event_dessert_choices"

    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, unique=True)
    payload = Column(JSON, nullable=False)
