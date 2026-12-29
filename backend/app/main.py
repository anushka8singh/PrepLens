from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.auth.routes import router as auth_router
from app.core.body_limit import LimitBodySize
from app.core.errors import CatchUnexpectedErrors, add_error_handlers
from app.core.security import CheckOrigin, jwt_secret
from app.ingest.repo_routes import router as repo_router
from app.ingest.resume_routes import router as resume_router
from app.interview.routes import router as interview_router
from app.report.routes import router as report_router


@asynccontextmanager
async def check_settings(app: FastAPI) -> AsyncIterator[None]:
    jwt_secret()  # stop at startup, not at the first login
    yield


app = FastAPI(title="PrepLens API", lifespan=check_settings)
add_error_handlers(app)
app.add_middleware(LimitBodySize)
app.add_middleware(CheckOrigin)
app.add_middleware(CatchUnexpectedErrors)  # added last, so it wraps everything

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
