import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.auth.routes import router as auth_router
from app.core.body_limit import LimitBodySize
from app.core.config import get_settings
from app.core.email import is_email_set_up
from app.core.errors import CatchUnexpectedErrors, add_error_handlers
from app.core.security import (
    AddSecurityHeaders,
    CheckOrigin,
    check_production_origins,
    jwt_secret,
)
from app.ingest.repo_routes import router as repo_router
from app.ingest.resume_routes import router as resume_router
from app.interview.routes import router as interview_router
from app.report.routes import router as report_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def check_settings(app: FastAPI) -> AsyncIterator[None]:
    jwt_secret()  # stop at startup, not at the first login
    check_production_origins()
    settings = get_settings()
    if settings.app_env == "production" and not settings.proxy_secret.get_secret_value():
        logger.warning("PROXY_SECRET is not set: all visitors share one signup limit.")
    if settings.app_env == "production" and not is_email_set_up():
        logger.warning("BREVO_API_KEY or EMAIL_FROM is not set: no password reset emails.")
    yield


def docs_urls(app_env: str) -> dict[str, None]:
    """The list of all endpoints is for developers only."""
    if app_env != "production":
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(
    title="PrepLens API", lifespan=check_settings, **docs_urls(get_settings().app_env)
)
add_error_handlers(app)
app.add_middleware(LimitBodySize)
app.add_middleware(CheckOrigin)
app.add_middleware(CatchUnexpectedErrors)
app.add_middleware(AddSecurityHeaders)  # added last, so it wraps everything

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    """Says only that the server is running; it does not check the database."""
    return {"status": "ok"}


api.include_router(auth_router)
api.include_router(resume_router)
api.include_router(repo_router)
api.include_router(interview_router)
api.include_router(report_router)
app.include_router(api)
