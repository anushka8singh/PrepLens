"""Find the code of a repo that fits a search.

Two searches run side by side. Vectors find code with the same meaning ("log in"
finds "authenticate"). Full-text search finds exact names ("JWT_SECRET").
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Text, cast, func, literal, literal_column, select
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.orm import Session

from app.models import RepoChunk
from app.retrieval.embeddings import Embedder

TOP_CHUNKS = 5
# How many results of each search take part in the merge.
CANDIDATES = 20
# The usual value for reciprocal rank fusion. A larger one makes first places
# count less.
RRF_K = 60
MAX_WORDS = 20

_ENGLISH = cast(literal("english", Text), REGCONFIG)


@dataclass(frozen=True)
class SearchResult:
    chunk: RepoChunk
    # How close the meaning is, up to 1. The order also depends on the words.
    similarity: float


def search(
    db: Session, repo_id: UUID, query: str, embedder: Embedder, limit: int = TOP_CHUNKS
) -> list[SearchResult]:
    """Return the best chunks of one repo, best first.

    The caller must have checked that the repo belongs to the user.
    """
    vector = embedder.embed_query(query)
    distance = RepoChunk.embedding.cosine_distance(vector)
    # At most 800 rows, so every distance is read and no vector index is needed.
    distances = {
        chunk_id: value
        for chunk_id, value in db.execute(
            select(RepoChunk.id, distance)
            .where(RepoChunk.repo_id == repo_id, RepoChunk.embedding.is_not(None))
            .order_by(distance, RepoChunk.id)
        )
    }
    by_meaning = list(distances)[:CANDIDATES]
    by_words = [i for i in _search_words(db, repo_id, query) if i in distances]

    best = merge_rankings([by_meaning, by_words])[:limit]
    chunks = {
        chunk.id: chunk
        for chunk in db.scalars(
            select(RepoChunk).where(RepoChunk.repo_id == repo_id, RepoChunk.id.in_(best))
        )
    }
    return [SearchResult(chunks[i], 1 - distances[i]) for i in best]


def merge_rankings(rankings: Sequence[Sequence[UUID]]) -> list[UUID]:
    """Reciprocal rank fusion: each list gives 1 / (60 + place) points.

    Only places count, because the scores of two searches cannot be compared.
    """
    points: dict[UUID, float] = {}
    for ranking in rankings:
        for place, item in enumerate(ranking, start=1):
            points[item] = points.get(item, 0) + 1 / (RRF_K + place)
    return sorted(points, key=points.__getitem__, reverse=True)


def _search_words(db: Session, repo_id: UUID, query: str) -> list[UUID]:
    found = re.findall(r"[^\W_]+", _split_camel_case(query).lower())
    words = list(dict.fromkeys(found))[:MAX_WORDS]
    if not words:
        return []
    # A match in the path or name (weight C) counts twice as much as one in the
    # code (D). Measured on this project: more than that, or less for long
    # chunks, lets small files with a fitting name push out the real code.
    names = _to_words(RepoChunk.file_path + " " + func.coalesce(RepoChunk.symbol, ""))
    document = func.setweight(names, literal_column("'C'")).op("||")(
        func.setweight(_to_words(RepoChunk.code), literal_column("'D'"))
    )
    # Materialized: Postgres splits each chunk once, not once for every word.
    documents = (
        select(RepoChunk.id, document.label("words"))
        .where(RepoChunk.repo_id == repo_id)
        .cte("documents")
        .prefix_with("MATERIALIZED")
    )
    rows = db.execute(
        select(
            documents.c.id,
            *(
                func.ts_rank(documents.c.words, func.to_tsquery(_ENGLISH, word))
                for word in words
            ),
        ).order_by(documents.c.id)
    ).all()

    # A word that few chunks have says more than one that is everywhere: in
    # "login and password check", "password" matters and "check" hardly does.
    points = dict.fromkeys((row[0] for row in rows), 0.0)
    for column in range(1, len(words) + 1):
        matches = [(row[0], row[column]) for row in rows if row[column] > 0]
        for chunk_id, rank in matches:
            points[chunk_id] += rank * math.log(1 + len(rows) / len(matches))
    best = sorted(points, key=points.__getitem__, reverse=True)[:CANDIDATES]
    return [chunk_id for chunk_id in best if points[chunk_id] > 0]


def _split_camel_case(text: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)


def _to_words(column):
    """The same splitting in Postgres: "verifyPassword(user.id)" is 4 words."""
    split = func.regexp_replace(column, "([a-z0-9])([A-Z])", r"\1 \2", "g")
    return func.to_tsvector(_ENGLISH, func.regexp_replace(split, "[^[:alnum:]]+", " ", "g"))
