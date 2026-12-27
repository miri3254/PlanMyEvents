"""Bring an existing database file up to this version when the server starts (user 2026-12-27).

Starting a new version on a database that was not upgraded used to end in a general error on the events
and dashboard screens. Now the file is backed up and the missing Alembic migrations run by themselves. If
that is not possible the data stays as it was and every request answers `problem` instead.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from app.db.base import Base
from app.utils.app_logging import logger

ALEMBIC_DIR = Path(__file__).resolve().parents[2] / "alembic"

# Hebrew text for the screens while the database does not fit this version; None = everything is fine.
problem: str | None = None


def sqlite_file(database_url: str) -> Path | None:
    """The database file, or None for an in-memory one, another engine, or a file that does not exist yet."""
    if not database_url.startswith("sqlite:///") or ":memory:" in database_url:
        return None
    path = Path(database_url.replace("sqlite:///", "", 1))
    return path if path.is_file() else None


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy through SQLite itself: it includes changes still waiting in the -wal file next to
    the source, and replaces whatever waits in the -wal file next to the target."""
    src, dst = sqlite3.connect(source, timeout=30), sqlite3.connect(target, timeout=30)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def backup_beside(path: Path, prefix: str) -> Path:
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
    copy_database(path, target)
    return target


def _config(path: Path) -> Config:
    # Without alembic.ini: env.py would otherwise replace the logging of the running server.
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{path}".replace("%", "%%"))
    return config


def revisions(path: Path) -> list[str]:
    conn = sqlite3.connect(path, timeout=30)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alembic_version'").fetchone():
            return []
        return [row[0] for row in conn.execute("SELECT version_num FROM alembic_version")]
    finally:
        conn.close()


def known_revisions() -> set[str]:
    return {script.revision for script in ScriptDirectory(str(ALEMBIC_DIR)).walk_revisions()}


def missing_columns(path: Path) -> list[str]:
    """Columns this version needs and the file lacks. Missing tables are created at startup."""
    engine = create_engine(f"sqlite:///{path}")
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        return [f"{table.name}.{name}" for table in Base.metadata.sorted_tables if table.name in tables
                for name in sorted({c.name for c in table.columns} - {c["name"] for c in inspector.get_columns(table.name)})]
    finally:
        engine.dispose()


def upgrade_file(path: Path) -> Path | None:
    """Run the missing migrations on a file. Returns the backup made first, or None when nothing was needed.
    A failure puts the file back exactly as it was and is raised."""
    current = revisions(path)
    head = ScriptDirectory(str(ALEMBIC_DIR)).get_current_head()
    if not current or current == [head]:
        return None
    if not set(current) <= known_revisions():
        raise RuntimeError(f"unknown revision {current}: the database is newer than this version of the program")
    backup = backup_beside(path, "before_upgrade")
    logger.info(f"משדרג את מסד הנתונים מ־{current} ל־{head}. גיבוי: {backup}")
    try:
        command.upgrade(_config(path), "head")
    except Exception:
        copy_database(backup, path)
        raise
    return backup


def prepare(database_url: str) -> None:
    """Called at startup, before anything reads the data. Never raises; sets `problem` instead."""
    global problem
    problem = None
    path = sqlite_file(database_url)
    if path is None:
        return
    try:
        upgrade_file(path)
        missing = missing_columns(path)
        if missing:
            raise RuntimeError(f"missing columns: {missing}")
    except Exception as exc:
        logger.error(f"שדרוג מסד הנתונים נכשל: {exc}", exc_info=True)
        problem = ("מסד הנתונים לא מתאים לגרסה הזאת של המערכת, והשדרוג האוטומטי לא הצליח. "
                   "הנתונים נשמרו כמו שהיו. הפרטים נרשמו ביומן (app.log בתיקיית הנתונים).")


async def database_problem_middleware(request, call_next):
    """While the database does not fit, the data screens say so instead of a general error. Backup stays open."""
    path = request.url.path
    if problem and path.startswith("/api/") and not path.startswith(("/api/health", "/api/backup")):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"detail": problem})
    return await call_next(request)
