"""Groq as the backup for the limit of Gemini. No real requests."""

import json
import logging
from copy import copy

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from app.core.config import get_settings
from app.ingest import resume_tasks
from app.ingest.repo_tasks import RepoDescription
from app.interview import tasks as interview_tasks
from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.project_questions import ProjectQuestionDrafts
from app.interview.questions import ResumeQuestionDrafts
from app.llm import client as llm_client
from app.llm import usage
from app.llm.client import (
    GROQ_URL,
    ClientWithBackup,
    GeminiClient,
    GroqClient,
    estimate_tokens,
    get_llm_client,
    strict_schema,
)
from app.llm.errors import (
    LLMConfigError,
    LLMInvalidOutputError,
    LLMLimitError,
    LLMRequestError,
    LLMUnavailableError,
)
from app.llm.fake import FakeLLMClient
from app.llm.schemas import ParsedResume
from app.models import LLMUsage
from tests.test_interview_api import DRAFTS, add_resume, answer_all, start
from tests.test_llm_client import GOOD, PROMPT, City, Gemini, fail, ok
from tests.test_resume import PARSED

MODEL = "openai/gpt-oss-120b"


def groq_ok(text: str, reason: str = "stop") -> httpx.Response:
    choice = {"message": {"role": "assistant", "content": text}, "finish_reason": reason}
    return httpx.Response(200, json={"choices": [choice], "usage": {"total_tokens": 34}})


def groq_fail(status: int, **headers: str) -> httpx.Response:
    body = {"error": {"message": PROMPT, "type": "some_error"}}
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    return httpx.Response(status, json=body, headers=headers)


class Groq:
    """The real client on top of a fake network."""

    def __init__(self, *replies: httpx.Response | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.client = GroqClient(
            "groq-key", MODEL, 8_000,
            sleep=self.sleeps.append, transport=httpx.MockTransport(self._handle),
        )  # fmt: skip

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def run(self, prompt: str = PROMPT) -> City:
        return self.client.generate_json(prompt, City, purpose="test")


# --- Groq alone ---


def test_sends_the_prompt_with_the_same_schema() -> None:
    groq = Groq(groq_ok(GOOD))
    assert groq.run() == City(name="Delhi")
    request = groq.requests[0]
    assert str(request.url) == GROQ_URL
    assert request.headers["authorization"] == "Bearer groq-key"
    body = json.loads(request.content)
    assert body["model"] == MODEL
    assert body["messages"] == [{"role": "user", "content": PROMPT}]
    assert body["response_format"]["json_schema"] == {
        "name": "City",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    }


@pytest.mark.parametrize(
    "schema",
    [ParsedResume, ResumeQuestionDrafts, ProjectQuestionDrafts, GradingReply, RepoDescription],
)
def test_every_schema_of_the_app_fits_the_strict_rules(schema: type[BaseModel]) -> None:
    original = schema.model_json_schema()
    strict = strict_schema(original)
    pairs = [(original, strict)]
    pairs += [(part, strict["$defs"][name]) for name, part in original.get("$defs", {}).items()]
    for before, after in pairs:
        assert after["additionalProperties"] is False
        # Strict mode would force an optional field, which would change the schema.
        assert after["required"] == list(before["properties"]) == before["required"]


def test_a_field_may_be_called_title() -> None:
    class Book(BaseModel):
        title: str

    assert strict_schema(Book.model_json_schema())["properties"] == {"title": {"type": "string"}}


def test_a_long_prompt_is_not_sent() -> None:
    groq = Groq()
    with pytest.raises(LLMRequestError, match="too long for Groq"):
        groq.run("word " * 4_000)
    assert groq.requests == []


def test_token_guess_is_careful() -> None:
    assert estimate_tokens("a" * 35) == 10
    assert estimate_tokens("नमस्ते") == 6


def test_waits_as_long_as_groq_says() -> None:
    groq = Groq(groq_fail(429, retry_after="20"), groq_ok(GOOD))
    assert groq.run() == City(name="Delhi")
    assert groq.sleeps == [21]


@pytest.mark.parametrize(
    "reply", [groq_fail(429, retry_after="3600"), groq_fail(429), groq_fail(413)]
)
def test_does_not_wait_for_the_limit_of_the_day(reply: httpx.Response) -> None:
    groq = Groq(reply)
    with pytest.raises(LLMLimitError):
        groq.run()
    assert (len(groq.requests), groq.sleeps) == (1, [])


@pytest.mark.parametrize(
    "problem",
    [groq_fail(503), httpx.ReadTimeout(PROMPT), groq_ok("bad"), groq_ok(GOOD, "length")],
)
def test_other_short_problems_are_tried_again(problem) -> None:
    groq = Groq(problem, groq_ok(GOOD))
    assert groq.run() == City(name="Delhi")


@pytest.mark.parametrize(
    ("replies", "expected"),
    [
        ([groq_fail(503)] * 3, LLMUnavailableError),
        ([groq_ok("bad")] * 3, LLMInvalidOutputError),
        ([httpx.Response(200, text="<html>")] * 3, LLMInvalidOutputError),
        ([httpx.Response(200, json=[])] * 3, LLMInvalidOutputError),
        ([groq_fail(401)], LLMConfigError),
        ([groq_fail(404)], LLMConfigError),
        ([groq_fail(400)], LLMRequestError),
    ],
)
def test_gives_up_with_a_clear_error(replies: list, expected: type, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    groq = Groq(*replies)
    with pytest.raises(expected) as caught:
        groq.run()
    assert groq.replies == []
    for private in (PROMPT, "groq-key"):
        assert private not in str(caught.value) + caplog.text


# --- Gemini first, then Groq ---


def test_groq_takes_over_when_gemini_stays_limited() -> None:
    gemini, groq = Gemini(*[fail(429)] * 3), Groq(groq_ok(GOOD))
    calls = []
    both = ClientWithBackup(gemini.client, groq.client).reporting_to(calls.append)
    assert both.generate_json(PROMPT, City, "test") == City(name="Delhi")
    assert [(call.model, call.status) for call in calls] == [
        *[("test-model", "LLMLimitError")] * 3,
        (MODEL, "ok"),
    ]
    assert calls[-1].tokens == 34


@pytest.mark.parametrize(
    ("replies", "error"),
    [
        ([ok(GOOD)], None),
        ([fail(429), ok(GOOD)], None),
        ([fail(503)] * 3, LLMUnavailableError),
        ([ok("bad")] * 2, LLMInvalidOutputError),
        ([fail(401)], LLMConfigError),
    ],
)
def test_groq_is_not_asked_without_a_limit(replies: list, error: type | None) -> None:
    groq = Groq()
    both = ClientWithBackup(Gemini(*replies).client, groq.client)
    if error:
        with pytest.raises(error):
            both.generate_json(PROMPT, City, "test")
    else:
        both.generate_json(PROMPT, City, "test")
    assert groq.requests == []


def test_a_limited_model_with_a_busy_backup_model_counts_as_limited() -> None:
    gemini, groq = Gemini(fail(429), fail(503), fail(503)), Groq(groq_ok(GOOD))
    main = copy(gemini.client)
    main._backup_model = "backup-model"
    assert ClientWithBackup(main, groq.client).generate_json(PROMPT, City, "test")


@pytest.mark.parametrize("problem", ["too long", groq_fail(429), groq_fail(401)])
def test_if_groq_cannot_help_the_error_is_the_limit(problem) -> None:
    prompt = "word " * 4_000 if problem == "too long" else PROMPT
    groq = Groq(*([] if problem == "too long" else [problem]))
    both = ClientWithBackup(FakeLLMClient(LLMLimitError("Gemini limit")), groq.client)
    with pytest.raises(LLMLimitError, match="Gemini limit"):
        both.generate_json(prompt, City, "test")


def test_groq_is_used_only_with_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (("gemini_api_key", "k"), ("groq_api_key", "")):
        monkeypatch.setattr(get_settings(), name, SecretStr(value))
    monkeypatch.setattr(get_settings(), "gemini_model", "m")
    monkeypatch.setattr(llm_client, "GeminiClient", lambda **options: FakeLLMClient())
    llm_client._shared_client.cache_clear()
    try:
        assert isinstance(get_llm_client(), FakeLLMClient)
        monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("k"))
        llm_client._shared_client.cache_clear()
        assert isinstance(get_llm_client(), ClientWithBackup)
    finally:
        llm_client._shared_client.cache_clear()


# --- The whole interview ---


def test_an_interview_finishes_through_groq(asha, llm, open_session, db, monkeypatch) -> None:
    """Gemini answers every request with a 429."""
    llm()
    gemini = Gemini(*[fail(429)] * 100)
    names = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        names.append(name)
        if name == "GradingReply":
            prompt = body["messages"][0]["content"]
            items = json.loads(prompt.rpartition("<answers>")[2].partition("</answers>")[0])
            points = [PointMark(point_number=n, quote="my answer", status="covered") for n in (1, 2, 3)]
            marks = [
                AnswerMarks(answer_number=i["answer_number"], points=points, feedback="Good.")
                for i in items
            ]
            return groq_ok(GradingReply(answers=marks).model_dump_json())
        reply = {"ParsedResume": PARSED, "ResumeQuestionDrafts": DRAFTS}[name]
        return groq_ok(reply.model_dump_json())

    groq = GroqClient("k", MODEL, 8_000, transport=httpx.MockTransport(answer))
    both = ClientWithBackup(gemini.client, groq)
    monkeypatch.setattr(usage, "get_llm_client", lambda on_call: both.reporting_to(on_call))
    monkeypatch.setattr(usage, "new_session", open_session)
    for module in (resume_tasks, interview_tasks):
        monkeypatch.setattr(module, "llm_for_user", usage.llm_for_user)

    url = start(asha)
    answer_all(asha, url)
    assert asha.post(f"{url}/submit").status_code == 202
    body = asha.get(url).json()
    assert (body["status"], body["score"]) == ("completed", 100)
    assert names == ["ParsedResume", "ResumeQuestionDrafts", "GradingReply", "GradingReply"]
    done = [row.model for row in db.query(LLMUsage).filter_by(status="ok")]
    assert done == [MODEL] * 4


def test_without_help_from_groq_the_user_sees_try_later(asha, llm) -> None:
    fake = llm()
    both = ClientWithBackup(FakeLLMClient(LLMLimitError("Gemini limit")), Groq(groq_fail(429)).client)
    fake.generate_json = both.generate_json
    resume_id = add_resume(asha)
    body = asha.get(f"/api/resumes/{resume_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "The AI limit is reached. Please try again in a while."
