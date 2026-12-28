"""
Backup service — safe SQLite database backup.

Performs WAL checkpoint before copying the DB file.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import upgrade
from app.db.base import Base
from app.services.calculation_config import DEFAULTS, merged
from app.utils.errors import AppException
from app.utils.app_logging import logger


AUTO_PREFIX = "auto_"
# How many of the newest automatic backups are kept is a number in Settings ("general"); backups made by
# hand or by scripts are never removed.


def _backups_kept(connection: sqlite3.Connection) -> int:
    try:
        row = connection.execute("SELECT payload FROM calculation_config ORDER BY id LIMIT 1").fetchone()
        return int(merged(json.loads(row[0]) if row else None)["general"]["backups_kept"])
    except (sqlite3.Error, ValueError, KeyError, TypeError):  # an older database, or no saved numbers
        return DEFAULTS["general"]["backups_kept"]


def daily_backup(database_url: str, today: datetime | None = None) -> Path | None:
    """One consistent copy of the database per day. Returns the new file, or None when nothing was needed."""
    if not database_url.startswith("sqlite:///") or ":memory:" in database_url:
        return None
    source = Path(database_url.replace("sqlite:///", "", 1))
    if not source.is_file():
        return None
    folder = source.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{AUTO_PREFIX}{(today or datetime.now()):%Y%m%d}.db"
    if target.exists():
        return None
    # Written under another name first, so a copy that stopped half way is never taken for a backup.
    partial = target.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    src, dst = sqlite3.connect(source), sqlite3.connect(partial)
    try:
        src.backup(dst)
        keep = _backups_kept(dst)
    finally:
        dst.close()
        src.close()
    partial.replace(target)
    for old in sorted(folder.glob(f"{AUTO_PREFIX}*.db"))[:-keep]:
        old.unlink()
    logger.info(f"גיבוי יומי נוצר: {target}")
    return target


class BackupService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    def _get_db_path(self) -> Path:
        url = self.settings.DATABASE_URL
        # sqlite:///data/planmyevents.db -> data/planmyevents.db
        path_str = url.replace("sqlite:///", "")
        return Path(path_str)

    def create_backup(self) -> dict:
        db_path = self._get_db_path()
        if not db_path.exists():
            return {"success": False, "message": "קובץ מסד נתונים לא נמצא"}

        # Create backup directory
        backup_dir = db_path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)

        # Copy file
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"planmyevents_backup_{timestamp}.db"
        backup_path = backup_dir / backup_name

        try:
            # Through SQLite, so changes that still wait in the -wal file are in the copy too
            upgrade.copy_database(db_path, backup_path)
            logger.info(f"גיבוי נוצר: {backup_path}")
            return {
                "success": True,
                "message": f"גיבוי נוצר בהצלחה: {backup_name}",
                "backup_path": str(backup_path),
                "timestamp": timestamp,
            }
        except Exception as e:
            logger.error(f"שגיאת גיבוי: {e}")
            return {"success": False, "message": f"שגיאה ביצירת גיבוי: {str(e)}"}

    def list_backups(self) -> list[dict]:
        db_path = self._get_db_path()
        backup_dir = db_path.parent / "backups"
        if not backup_dir.exists():
            return []

        backups = []
        for f in sorted(backup_dir.glob("*.db"), key=lambda f: f.stat().st_mtime, reverse=True):
            stat = f.stat()
            backups.append({
                "name": f.name,
                "path": str(f),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            })
        return backups

    # ── restore (user 2026-12-27) ─────────────────────────────────────

    def restore_from_list(self, name: str) -> dict:
        folder = self._get_db_path().parent / "backups"
        # Only a file that the list itself shows; the name never becomes a path.
        source = next((f for f in folder.glob("*.db") if f.name == name), None) if folder.exists() else None
        if source is None:
            raise AppException(404, "הגיבוי לא נמצא. יש לרענן את הרשימה ולבחור שוב.")
        return self._restore(source)

    def restore_upload(self, content: bytes) -> dict:
        if not content:
            raise AppException(422, "הקובץ ריק.")
        folder = self._get_db_path().parent / "backups"
        folder.mkdir(exist_ok=True)
        uploaded = folder / f"upload_{uuid4().hex}.partial"
        uploaded.write_bytes(content)
        try:
            return self._restore(uploaded)
        finally:
            uploaded.unlink(missing_ok=True)

    def _restore(self, source: Path) -> dict:
        """Checks and upgrades a copy of the backup, keeps the present data as a new backup, and only then
        replaces the data through SQLite, so changes left in a -wal file cannot come back."""
        live = self._get_db_path()
        work = live.parent / "backups" / f"restore_{uuid4().hex}.partial"
        try:
            self._copy_checked(source, work)
            try:
                extra = upgrade.upgrade_file(work)
                if extra:
                    extra.unlink(missing_ok=True)  # a copy of the backup being restored; it already exists
                if upgrade.missing_columns(work):
                    raise RuntimeError(f"missing columns: {upgrade.missing_columns(work)}")
            except Exception as exc:
                logger.error(f"Restore: the backup cannot be upgraded: {exc}", exc_info=True)
                raise AppException(422, "הגיבוי לא מתאים לגרסה הזאת של המערכת. הנתונים לא השתנו.") from exc
            self.db.close()  # let go of this request's own read of the present data
            before = upgrade.backup_beside(live, "before_restore") if live.is_file() else None
            upgrade.copy_database(work, live)
        finally:
            for leftover in work.parent.glob(f"{work.name}*"):
                leftover.unlink(missing_ok=True)
        engine = self.db.get_bind()
        engine.dispose()  # connections opened on the previous data
        Base.metadata.create_all(bind=engine)
        upgrade.prepare(self.settings.DATABASE_URL)
        logger.info(f"שוחזר גיבוי {source.name}; הנתונים הקודמים נשמרו ב-{before}")
        return {"success": True, "message": "הגיבוי שוחזר", "previous_backup": before.name if before else None}

    @staticmethod
    def _copy_checked(source: Path, work: Path) -> None:
        not_ours = AppException(422, "הקובץ הזה הוא לא גיבוי של המערכת. הנתונים לא השתנו.")
        try:
            upgrade.copy_database(source, work)
            conn = sqlite3.connect(work, timeout=30)
            try:
                healthy = conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise not_ours from exc
        if not {"events", "products", "dishes", "tools"} <= tables:
            raise not_ours
        if not healthy:
            raise AppException(422, "קובץ הגיבוי פגום. הנתונים לא השתנו.")

    def get_backup_info(self) -> dict:
        """Return info about the main database file."""
        db_path = self._get_db_path()
        if not db_path.exists():
            return {
                "exists": False,
                "size_bytes": 0,
                "size_mb": 0,
                "last_modified": None,
                "path": str(db_path),
            }
        stat = db_path.stat()
        return {
            "exists": True,
            "size_bytes": stat.st_size,
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "last_modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "path": str(db_path),
            "last_auto_backup": self._last_auto_backup(db_path),
        }

    @staticmethod
    def _last_auto_backup(db_path: Path) -> str | None:
        files = sorted((db_path.parent / "backups").glob(f"{AUTO_PREFIX}*.db"))
        return datetime.fromtimestamp(files[-1].stat().st_mtime).isoformat() if files else None

    def download_backup(self):
        """Return the database file for download."""
        db_path = self._get_db_path()
        if not db_path.exists():
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="קובץ מסד נתונים לא נמצא")

        # A finished copy is sent and not the live file: a change that is saved during the download, or that
        # still waits in the -wal file, would otherwise make a damaged or incomplete backup.
        folder = db_path.parent / "backups"
        folder.mkdir(exist_ok=True)
        copy = folder / f"download_{uuid4().hex}.partial"
        try:
            upgrade.copy_database(db_path, copy)
        except Exception:
            copy.unlink(missing_ok=True)
            raise

        return FileResponse(
            path=str(copy),
            background=BackgroundTask(copy.unlink, missing_ok=True),
            filename=f"planmyevents_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
            media_type="application/octet-stream",
        )
