"""Merge a duplicate tool into the one that stays (user 2026-12-09: the same item listed twice splits
the stock and the shortages): stock added, kits / menu table setting / event rows moved, duplicate gone."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.models.table_setting import TableSettingKind
from app.services.table_setting_service import TableSettingService
from app.db.base import Base
from app.models.calculation import EventManualToolRow, ServingTemplate, ServingTemplateItem
from app.models.event import Event
from app.models.tool import Tool
from app.schemas.tool import ToolCreate
from app.services.tool_service import ToolService
from app.utils.errors import AppException


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def test_merge_moves_every_link_and_adds_stock(db):
    from datetime import datetime
    svc = ToolService(db)
    keep = svc.create_tool(ToolCreate(name="צלחת קטנה יפה — חד פעמי", sub_category="חד פעמי", quantity_in_stock=100))
    dup = svc.create_tool(ToolCreate(name="צלחת קטנה מהסוג של העריכה — חד פעמי", sub_category="חד פעמי",
                                     quantity_in_stock=40, package_quantity=50, package_price=20))
    kit = ServingTemplate(name="חומוס", serving_mode="central")
    kit.items = [ServingTemplateItem(tool_id=dup["id"], dishware_type="disposable"),
                 ServingTemplateItem(tool_id=keep["id"], dishware_type="disposable")]
    db.add(kit)
    TableSettingService(db).create({"name": "סט", "group": "disposable", "items": [{"tool_id": dup["id"], "quantity": 1}]})
    event = Event(name="א", event_category="אירוע רגיל", menu_type="m", guest_count=10, date=datetime(2026, 7, 1, 18))
    db.add(event)
    db.flush()
    db.add(EventManualToolRow(event_id=event.id, tool_id=dup["id"], name="צלחת", quantity=3))
    db.commit()

    svc.merge_into(dup["id"], keep["id"])

    kept = db.get(Tool, keep["id"])
    assert kept.quantity_in_stock == 140
    assert kept.price_per_unit == pytest.approx(0.4)  # the kept tool had no price: the duplicate's is taken
    assert db.get(Tool, dup["id"]).is_deleted
    assert [i.tool_id for i in db.query(ServingTemplateItem).all()] == [keep["id"]]  # one row per tool per kit
    assert db.query(TableSettingKind).filter_by(name="סט").one().items[0]["tool_id"] == keep["id"]
    assert db.query(EventManualToolRow).one().tool_id == keep["id"]


def test_merge_refuses_disposable_into_real(db):
    svc = ToolService(db)
    a = svc.create_tool(ToolCreate(name="כף", sub_category="חד פעמי"))
    b = svc.create_tool(ToolCreate(name="כף", sub_category="אמיתי"))
    with pytest.raises(AppException):
        svc.merge_into(a["id"], b["id"])
    with pytest.raises(AppException):
        svc.merge_into(a["id"], a["id"])
