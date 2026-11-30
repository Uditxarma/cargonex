from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.routers import (
    accounting,
    auth,
    dashboard,
    documents,
    files,
    lists,
    loads,
    platform,
    users,
)
from app.routers import settings as settings_router

docs = settings.docs_enabled
app = FastAPI(
    title="CARGONEX",
    docs_url="/api/docs" if docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if docs else None,
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def require_csrf_header(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # A cross-site form or <img> cannot set custom headers; SameSite=Strict is the first wall.
    if request.method in UNSAFE_METHODS and request.headers.get("x-requested-with") != "cargonex":
        return JSONResponse({"detail": "Missing X-Requested-With header."}, status_code=403)
    return await call_next(request)


# Added after the CSRF check so it wraps it, and a 403 still carries CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # One error shape everywhere: {"detail": str, "field_errors": {field: message}}.
    fields = {".".join(str(p) for p in e["loc"][1:]) or "body": e["msg"] for e in exc.errors()}
    return JSONResponse(
        {"detail": "Please check the highlighted fields.", "field_errors": fields},
        status_code=422,
    )


api = APIRouter(prefix="/api/v1")


@api.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    # Readiness check: don't report healthy until the configured database is reachable.
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database is unavailable.") from None
    return {"status": "ok"}


for module in (
    auth,
    users,
    platform,
    settings_router,
    lists,
    loads,
    files,
    documents,
    accounting,
    dashboard,
):
    api.include_router(module.router)
app.include_router(api)
