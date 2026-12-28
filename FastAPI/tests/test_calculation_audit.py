"""Regression tests from the 2026-12-07 calculation audit (shopping list + dashboard)."""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.enums import EventStatus, ProductCategory, UnitType
from app.db.base import Base
from app.models.dish import Dish, DishIngredient
from app.models.event import Event, EventDish
from app.models.product import Product
from app.services.dashboard_service import DashboardService
from app.services.event_service import EventService
from app.services.unit_conversion_service import UnitConversionService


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


def make_event(db, dish, units=10, guests=100, when=None, status=EventStatus.APPROVED):
    when = when or datetime.combine(date.today(), datetime.min.time()) + timedelta(hours=20)
    event = Event(name="בדיקה", event_category="אירוע רגיל", menu_type="אירוע רגיל",
                  guest_count=guests, date=when, status=status)
    db.add(event)
    db.flush()
    db.add(EventDish(event_id=event.id, dish_id=dish.id, quantity=units))
    db.commit()
    db.refresh(event)
    return event


def product(db, name, unit, price, stock=0, **kw):
    row = Product(name=name, unit=unit, price_per_unit=price, quantity_in_stock=stock,
                  category=ProductCategory.DRY, **kw)
    db.add(row)
    db.flush()
    return row


def test_unconvertible_ingredient_is_not_added_in_product_unit(db):
    garlic = product(db, "שום", UnitType.KG, 30)
    dish = Dish(name="מנה", serving_size=10)
    db.add(dish)
    db.flush()
    db.add(DishIngredient(dish_id=dish.id, product_id=garlic.id, quantity=3, unit=UnitType.CLOVE))
    event = make_event(db, dish)

    items = [i for i in EventService(db).get_shopping_list(event.id)["items"] if i["name"] == "שום"]
    assert not any(i["unit"] == 'ק"ג' and i["quantity"] == 30 for i in items)
    clove = next(i for i in items if i["unit"] == "שן")
    assert clove["quantity"] == 30
    assert clove["source_type"] == "unconverted"


def test_merged_shopping_item_price_follows_merged_need(db):
    pepsi = product(db, "פפסי", UnitType.UNIT, 5, stock=12, drink_type="pepsi")
    dish = Dish(name="מנה", serving_size=10)
    db.add(dish)
    db.flush()
    db.add(DishIngredient(dish_id=dish.id, product_id=pepsi.id, quantity=1, unit=UnitType.UNIT))
    event = make_event(db, dish)

    result = EventService(db).get_shopping_list(event.id)
    row = next(i for i in result["items"] if i["name"] == "פפסי")
    assert row["need_to_buy_quantity"] > 0
    assert row["estimated_price"] == pytest.approx(5 * row["need_to_buy_quantity"])
    assert result["total_estimated_price"] == pytest.approx(sum(i["estimated_price"] for i in result["items"]))


def test_dashboard_ingredient_cost_converts_units(db):
    flour = product(db, "קמח", UnitType.KG, 10)
    dish = Dish(name="עוגה", serving_size=10, base_price=None)
    db.add(dish)
    db.flush()
    db.add(DishIngredient(dish_id=dish.id, product_id=flour.id, quantity=500, unit=UnitType.GRAM))
    event = make_event(db, dish, units=10)
    # 0.5 kg × ₪10 × 10 units = ₪50 (was ₪50,000: grams × price per kg)
    assert DashboardService(db)._calculate_event_food_cost(event) == pytest.approx(50)


def test_dashboard_food_cost_uses_approved_snapshot_price(db):
    dish = Dish(name="מנה", serving_size=1, base_price=20)
    db.add(dish)
    db.flush()
    event = make_event(db, dish, units=100, guests=100)
    event.dishes[0].snapshot_base_price = 10
    db.commit()
    assert DashboardService(db)._calculate_event_food_cost(event) == pytest.approx(10 * 100)


def test_dashboard_period_includes_events_on_last_day(db):
    dish = Dish(name="מנה", serving_size=1, base_price=1)
    db.add(dish)
    db.flush()
    make_event(db, dish, status=EventStatus.COMPLETED)  # today 20:00
    make_event(db, dish)  # approved: a forecast, not income (user 2026-12-10, item 29)
    events = DashboardService(db)._get_period_events(date.today() - timedelta(days=30), date.today())
    assert len(events) == 1


# ── User answers 2026-12-07 ────────────────────────────────────────────────

def _plain_event(db, guests=100, **kw):
    event = Event(name="בדיקה", event_category="אירוע רגיל", menu_type="אירוע רגיל", guest_count=guests,
                  date=datetime(2026, 7, 1, 18, 0), status=EventStatus.DRAFT, **kw)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def test_credit_fee_is_added_on_top_and_not_income(db):
    from app.services.event_calculation_service import EventCalculationService
    event = _plain_event(db, guests=10, base_price_per_guest=100)
    calc = EventCalculationService(db)
    settings = calc.get_settings(event.id)
    settings.credit_card_enabled = True  # 2.2% × 1.18 → 25.96 on 1000
    svc = EventService(db)
    svc._recalc_total(event)
    assert event.calculated_price == pytest.approx(1025.96)
    assert calc.revenue_before_fee(event) == pytest.approx(1000)
    assert DashboardService(db)._event_revenue(event) == pytest.approx(1000)
    # Agreed price 900 → discount is measured against 1000 (before the fee), not 1025.96.
    event.final_price = 900
    svc._recalc_total(event)
    assert event.discount_amount == pytest.approx(100)
    assert event.discount_percent == pytest.approx(10)
    fee = calc.summarize(event).charge_requirements[0]
    assert fee.amount == pytest.approx(23.36)  # fee on the final price, added on top


def test_tray_cost_is_per_tray_not_dish_cost_per_guest(db):
    from app.models.event import EventTraySelection
    from app.models.menu import MenuCategory
    from app.services.event_calculation_service import EventCalculationService
    dish = Dish(name="מגש סלמון", serving_size=1, base_price=30)
    category = MenuCategory(name="salmon", name_hebrew="סלמון", tray_price=400, tray_cost=150)
    db.add_all([dish, category])
    db.flush()
    event = _plain_event(db, guests=50)
    db.add(EventTraySelection(event_id=event.id, dish_id=dish.id, category_id=category.id, tray_count=3))
    db.commit()
    db.refresh(event)
    calc = EventCalculationService(db)
    assert calc._calculate_production_cost(event) == pytest.approx(450)
    assert DashboardService(db)._calculate_event_food_cost(event) == pytest.approx(450)
    # Approval freezes the tray cost; later menu changes don't move it.
    EventService(db)._snapshot_prices(event)
    category.tray_cost = 999
    db.commit()
    assert calc._calculate_production_cost(event) == pytest.approx(450)


def test_salad_garnish_bowls_follow_the_workbook(db):
    from app.models.calculation import DishCalculationRule
    from app.services.event_calculation_service import EventCalculationService
    dish = Dish(name="סלט", serving_size=1)
    db.add(dish)
    db.flush()
    db.add(DishCalculationRule(dish_id=dish.id, rule_type="salad_garnish", name="קרוטונים",
                               params={"quantity_per_bowl": 10, "unit": "גרם"}, is_active=True))
    event = _plain_event(db, guests=70)
    db.add(EventDish(event_id=event.id, dish_id=dish.id, quantity=70))
    db.commit()
    db.refresh(event)
    row = next(r for r in EventCalculationService(db).summarize(event).product_requirements if r.name == "קרוטונים")
    assert row.quantity == 87.5  # 70/8 = 8.75 bowls × 10 g; not rounded up (user 2026-12-27)


def test_dashboard_has_no_invented_labor_cost(db):
    event = _plain_event(db, guests=10)
    event.final_price = 1000
    result = DashboardService(db)._calculate_event_profitability(event)
    assert "labor_cost" not in result
    assert result["total_cost"] == 0
