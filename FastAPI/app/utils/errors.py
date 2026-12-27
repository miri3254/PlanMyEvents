"""
Application-wide error classes and FastAPI exception handler.
"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.utils.app_logging import logger
from app.utils.validation_messages import hebrew_detail, hebrew_http_detail


class AppException(Exception):
    """Standard application error with HTTP status code."""
    def __init__(self, status_code: int = 400, detail: str = "שגיאה"):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class NotFoundException(AppException):
    def __init__(self, detail: str = "הפריט לא נמצא"):
        super().__init__(404, detail)


class ValidationError(AppException):
    def __init__(self, detail: str = "נתונים לא תקינים"):
        super().__init__(422, detail)


class ConflictError(AppException):
    def __init__(self, detail: str = "פעולה סותרת"):
        super().__init__(409, detail)


async def unexpected_error_middleware(request: Request, call_next):
    """An unexpected failure answered from inside the CORS layer. Before, the browser could not read the
    answer and the screens said 'אין חיבור לשרת'. The technical part goes to the log."""
    try:
        return await call_next(request)
    except IntegrityError as exc:
        logger.error(f"409 {request.method} {request.url.path}: {exc.orig}")
        return JSONResponse(status_code=409, content={
            "detail": "הנתונים לא נשמרו: חסר מידע חובה, או שיש קישור לפריט שכבר לא קיים."})
    except Exception as exc:
        logger.error(f"500 {request.method} {request.url.path}: {exc}", exc_info=True)
        return JSONResponse(status_code=500, content={
            "detail": "אירעה תקלה בשרת והפעולה לא הושלמה. הפרטים נרשמו ביומן."})


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Global exception handler registered on the FastAPI app."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """`detail` is one Hebrew text the screens can show; the technical part goes to the log."""
    errors = exc.errors()
    logger.info(f"422 {request.method} {request.url.path}: {[(e.get('type'), e.get('loc')) for e in errors]}")
    return JSONResponse(status_code=422, content={"detail": hebrew_detail(errors)})


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": hebrew_http_detail(exc.status_code, exc.detail)},
        headers=getattr(exc, "headers", None),
    )
