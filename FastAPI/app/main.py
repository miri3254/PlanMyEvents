"""
PlanMyEvents — FastAPI application entry point.

Creates tables, registers routers, and sets up global error handling.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import upgrade
from app.db.engine import engine
from app.db.base import Base
from app.db.session import SessionLocal
from app.models import *  # noqa: F401,F403  — ensure all models registered
from app.routers import (
    events_router,
    dishes_router,
    products_router,
    tools_router,
    menus_router,
    dashboard_router,
    backup_router,
    lookup_router,
    unit_conversions_router,
)
from app.routers.receipts import router as receipts_router
from app.routers.document_texts import router as document_texts_router
from app.routers.serving_templates import router as serving_templates_router
from app.routers.table_settings import router as table_settings_router
from app.routers.app_settings import router as app_settings_router
from app.routers.excel import router as excel_router
from app.routers.delete_all import router as delete_all_router
from app.services.backup_service import daily_backup
from app.services.unit_conversion_service import UnitConversionService
from app.utils.errors import (
    AppException, RequestValidationError, StarletteHTTPException,
    app_exception_handler, http_exception_handler, unexpected_error_middleware, validation_exception_handler,
)
from app.utils.app_logging import logger


settings = get_settings()


async def _daily_backups():
    """At startup and then hourly: the first check of each day makes that day's backup."""
    while True:
        try:
            await asyncio.to_thread(daily_backup, settings.DATABASE_URL)
        except Exception as e:  # a full disk must not stop the app
            logger.error(f"הגיבוי היומי נכשל: {e}", exc_info=True)
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────
    upgrade.prepare(settings.DATABASE_URL)
    logger.info("יוצר טבלאות מסד הנתונים…")
    Base.metadata.create_all(bind=engine)
    
    # Seed system unit conversions
    logger.info("טוען המרות יחידות מידה מערכתיות…")
    db = SessionLocal()
    try:
        unit_conv_service = UnitConversionService(db)
        count = unit_conv_service.seed_system_conversions()
        if count > 0:
            logger.info(f"הוספו {count} המרות יחידות מידה")
        else:
            logger.info("המרות יחידות מידה כבר קיימות")
    except Exception as e:
        logger.error(f"שגיאה בטעינת המרות יחידות מידה: {e}", exc_info=True)
    finally:
        db.close()
    
    backups = asyncio.create_task(_daily_backups())
    logger.info("Application ready")
    yield
    backups.cancel()
    # ── Shutdown ──────────────────────────────────────────────────────
    logger.info("Application shutting down")


app = FastAPI(
    title="PlanMyEvents API",
    description="ניהול אירועים, מנות, מוצרים וכלים — לקייטרינג כשר",
    version="2.0.0",
    lifespan=lifespan,
)

# Added before CORS, so CORS wraps it and its answers carry the headers the browser needs.
app.middleware("http")(unexpected_error_middleware)
app.middleware("http")(upgrade.database_problem_middleware)

# ── CORS ──────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Exception handler ────────────────────────────────────────────────
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)

# ── Routers ──────────────────────────────────────────────────────────
API_PREFIX = "/api"
app.include_router(events_router, prefix=API_PREFIX)
app.include_router(dishes_router, prefix=API_PREFIX)
app.include_router(products_router, prefix=API_PREFIX)
app.include_router(tools_router, prefix=API_PREFIX)
app.include_router(menus_router, prefix=API_PREFIX)
app.include_router(dashboard_router, prefix=API_PREFIX)
app.include_router(backup_router, prefix=API_PREFIX)
app.include_router(lookup_router, prefix=API_PREFIX)
app.include_router(unit_conversions_router, prefix=API_PREFIX)
app.include_router(receipts_router, prefix=API_PREFIX)
app.include_router(document_texts_router, prefix=API_PREFIX)
app.include_router(serving_templates_router, prefix=API_PREFIX)
app.include_router(table_settings_router, prefix=API_PREFIX)
app.include_router(app_settings_router, prefix=API_PREFIX)
app.include_router(excel_router, prefix=API_PREFIX)
app.include_router(delete_all_router, prefix=API_PREFIX)


@app.get("/")
def root():
    return {"message": "PlanMyEvents API v2.0 — ברוכים הבאים"}


@app.get("/api/health")
def health():
    return {"status": "ok"}
