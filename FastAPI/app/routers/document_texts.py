"""Settings: caterer-editable default text for the driver sheets (user 2026-11-30) and the waiter sheet (2026-12-27)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.document_text_service import DocumentTextService

router = APIRouter(prefix="/document-texts", tags=["document-texts"])


class DocumentTextPayload(BaseModel):
    html: str = Field(default="", max_length=50_000)


@router.get("/{group}")
def list_texts(group: str, db: Session = Depends(get_db)):
    return DocumentTextService(db).defaults(group)


@router.put("/{group}/{key}")
def save_text(group: str, key: str, payload: DocumentTextPayload, db: Session = Depends(get_db)):
    return DocumentTextService(db).set_default(key, payload.html)


@router.delete("/{group}/{key}")
def reset_text(group: str, key: str, db: Session = Depends(get_db)):
    return DocumentTextService(db).reset_default(key)
