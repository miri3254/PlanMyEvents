"""Settings: caterer-editable default text for the driver sheets (user 2026-11-30)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.document_text_service import DocumentTextService

router = APIRouter(prefix="/document-texts", tags=["document-texts"])


class DocumentTextPayload(BaseModel):
    html: str = Field(default="", max_length=50_000)


@router.get("/driver")
def list_driver_texts(db: Session = Depends(get_db)):
    return DocumentTextService(db).defaults()


@router.put("/driver/{key}")
def save_driver_text(key: str, payload: DocumentTextPayload, db: Session = Depends(get_db)):
    return DocumentTextService(db).set_default(key, payload.html)


@router.delete("/driver/{key}")
def reset_driver_text(key: str, db: Session = Depends(get_db)):
    return DocumentTextService(db).reset_default(key)
