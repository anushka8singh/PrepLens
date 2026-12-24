from fastapi import APIRouter, FastAPI

from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title="PrepLens API", debug=settings.app_env == "development")
api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    """Says only that the server is running; it does not check the database."""
    return {"status": "ok"}


app.include_router(api)
