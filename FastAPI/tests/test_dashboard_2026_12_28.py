"""Dashboard findings of 2026-12-28: upcoming events and the change against the period before."""
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.enums import EventStatus
from app.db.base import Base
from app.models.event import Event
from app.services.dashboard_service import DashboardService


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


def add(db, offset: int, status=EventStatus.APPROVED, hour: int = 20, **fields) -> Event:
    event = Event(name=f"אירוע {offset} {status.value}", date=datetime.combine(date.today() + timedelta(days=offset), time(hour)),
                  guest_count=10, status=status, menu_type="תפריט", **fields)
    db.add(event)
    db.commit()
    return event


def test_upcoming_has_the_whole_last_day_and_no_closed_events(db):
    last, draft = add(db, 10), add(db, 3, EventStatus.DRAFT)
    add(db, 11, hour=0)
    add(db, 2, EventStatus.CANCELLED)
    add(db, 1, EventStatus.COMPLETED)
    assert [e["id"] for e in DashboardService(db).get_upcoming_events(10)] == [draft.id, last.id]


def test_change_needs_a_period_before(db):
    add(db, -5, EventStatus.COMPLETED, final_price=1000)
    data = DashboardService(db).get_profitability_dashboard(1)
    assert data["total_revenue"] == 1000 and data["revenue_vs_last_period"] is None and data["profit_vs_last_period"] is None


def test_better_result_after_a_loss_is_a_rise(db, monkeypatch):
    add(db, -5, EventStatus.COMPLETED, final_price=300)
    add(db, -45, EventStatus.COMPLETED, final_price=100)
    real = DashboardService._calculate_event_profitability
    monkeypatch.setattr(DashboardService, "_calculate_event_profitability",
                        lambda self, event: {**real(self, event), "gross_profit": 100 if event.final_price == 300 else -100})
    data = DashboardService(db).get_profitability_dashboard(1)
    assert data["revenue_vs_last_period"] == 200 and data["profit_vs_last_period"] == 200
