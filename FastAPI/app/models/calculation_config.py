"""The numbers of the event calculations, edited in Settings (services/calculation_config.py)."""
from sqlalchemy import Column, JSON

from app.db.base import BaseModel


class CalculationConfig(BaseModel):
    """One row. No row = the defaults."""
    __tablename__ = "calculation_config"

    payload = Column(JSON, nullable=False)
