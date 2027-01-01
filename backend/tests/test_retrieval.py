import json
import logging
from uuid import UUID, uuid4

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.chunker import Chunk
from app.llm.errors import (
    LLMConfigError,
    LLMError,
    LLMInvalidOutputError,
    LLMLimitError,
    LLMRequestError,
    LLMUnavailableError,
)
from app.models import EMBEDDING_SIZE, Repo, RepoChunk
from app.retrieval import embeddings
from app.retrieval.embeddings import (
    GeminiEmbedder,
    add_chunks,
    embed_missing,
)
from app.retrieval.search import _search_words, merge_rankings, search
from tests.test_database import new_repo, new_user

# --- Gemini, on a fake network ---


def vectors(count: int, size: int = EMBEDDING_SIZE) -> httpx2.Response:
    values = [{"values": [float(n)] * size} for n in range(count)]
    return httpx2.Response(200, json={"embeddings": values})


def fail(status: int, *details: dict, message: str = "PRIVATE-CODE") -> httpx2.Response:
    error = {"code": status, "message": message, "status": "X", "details": list(details)}
    return httpx2.Response(status, json={"error": error})


WAIT_34 = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "34s"}
PER_DAY = {"violations": [{"quotaId": "EmbedContentRequestsPerDayPerProject-FreeTier"}]}


class Gemini:
    """The real SDK on top of a fake network."""

    def __init__(self, *replies: httpx2.Response | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.sleeps: list[float] = []
        self.embedder = GeminiEmbedder(
            "test-key",
            "test-model",
            sleep=self.sleeps.append,
            client_args={"transport": httpx2.MockTransport(self._handle)},
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_each_text_is_sent_on_its_own_and_gets_its_own_vector() -> None:
    gemini = Gemini(vectors(3))

    result = gemini.embedder.embed_documents(["a", "b", "c"])

    assert [vector[0] for vector in result] == [0, 1, 2]
    # One text in each entry: several in one entry would share a vector.
    sent = gemini.requests[0]["requests"]
    assert [entry["content"]["parts"] for entry in sent] == [
        [{"text": "a"}], [{"text": "b"}], [{"text": "c"}],
    ]  # fmt: skip
    assert all("768" in json.dumps(entry) for entry in sent)


@pytest.mark.parametrize("reply", [vectors(1), vectors(4), vectors(0), vectors(3, size=3072)])
def test_a_wrong_count_or_size_is_an_error(reply: httpx2.Response) -> None:
    with pytest.raises(LLMInvalidOutputError):
        Gemini(reply).embedder.embed_documents(["a", "b", "c"])


def test_every_request_is_reported() -> None:
    reply = {"embeddings": [{"values": [0.0] * EMBEDDING_SIZE}] * 2}
    counted = httpx2.Response(200, json=reply | {"usageMetadata": {"promptTokenCount": 7}})
    gemini = Gemini(fail(503), counted, vectors(1))
    calls = []
    embedder = gemini.embedder.reporting_to(calls.append)
    embedder.embed_documents(["a", "b"])
    embedder.embed_query("c")

    # Google counts every text as a request, also in a batch.
    assert calls == [
        ("embed_chunks", "test-model", None, "LLMUnavailableError", 1),
        ("embed_chunks", "test-model", 7, "ok", 2),
        ("embed_query", "test-model", None, "ok", 1),
    ]
    assert gemini.embedder._on_call is None  # the shared embedder is not changed


def test_query_has_the_format_for_code_search() -> None:
    gemini = Gemini(vectors(1))
    gemini.embedder.embed_query("login check")
    assert "task: code retrieval | query: login check" in json.dumps(gemini.requests[0])


def test_the_same_query_is_sent_only_once() -> None:
    gemini = Gemini(vectors(1), vectors(1))
    first = gemini.embedder.embed_query("login")
    # A copy for another user shares the saved queries.
    assert gemini.embedder.reporting_to(lambda call: None).embed_query("login") == first
    gemini.embedder.embed_query("database")
    assert len(gemini.requests) == 2


def test_waits_as_long_as_google_says() -> None:
    gemini = Gemini(fail(429, WAIT_34), fail(429), vectors(1))

    assert len(gemini.embedder.embed_documents(["a"])) == 1
    assert gemini.sleeps[0] == 35
    assert 4 <= gemini.sleeps[1] <= 5


@pytest.mark.parametrize(
    ("replies", "expected"),
    [
        ([fail(429, PER_DAY, WAIT_34)], LLMLimitError),
        ([fail(429)] * 6, LLMLimitError),
        ([fail(503)] * 3, LLMUnavailableError),
        ([httpx2.ConnectError("no network")] * 3, LLMUnavailableError),
        ([fail(400)], LLMRequestError),
        ([fail(400, message="API key not valid.")], LLMConfigError),
        ([fail(404)], LLMConfigError),
    ],
)
def test_gives_up_with_a_clear_error(
    replies: list, expected: type[LLMError], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    gemini = Gemini(*replies)

    with pytest.raises(expected) as caught:
        gemini.embedder.embed_documents(["PRIVATE-CODE"])

    assert gemini.replies == []
    assert len(gemini.sleeps) == len(replies) - 1
    for text in (str(caught.value), caplog.text):
        assert "PRIVATE-CODE" not in text and "test-key" not in text


@pytest.mark.parametrize(
    ("key", "model", "hint"),
    [("", "m", "GEMINI_API_KEY"), ("k", "", "GEMINI_EMBEDDING_MODEL")],
)
def test_missing_settings_give_a_clear_error(key: str, model: str, hint: str) -> None:
    with pytest.raises(LLMConfigError, match=hint):
        GeminiEmbedder(key, model)


# --- Saving vectors ---


class FakeEmbedder:
    """Each topic is one direction. A text points to the topics it mentions."""

    TOPICS = ("sign in", "draw", "email")

    def __init__(self, fail_after: int | None = None) -> None:
        self.batches: list[list[str]] = []
        self.fail_after = fail_after

    def embed_documents(self, texts):
        if self.fail_after is not None and len(self.batches) == self.fail_after:
            raise LLMLimitError("limit")
        self.batches.append(list(texts))
        return [self._vector(text) for text in texts]

    def embed_query(self, query):
        return self._vector(query)

    def _vector(self, text: str) -> list[float]:
        found = [float(topic in text) for topic in self.TOPICS]
        return found + [0.1] + [0.0] * (EMBEDDING_SIZE - len(found) - 1)


def add_code(db: Session, repo: Repo, *codes: str, symbols: tuple = ()) -> None:
    add_chunks(
        db,
        repo.id,
        [
            Chunk(f"src/f{n}.py", 1, 1, symbols[n] if symbols else None, code)
            for n, code in enumerate(codes)
        ],
    )
    db.commit()


def count_missing(db: Session, repo_id: UUID) -> int:
    query = select(RepoChunk.id).where(
        RepoChunk.repo_id == repo_id, RepoChunk.embedding.is_(None)
    )
    return len(db.scalars(query).all())


def test_embeds_in_batches_and_continues_after_an_error(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(embeddings, "BATCH_CHUNKS", 2)
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "a", "b", "c", "d", "e")

    first = FakeEmbedder(fail_after=2)
    with pytest.raises(LLMLimitError):
        embed_missing(db, repo.id, first)
    assert [len(batch) for batch in first.batches] == [2, 2]
    assert count_missing(db, repo.id) == 1

    second = FakeEmbedder()
    assert embed_missing(db, repo.id, second) == 1
    assert second.batches == [["title: src/f4.py | text: e"]]
    assert count_missing(db, repo.id) == 0
    assert embed_missing(db, repo.id, FakeEmbedder(fail_after=0)) == 0


def test_large_chunks_make_smaller_batches_and_are_cut(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "x" * 25_000, "y" * 9_000, "z" * 9_000, "a", "b" * 15_000)
    embedder = FakeEmbedder()
    embed_missing(db, repo.id, embedder)

    assert [len(batch) for batch in embedder.batches] == [2, 3]
    assert len(embedder.batches[0][0]) == embeddings.MAX_TEXT_CHARS


# --- Search ---


def codes(results) -> list[str]:
    return [result.chunk.code for result in results]


def test_finds_by_meaning_and_by_words(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(
        db, repo,
        "authenticate()  # sign in", "draw_circle()", "x = 1", "JWT_SECRET = load()",
        "checkPassword(user.name)",
    )  # fmt: skip
    embedder = FakeEmbedder()
    embed_missing(db, repo.id, embedder)

    def first(query: str) -> str:
        return codes(search(db, repo.id, query, embedder))[0]

    assert first("sign in") == "authenticate()  # sign in"
    # Names are split, so their words are found in any style.
    assert first("jwt secret") == "JWT_SECRET = load()"
    assert first("jwtSecret") == "JWT_SECRET = load()"
    assert first("checking passwords") == "checkPassword(user.name)"


def test_a_match_in_the_name_counts_more(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "token", "pass", symbols=("other", "Auth.make_token"))
    found = [db.get(RepoChunk, i).code for i in _search_words(db, repo.id, "token")]
    assert found == ["pass", "token"]


def test_a_rare_word_counts_more(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "check()", "check(1)", "check(2)", "check(3)", "password")
    found = _search_words(db, repo.id, "check the password")
    assert db.get(RepoChunk, found[0]).code == "password"


def test_never_returns_code_of_another_repo(db: Session) -> None:
    user = new_user(db)
    mine, other = new_repo(db, user), new_repo(db, user)
    add_code(db, mine, "x = 1")
    add_code(db, other, "sign in", "login password")
    embedder = FakeEmbedder()
    for repo in (mine, other):
        embed_missing(db, repo.id, embedder)

    assert codes(search(db, mine.id, "sign in login password", embedder)) == ["x = 1"]
    assert search(db, uuid4(), "sign in", embedder) == []


def test_returns_five_with_similarity(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, *[f"email {n}" for n in range(9)])
    embedder = FakeEmbedder()
    embed_missing(db, repo.id, embedder)

    results = search(db, repo.id, "email", embedder)
    assert len(results) == len(set(codes(results))) == 5
    assert all(result.similarity == pytest.approx(1) for result in results)


@pytest.mark.parametrize("query", ["", "!!!", "' | & :* \\ (", "the", "हिंदी", "a" * 5000])
def test_strange_searches_do_not_fail(db: Session, query: str) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "x = 1")
    embedder = FakeEmbedder()
    embed_missing(db, repo.id, embedder)
    assert codes(search(db, repo.id, query, embedder)) == ["x = 1"]


def test_chunks_without_a_vector_are_not_found(db: Session) -> None:
    repo = new_repo(db, new_user(db))
    add_code(db, repo, "login")
    assert search(db, repo.id, "login", FakeEmbedder()) == []


def test_merging_rankings() -> None:
    a, b, c, d = (uuid4() for _ in range(4))
    # b is good in both lists, so it beats the first place of one list.
    assert merge_rankings([[a, b, c], [d, b]]) == [b, a, d, c]
    assert merge_rankings([[a, b], []]) == [a, b]
