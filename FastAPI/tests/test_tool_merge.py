"""Merging a duplicate tool moves every link and the stock to the kept tool (user 2026-12-09)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.models.calculation import ServingTemplate, ServingTemplateItem
from app.models.menu import MenuTemplate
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


def test_merge_moves_links_and_stock(db):
    svc = ToolService(db)
    keep = svc.create_tool(ToolCreate(name="צלחת קטנה יפה", sub_category="חד פעמי", quantity_in_stock=100, min_stock_level=50))
    dup = svc.create_tool(ToolCreate(name="צלחת קטנה מהסוג של העריכה", sub_category="חד פעמי", quantity_in_stock=40,
                                     min_stock_level=80, package_quantity=100, package_price=30))
    kit = ServingTemplate(name="חומוס", serving_mode="central")
    db.add(kit); db.flush()
    db.add(ServingTemplateItem(template_id=kit.id, tool_id=dup["id"], dishware_type="disposable", quantity=1))
    menu = MenuTemplate(menu_type="m", name="m", table_setting_items=[{"name": "צלחת", "quantity": 1, "disposable_tool_id": dup["id"]}])
    db.add(menu); db.commit()

    result = svc.merge_tool(dup["id"], keep["id"])

    assert result["links_moved"] == 2
    assert db.query(ServingTemplateItem).one().tool_id == keep["id"]
    db.refresh(menu)
    assert menu.table_setting_items[0]["disposable_tool_id"] == keep["id"]
    kept = db.get(Tool, keep["id"])
    assert kept.quantity_in_stock == 140 and kept.min_stock_level == 80
    assert kept.package_price == 30 and kept.price_per_unit == pytest.approx(0.3)
    assert db.get(Tool, dup["id"]).is_deleted


def test_merge_refuses_other_kind_and_self(db):
    svc = ToolService(db)
    real = svc.create_tool(ToolCreate(name="סכין יפה", sub_category="אמיתי"))
    disp = svc.create_tool(ToolCreate(name="סכין יפה", sub_category="חד פעמי"))
    with pytest.raises(AppException):
        svc.merge_tool(disp["id"], real["id"])
    with pytest.raises(AppException):
        svc.merge_tool(real["id"], real["id"])
