"""One event, two meals: each meal has its own menu and guests; the event shows all meals and a
combined price (user 2026-12-09)."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.models.menu import MenuTemplate
from app.schemas.event import EventCreate, EventMealCreate, EventOwnerCreate
from app.services.event_service import EventService
from app.services.unit_conversion_service import UnitConversionService
from app.utils.errors import AppException


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    UnitConversionService(session).seed_system_conversions()
    session.add_all([
        MenuTemplate(menu_type="ליל שבת", name="תפריט מנצח ליל שבת", min_guests=1, base_price_per_guest=100, kosher_type="בשרי"),
        MenuTemplate(menu_type="שבת יום", name="תפריט מנצח שבת יום", min_guests=1, base_price_per_guest=80, kosher_type="בשרי"),
    ])
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def test_second_meal_copies_event_and_keeps_own_menu(db):
    svc = EventService(db)
    first = svc.create_event(EventCreate(name="שבת חתן כהן", menu_type="ליל שבת", date=datetime(2026, 12, 25, 18),
                                         event_time="18:30", guest_count=100, city="בני ברק", is_real_dishes=True,
                                         owners=[EventOwnerCreate(name="כהן", phone="050-1234567")]))
    assert first["meals"] == [] and first["meals_total_price"] is None

    second = svc.create_meal(first["id"], EventMealCreate(menu_type="שבת יום", guest_count=80,
                                                          date=datetime(2026, 12, 26, 12), event_time="12:00"))
    assert second["parent_event_id"] == first["id"]
    assert second["name"] == "שבת חתן כהן – תפריט מנצח שבת יום"
    assert second["city"] == "בני ברק" and second["is_real_dishes"] is True
    assert second["guest_count"] == 80 and second["menu_type"] == "שבת יום"
    assert [o["name"] for o in second["owners"]] == ["כהן"]

    again = svc.get_event(first["id"])
    assert [m["menu_name"] for m in again["meals"]] == ["תפריט מנצח ליל שבת", "תפריט מנצח שבת יום"]
    assert [m["is_current"] for m in again["meals"]] == [True, False]
    assert again["meals_total_price"] == pytest.approx(sum(m["price"] for m in again["meals"]))

    # A meal added from the second meal still hangs on the first one.
    third = svc.create_meal(second["id"], EventMealCreate(menu_type="ליל שבת"))
    assert third["parent_event_id"] == first["id"] and third["guest_count"] == 100
    assert len(svc.get_event(second["id"])["meals"]) == 3


def test_meal_needs_existing_menu(db):
    svc = EventService(db)
    first = svc.create_event(EventCreate(name="א", menu_type="ליל שבת", date=datetime(2026, 12, 25, 18), guest_count=10))
    with pytest.raises(AppException):
        svc.create_meal(first["id"], EventMealCreate(menu_type="לא קיים"))
