"""Disposable tools: package price → unit cost in production cost, packages to buy, stock deduction
on completion and exact restore (user 2026-12-09). Real tools never cost or deduct."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.enums import EventStatus, ToolSubCategory
from app.db.base import Base
from app.models.event import Event
from app.models.tool import Tool
from app.schemas.tool import ToolCreate, ToolUpdate
from app.services.event_calculation_service import EventCalculationService
from app.services.event_service import EventService
from app.services.tool_service import ToolService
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


def setup(db, plates_stock=50):
    tools = ToolService(db)
    plate = tools.create_tool(ToolCreate(name="צלחת חד פעמית", sub_category="חד פעמי", quantity_in_stock=plates_stock,
                                         package_quantity=100, package_price=35))
    real = tools.create_tool(ToolCreate(name="צלחת פורצלן", sub_category="אמיתי", quantity_in_stock=500))
    event = Event(name="א", event_category="אירוע רגיל", menu_type="אירוע רגיל", guest_count=10,
                  date=datetime(2026, 7, 1, 18), status=EventStatus.DRAFT)
    db.add(event)
    db.flush()
    calc = EventCalculationService(db)
    calc.replace_manual_tools(event.id, [{"tool_id": plate["id"], "quantity": 120}, {"tool_id": real["id"], "quantity": 120}])
    db.commit()
    db.refresh(event)
    return event, plate["id"], real["id"]


def test_package_price_sets_unit_price(db):
    tools = ToolService(db)
    tool = tools.create_tool(ToolCreate(name="כוס", sub_category="חד פעמי", package_quantity=50, package_price=10))
    assert tool["price_per_unit"] == pytest.approx(0.2)
    updated = tools.update_tool(tool["id"], ToolUpdate(package_quantity=100))
    assert updated["price_per_unit"] == pytest.approx(0.1)


def test_disposable_cost_and_packages(db):
    event, plate_id, real_id = setup(db)
    summary = EventCalculationService(db).summarize(event)
    plate = next(r for r in summary.tool_requirements if r.tool_id == plate_id)
    real = next(r for r in summary.tool_requirements if r.tool_id == real_id)
    assert plate.estimated_price == pytest.approx(42)  # 120 × 0.35
    assert plate.shortage == 70 and plate.packages_to_buy == 1 and plate.package_quantity == 100
    assert real.estimated_price == 0
    assert summary.disposable_tools_cost == pytest.approx(42)
    assert summary.production_cost == pytest.approx(42)


def test_completion_deducts_disposables_and_restore_returns_them(db):
    event, plate_id, real_id = setup(db, plates_stock=200)
    svc = EventService(db)
    svc.calculations.snapshot_event(event)
    event.status = EventStatus.APPROVED
    db.commit()
    svc._deduct_inventory(event)
    svc._deduct_inventory(event)  # idempotent
    db.commit()
    assert db.get(Tool, plate_id).quantity_in_stock == 80
    assert db.get(Tool, real_id).quantity_in_stock == 500
    svc.restore_stock(event.id)
    assert db.get(Tool, plate_id).quantity_in_stock == 200
