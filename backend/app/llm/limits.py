"""The daily AI limit of the whole app, so that one user cannot use up everything."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import LLMUsage


def check_ai_limit(db: Session, *, embeddings: bool = False) -> None:
    """Call this before new AI work starts, but never before saving answers.

    Embeddings have their own quota at Google, so they are counted separately.
    Work that is running now is not counted yet. That is why the limits should be
    a little lower than the real quota.
    """
    settings = get_settings()
    is_embedding = LLMUsage.purpose.startswith("embed_")
    since = datetime.now(UTC) - timedelta(days=1)
    text_requests, embedding_requests = db.execute(
        select(
            func.coalesce(func.sum(LLMUsage.requests).filter(~is_embedding), 0),
            func.coalesce(func.sum(LLMUsage.requests).filter(is_embedding), 0),
        ).where(LLMUsage.created_at > since)
    ).one()
    if text_requests >= settings.ai_requests_per_day or (
        embeddings and embedding_requests >= settings.embedding_requests_per_day
    ):
        raise AppError(
            429,
            "AI_LIMIT",
            "PrepLens has reached its AI limit for today. Please try again later.",
        )
