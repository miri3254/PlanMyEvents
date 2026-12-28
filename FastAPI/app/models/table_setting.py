"""Per-guest tool sets, edited in Settings (user 2026-12-27). Shapes: services/table_setting_rules.py."""
from sqlalchemy import Boolean, Column, JSON, String

from app.db.base import BaseModel


class TableSettingKind(BaseModel):
    """One set. Every group has exactly one default, used by a menu that did not choose another and whose
    calculation row has no default set of its own."""
    __tablename__ = "table_setting_kinds"

    name = Column(String(255), nullable=False)
    group = Column(String(20), nullable=False, index=True)  # disposable / real / tray
    is_default = Column(Boolean, nullable=False, default=False)
    default_profiles = Column(JSON, nullable=True)  # keys of calculation rows: also the default of their menus
    items = Column(JSON, nullable=False, default=list)
