"""Stock deduction/restore safety (audit 2026-12-07)."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.enums import EventStatus, ProductCategory, UnitType
from app.db.base import Base
from app.models.calculation import DishCalculationRule
from app.models.dish import Dish, DishIngredient
from app.models.event import Event, EventDish
from app.models.product import Product
from app.services.event_calculation_service import EventCalculationService
from app.services.event_service import EventService
from app.services.unit_conversion_service import UnitConversionService
from app.utils.errors import AppException


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    UnitConversionService(session).seed_system_conversions()
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def setup(db, stock=100):
    meat = Product(name="בקר", unit=UnitType.KG, quantity_in_stock=stock, category=ProductCategory.DRY)
    db.add(meat)
    db.flush()
    stew = Dish(name="תבשיל", serving_size=1)
    soup = Dish(name="מרק", serving_size=1)
    db.add_all([stew, soup])
    db.flush()
    db.add(DishIngredient(dish_id=stew.id, product_id=meat.id, quantity=1, unit=UnitType.KG))
    db.add(DishIngredient(dish_id=soup.id, product_id=meat.id, quantity=1, unit=UnitType.KG))
    # The stew's own rule computes the beef: 10 guests / 6... use a fixed custom factor.
    db.add(DishCalculationRule(dish_id=stew.id, rule_type="custom_product", name="בקר", product_id=meat.id,
                               params={"basis": "guest", "factor": 0.5, "unit": 'ק"ג'}, is_active=True))
    event = Event(name="א", event_category="אירוע רגיל", menu_type="אירוע רגיל", guest_count=10,
                  date=datetime(2026, 7, 1, 18), status=EventStatus.APPROVED)
    db.add(event)
    db.flush()
    db.add(EventDish(event_id=event.id, dish_id=stew.id, quantity=2))
    db.add(EventDish(event_id=event.id, dish_id=soup.id, quantity=3))
    db.commit()
    db.refresh(event)
    return event, meat


def test_rule_covers_only_its_own_dish_recipe_line(db):
    event, meat = setup(db)
    moves = EventService(db)._stock_movements(event)
    # stew: rule 10 × 0.5 = 5 kg (recipe 2 kg skipped) + soup recipe 3 kg (still counted) = 8
    assert moves[meat.id] == pytest.approx(8)


def test_deduct_is_idempotent_and_restore_returns_once(db):
    event, meat = setup(db)
    svc = EventService(db)
    svc._deduct_inventory(event)
    svc._deduct_inventory(event)  # e.g. auto-complete racing a manual completion
    db.commit()
    assert db.get(Product, meat.id).quantity_in_stock == pytest.approx(92)
    svc.restore_stock(event.id)
    assert db.get(Product, meat.id).quantity_in_stock == pytest.approx(100)
    with pytest.raises(AppException):
        svc.restore_stock(event.id)
    assert db.get(Product, meat.id).quantity_in_stock == pytest.approx(100)


def test_restore_refused_when_stock_never_deducted(db):
    event, _ = setup(db)
    with pytest.raises(AppException):
        EventService(db).restore_stock(event.id)


def test_approved_snapshot_shows_live_stock(db):
    event, meat = setup(db, stock=0)
    calc = EventCalculationService(db)
    calc.snapshot_event(event)
    db.commit()
    row = next(r for r in calc.summarize(event).product_requirements if r.product_id == meat.id)
    assert row.need_to_buy_quantity == pytest.approx(5)
    db.get(Product, meat.id).quantity_in_stock = 4
    db.commit()
    row = next(r for r in calc.summarize(event).product_requirements if r.product_id == meat.id)
    assert row.quantity == pytest.approx(5)          # frozen
    assert row.available_in_stock == pytest.approx(4)  # live
    assert row.need_to_buy_quantity == pytest.approx(1)
