"""Entry point of the desktop version: the API and the screens from one local address, without internet.

The Electron window (desktop/main.js) starts this file, keeps its stdin open and passes everything through
the environment. The data lives in the folder PME_DATA_DIR, outside the program folder, so installing a
newer version or removing the program never touches it.

    python desktop_server.py                 run until stdin closes (the window closed or crashed)
    python desktop_server.py --import FILE   bring the data of another copy of the system, then exit
"""
from __future__ import annotations

import hmac
import json
import mimetypes
import os
from pathlib import Path
import sys
import threading
import time
from uuid import uuid4

DATA_DIR = Path(os.environ["PME_DATA_DIR"]).resolve()
WEB_DIR = Path(os.environ.get("PME_WEB_DIR", "")).resolve()
KEY = os.environ.get("PME_KEY", "")
DATABASE = DATA_DIR / "planmyevents.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
# Before anything from `app` is imported: the settings and the engine are created on import.
os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE}"
os.environ["LOG_FILE"] = str(DATA_DIR / "app.log")
for stream in (sys.stdout, sys.stderr):
    if stream is not None:
        stream.reconfigure(encoding="utf-8", errors="replace")

# Windows reads file types from the registry, where another program may have changed them.
for kind, ending in (("text/javascript", ".js"), ("text/javascript", ".mjs"), ("text/css", ".css"),
                     ("font/woff2", ".woff2"), ("image/svg+xml", ".svg")):
    mimetypes.add_type(kind, ending)


def import_database(source: Path) -> dict:
    """Copy the data of another copy of the system. The source stays as it was; data already in the
    program is kept as a backup first, and is replaced only after the copy was checked and upgraded."""
    from app.db import upgrade
    from app.db.base import Base
    import app.models  # noqa: F401  registers all tables
    from app.services.backup_service import BackupService
    from app.utils.errors import AppException

    if not source.is_file():
        return {"ok": False, "message": "הקובץ לא נמצא."}
    folder = DATA_DIR / "backups"
    folder.mkdir(exist_ok=True)
    work = folder / f"import_{uuid4().hex}.partial"
    try:
        BackupService._copy_checked(source, work)
        extra = upgrade.upgrade_file(work)
        if extra:
            extra.unlink(missing_ok=True)  # a second copy of the source, which still exists
        missing = upgrade.missing_columns(work)
        if missing:
            raise RuntimeError(f"missing columns: {missing}")
        if DATABASE.is_file():
            upgrade.backup_beside(DATABASE, "before_import")
        upgrade.copy_database(work, DATABASE)
    except AppException as exc:
        return {"ok": False, "message": str(exc.detail)}
    except Exception as exc:
        upgrade.logger.error(f"Import failed: {exc}", exc_info=True)
        return {"ok": False, "message": "הנתונים לא מתאימים לגרסה הזאת של התוכנה ולא הועברו. הקובץ המקורי לא השתנה."}
    finally:
        for leftover in folder.glob(f"{work.name}*"):
            leftover.unlink(missing_ok=True)
    return {"ok": True, **counts(DATABASE)}


def counts(path: Path) -> dict:
    import sqlite3

    conn = sqlite3.connect(path)
    try:
        return {name: conn.execute(f"SELECT COUNT(*) FROM {name} WHERE is_deleted = 0").fetchone()[0]
                for name in ("events", "dishes", "products", "tools")}
    finally:
        conn.close()


def create_empty_database() -> None:
    """A first start without data. The file is marked with the present revision; without the mark a later
    version could not know which changes it is missing."""
    from alembic import command
    from app.db import upgrade
    from app.db.base import Base
    from app.db.engine import engine
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    command.stamp(upgrade._config(DATABASE), "head")


class OnlyOurWindow:
    """Answers only the program's own window, not a web page or another program on this computer."""

    def __init__(self, app):
        self.app = app
        self.last_request = time.monotonic()

    @staticmethod
    def ours(given: str | None) -> bool:
        return hmac.compare_digest((given or "").encode(), KEY.encode())

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and KEY:
            from starlette.requests import HTTPConnection
            from starlette.responses import PlainTextResponse, RedirectResponse
            request = HTTPConnection(scope)
            if scope["path"] == "/open" and self.ours(request.query_params.get("key")):
                # A browser window (from-code/launcher.pyw) cannot add a header, so it gets a cookie.
                answer = RedirectResponse("/")
                answer.set_cookie("pme_key", KEY, httponly=True, samesite="strict")
                await answer(scope, receive, send)
                return
            if not self.ours(request.headers.get("x-pme-key") or request.cookies.get("pme_key")):
                await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
                return
            self.last_request = time.monotonic()
        await self.app(scope, receive, send)


def build_app():
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from app.main import app

    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/"]

    @app.get("/{path:path}", include_in_schema=False)
    def screens(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        file = (WEB_DIR / path).resolve()
        if path and file.is_relative_to(WEB_DIR) and file.is_file():
            return FileResponse(file)
        # An address of a screen such as /events; the Angular router opens it.
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    return OnlyOurWindow(app)


def serve() -> None:
    import uvicorn

    if not DATABASE.is_file():
        create_empty_database()
    server = uvicorn.Server(uvicorn.Config(
        build_app(), host="127.0.0.1", port=int(os.environ["PME_PORT"]), log_level="warning", access_log=False))

    def stop_with_window():
        while sys.stdin.buffer.read(1):
            pass
        server.should_exit = True

    threading.Thread(target=stop_with_window, daemon=True).start()
    server.run()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--import":
        print("RESULT " + json.dumps(import_database(Path(sys.argv[2])), ensure_ascii=False))
    else:
        serve()
