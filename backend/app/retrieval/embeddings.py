"""Turn code chunks and searches into vectors. The only place that calls the
embedding model.
"""

import logging
import random
import re
import time
from collections.abc import Callable, Iterator, Sequence
from copy import copy
from functools import lru_cache
from typing import Any, Protocol
from uuid import UUID

import httpx2
from google import genai
from google.genai import types
from google.genai.errors import APIError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ingest.chunker import Chunk
from app.llm.client import LLMCall
from app.llm.errors import (
    LLMConfigError,
    LLMInvalidOutputError,
    LLMLimitError,
    LLMRequestError,
    LLMUnavailableError,
)
from app.models import EMBEDDING_SIZE, RepoChunk

logger = logging.getLogger(__name__)

TIMEOUT_MS = 30_000
MAX_ATTEMPTS = 6
MAX_SERVER_ERRORS = 3
# The limits are per minute, so one minute is the longest useful wait.
MAX_WAIT_SECONDS = 65.0
# Small batches fit into what is left of the limit, and lose less on an error.
BATCH_CHUNKS = 50
BATCH_CHARS = 30_000
# The model reads 8,192 tokens and silently drops the rest.
MAX_TEXT_CHARS = 20_000
MAX_SAVED_QUERIES = 100


class Embedder(Protocol):
    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text, in the same order."""
        ...

    def embed_query(self, query: str) -> list[float]: ...


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        sleep: Callable[[float], None] = time.sleep,
        client_args: dict | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set. Add it to .env.")
        if not model:
            raise LLMConfigError("GEMINI_EMBEDDING_MODEL is not set. Add it to .env.")
        self._model = model
        self._sleep = sleep
        self._on_call: Callable[[LLMCall], None] | None = None
        # Every project interview uses the same few searches, and each request
        # counts for the daily limit.
        self._queries: dict[str, list[float]] = {}
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS,
                # One attempt: the SDK's own retries would multiply ours.
                retry_options=types.HttpRetryOptions(attempts=1),
                client_args=client_args,
            ),
        )

    def reporting_to(self, on_call: Callable[[LLMCall], None]) -> "GeminiEmbedder":
        """The same embedder, but `on_call` hears about every request."""
        embedder = copy(self)
        embedder._on_call = on_call
        return embedder

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, "embed_chunks") if texts else []

    def embed_query(self, query: str) -> list[float]:
        # The format for code search from the docs. This model has no task_type.
        if query not in self._queries:
            if len(self._queries) >= MAX_SAVED_QUERIES:
                self._queries.clear()
            text = f"task: code retrieval | query: {query}"
            self._queries[query] = self._embed([text], "embed_query")[0]
        return self._queries[query]

    def _embed(self, texts: Sequence[str], purpose: str) -> list[list[float]]:
        server_errors = 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return self._request(texts, purpose)
            except (APIError, httpx2.HTTPError) as error:
                problem, wait = _explain(error, attempt)
                self._report(purpose, None, type(problem).__name__)
                server_errors += isinstance(problem, LLMUnavailableError)
                if (
                    wait is None
                    or attempt == MAX_ATTEMPTS
                    or server_errors == MAX_SERVER_ERRORS
                ):
                    # "from None" keeps Google's message, which may repeat
                    # code, out of tracebacks.
                    raise problem from None
            logger.warning("Embedding retry in %.0f s: %s", wait, type(problem).__name__)
            self._sleep(wait)
        raise AssertionError("not reached")

    def _request(self, texts: Sequence[str], purpose: str) -> list[list[float]]:
        response = self._client.models.embed_content(
            model=self._model,
            # A plain list of strings would give ONE vector for all of them.
            contents=[
                types.Content(parts=[types.Part.from_text(text=text)]) for text in texts
            ],
            config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_SIZE),
        )
        usage = response.usage_metadata
        self._report(purpose, usage.prompt_token_count if usage else None, "ok", len(texts))
        vectors = [embedding.values or [] for embedding in response.embeddings or []]
        # A wrong count would silently give chunks the vector of other code.
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_SIZE for v in vectors):
            raise LLMInvalidOutputError(
                f"Expected {len(texts)} vectors of size {EMBEDDING_SIZE}, "
                f"got {len(vectors)}."
            )
        return vectors

    def _report(
        self, purpose: str, tokens: int | None, status: str, requests: int = 1
    ) -> None:
        if self._on_call:
            self._on_call(LLMCall(purpose, self._model, tokens, status, requests))


def get_embedder(on_call: Callable[[LLMCall], None] | None = None) -> Embedder:
    embedder = _shared_embedder()
    return embedder.reporting_to(on_call) if on_call else embedder


@lru_cache
def _shared_embedder() -> GeminiEmbedder:
    settings = get_settings()
    return GeminiEmbedder(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_embedding_model,
    )


def add_chunks(db: Session, repo_id: UUID, chunks: Sequence[Chunk]) -> None:
    """Save the chunks of a repo without vectors. The caller commits."""
    db.add_all(
        RepoChunk(
            repo_id=repo_id,
            file_path=chunk.file_path,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            symbol=chunk.symbol,
            code=chunk.code,
        )
        for chunk in chunks
    )


def embed_missing(
    db: Session,
    repo_id: UUID,
    embedder: Embedder,
    on_batch: Callable[[], None] | None = None,
) -> int:
    """Give a vector to every chunk without one. Returns how many were done.

    Each batch is saved at once, so after an error a second call only does the
    rest and no request is wasted. `on_batch` runs before each of these commits.
    """
    missing = db.scalars(
        select(RepoChunk)
        .where(RepoChunk.repo_id == repo_id, RepoChunk.embedding.is_(None))
        .order_by(RepoChunk.file_path, RepoChunk.start_line)
    ).all()
    for batch in _batches(missing):
        # No open transaction while we wait for Gemini.
        db.commit()
        vectors = embedder.embed_documents([document_text(chunk) for chunk in batch])
        for chunk, vector in zip(batch, vectors, strict=True):
            chunk.embedding = vector
        if on_batch:
            on_batch()
        db.commit()
    return len(missing)


def document_text(chunk: RepoChunk) -> str:
    """The format for documents from the docs. The path and name help a lot."""
    title = f"{chunk.file_path} {chunk.symbol or ''}".strip()
    return f"title: {title} | text: {chunk.code}"[:MAX_TEXT_CHARS]


def _batches(chunks: Sequence[RepoChunk]) -> Iterator[list[RepoChunk]]:
    batch: list[RepoChunk] = []
    chars = 0
    for chunk in chunks:
        size = len(document_text(chunk))
        if batch and (len(batch) == BATCH_CHUNKS or chars + size > BATCH_CHARS):
            yield batch
            batch, chars = [], 0
        batch.append(chunk)
        chars += size
    if batch:
        yield batch


def _explain(error: Exception, attempt: int) -> tuple[Exception, float | None]:
    """Our error, and how long to wait before another try. None: do not retry."""
    backoff = 2.0**attempt + random.uniform(0, 1)
    if not isinstance(error, APIError):
        return LLMUnavailableError("Could not reach Gemini, or it took too long."), backoff

    detail = f"HTTP {error.code}, {error.status}"
    if error.code == 429:
        limit = LLMLimitError(f"Gemini embedding limit reached ({detail}).")
        items = _error_details(error)
        if any("PerDay" in str(item.get("violations", "")) for item in items):
            return limit, None  # waiting a minute does not help
        return limit, min(_retry_delay(items) or backoff, MAX_WAIT_SECONDS)
    if error.code >= 500:
        return LLMUnavailableError(f"Gemini is not available right now ({detail})."), backoff
    if error.code in (401, 403, 404) or "api key" in str(error.message).lower():
        return LLMConfigError(
            f"Gemini did not accept the key or the model ({detail}). "
            "Check GEMINI_API_KEY and GEMINI_EMBEDDING_MODEL in .env."
        ), None
    return LLMRequestError(f"Gemini rejected the embedding request ({detail})."), None


def _error_details(error: APIError) -> list[dict[str, Any]]:
    body = error.details if isinstance(error.details, dict) else {}
    inner = body.get("error", body)
    items = inner.get("details") if isinstance(inner, dict) else None
    return [item for item in items or [] if isinstance(item, dict)]


def _retry_delay(items: list[dict[str, Any]]) -> float | None:
    """Google says how long to wait, such as "retryDelay": "34s"."""
    for item in items:
        match = re.fullmatch(r"([\d.]+)s", str(item.get("retryDelay", "")))
        if match:
            return float(match[1]) + 1
    return None
