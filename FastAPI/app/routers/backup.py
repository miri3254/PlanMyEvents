"""
Backup router — create, list, info, and download database backups.
"""

from fastapi import APIRouter, Body, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.backup_service import BackupService

router = APIRouter(prefix="/backup", tags=["backup"])


class RestoreRequest(BaseModel):
    name: str  # as the list of backups shows it


def _svc(db: Session = Depends(get_db)) -> BackupService:
    return BackupService(db)


@router.post("")
def create_backup(svc: BackupService = Depends(_svc)):
    return svc.create_backup()


@router.get("")
def list_backups(svc: BackupService = Depends(_svc)):
    return svc.list_backups()


@router.post("/restore")
def restore_backup(data: RestoreRequest, svc: BackupService = Depends(_svc)):
    """Replace all data with a backup from the list. The present data is kept as a new backup first."""
    return svc.restore_from_list(data.name)


@router.post("/restore-file")
def restore_backup_file(content: bytes = Body(..., media_type="application/octet-stream"), svc: BackupService = Depends(_svc)):
    """The same, from a backup file that was downloaded earlier."""
    return svc.restore_upload(content)


@router.get("/info")
def get_backup_info(svc: BackupService = Depends(_svc)):
    return svc.get_backup_info()


@router.get("/download")
def download_backup(svc: BackupService = Depends(_svc)):
    return svc.download_backup()
