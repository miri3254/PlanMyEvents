"""Settings → serving templates (tool combinations) and default template per dish type."""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import dish_type_list
from app.services.serving_template_service import ServingTemplateService

router = APIRouter(prefix="/serving-templates", tags=["Serving templates"])


class ServingTemplateItemIn(BaseModel):
    tool_id: int
    dishware_type: str = Field(pattern="^(disposable|real)$")
    quantity: float = Field(default=1, ge=0)
    quantity_basis: str = "auto"


class ServingTemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    serving_mode: str = Field(pattern="^(personal|central)$")
    notes: Optional[str] = None
    items: list[ServingTemplateItemIn] = []


class DishTypeDefaultIn(BaseModel):
    dish_type: str
    personal_template_id: Optional[int] = None
    central_template_id: Optional[int] = None


def _svc(db: Session = Depends(get_db)) -> ServingTemplateService:
    return ServingTemplateService(db)


@router.get("")
def list_templates(svc: ServingTemplateService = Depends(_svc)):
    return svc.list()


@router.get("/dish-types")
def dish_types(db: Session = Depends(get_db)):
    return dish_type_list.all_types(db)


@router.get("/dish-type-defaults")
def get_dish_type_defaults(svc: ServingTemplateService = Depends(_svc)):
    return svc.dish_type_defaults()


@router.put("/dish-type-defaults")
def put_dish_type_defaults(rows: list[DishTypeDefaultIn], svc: ServingTemplateService = Depends(_svc)):
    return svc.set_dish_type_defaults([row.model_dump(exclude_unset=True) for row in rows])


@router.post("/import-workbook")
def import_workbook(svc: ServingTemplateService = Depends(_svc)):
    return svc.import_workbook()


@router.post("/autofill")
def autofill(svc: ServingTemplateService = Depends(_svc)):
    """Import workbook templates, give every untyped dish a type, set the per-type defaults."""
    return svc.autofill()


@router.post("", status_code=201)
def create_template(data: ServingTemplateIn, svc: ServingTemplateService = Depends(_svc)):
    return svc.create(data.model_dump())


@router.put("/{template_id}")
def update_template(template_id: int, data: ServingTemplateIn, svc: ServingTemplateService = Depends(_svc)):
    return svc.update(template_id, data.model_dump())


@router.delete("/{template_id}")
def delete_template(template_id: int, svc: ServingTemplateService = Depends(_svc)):
    svc.delete(template_id)
    return {"success": True, "message": "ערכת ההגשה נמחקה"}
