"""Excel templates and import (user 2026-12-27)."""
from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.excel_io.importer import import_workbook
from app.services.excel_io.sheets import GROUPS, sheets_of
from app.services.excel_io.template import build_template

router = APIRouter(prefix="/excel", tags=["excel"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/groups")
def list_groups():
    """The subjects that can be imported, with the sheets of each one."""
    return [{"key": key, "title": title, "sheets": [{"title": s.title, "hint": s.hint} for s in sheets_of(key)]}
            for key, title in GROUPS.items()]


@router.get("/template")
def download_template(group: str = Query("all"), db: Session = Depends(get_db)):
    return Response(build_template(db, group), media_type=XLSX)


@router.post("/import")
def import_file(content: bytes = Body(..., media_type="application/octet-stream"), group: str = Query("all"),
                dry_run: bool = Query(True), db: Session = Depends(get_db)):
    """dry_run only checks and tells what would change. Without it the file is saved: all of it, or nothing."""
    return import_workbook(db, content, group, dry_run)
