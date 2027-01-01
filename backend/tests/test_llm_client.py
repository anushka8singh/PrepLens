import json
import logging
from copy import copy

import httpx2
import pytest
from pydantic import BaseModel

from app.llm.client import GeminiClient
from app.llm.errors import (
    LLMConfigError,
    LLMInvalidOutputError,
    LLMLimitError,
    LLMRequestError,
    LLMUnavailableError,
)
from app.llm.fake import FakeLLMClient


class City(BaseModel):
    name: str


GOOD = '{"name": "Delhi"}'
PROMPT = "PRIVATE-RESUME-TEXT"


def ok(text: str, status: str = "completed") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "test",
            "created": "2026-01-01T00:00:00Z",
            "updated": "2026-01-01T00:00:00Z",
            "status": status,
            "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": text}]}
            ],
            "usage": {"total_tokens": 12},
        },
    )


def fail(status: int, code: str = "some_code", message: str = PROMPT) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"code": code, "message": message}})


# What Google really sends for a wrong key (seen on 24 December 2026).
WRONG_KEY = httpx2.Response(
    400,
    json=[
        {
            "error": {
                "code": 400,
                "message": "API key not valid. Please pass a valid API key.",
                "status": "INVALID_ARGUMENT",
            }
        }
    ],
)


class Gemini:
    """The real SDK on top of a fake network.

    Creating an SDK client is slow, so all tests share one and `current` points
    to the test that is running.
    """

    current: "Gemini"
    client = GeminiClient(
        "test-key",
        "test-model",
        sleep=lambda seconds: Gemini.current.sleeps.append(seconds),
        client_args={
            "transport": httpx2.MockTransport(lambda r: Gemini.current._handle(r))
        },
    )

    def __init__(self, *replies: httpx2.Response | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[httpx2.Request] = []
        self.sleeps: list[float] = []
        Gemini.current = self

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def run(self) -> City:
        return self.client.generate_json(PROMPT, City, purpose="test")

    def run_with_backup(self) -> City:
        client = copy(self.client)
        client._backup_model = "backup-model"
        return client.generate_json(PROMPT, City, purpose="test")

    @property
    def models(self) -> list[str]:
        return [json.loads(request.content)["model"] for request in self.requests]


def test_returns_validated_object_and_sends_the_right_request() -> None:
    gemini = Gemini(ok(GOOD))

    assert gemini.run() == City(name="Delhi")

    body = json.loads(gemini.requests[0].content)
    assert body["model"] == "test-model"
    assert body["input"] == PROMPT
    assert body["store"] is False
    assert body["response_format"]["schema"] == City.model_json_schema()


@pytest.mark.parametrize("bad", [ok("not json"), ok('{"x": 1}'), ok(GOOD, "incomplete")])
def test_invalid_output_is_retried_once(bad: httpx2.Response) -> None:
    gemini = Gemini(bad, ok(GOOD))

    assert gemini.run() == City(name="Delhi")
    assert len(gemini.requests) == 2


def test_invalid_output_twice_raises_without_leaking_it() -> None:
    gemini = Gemini(ok("secret answer"), ok("secret answer"))

    with pytest.raises(LLMInvalidOutputError) as caught:
        gemini.run()

    assert len(gemini.requests) == 2
    assert "secret answer" not in str(caught.value)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_temporary_error_is_retried_with_growing_delay(status: int) -> None:
    gemini = Gemini(fail(status), fail(status), ok(GOOD))

    assert gemini.run() == City(name="Delhi")
    assert len(gemini.requests) == 3
    first, second = gemini.sleeps
    assert 1 <= first <= 1.5
    assert 2 <= second <= 3


@pytest.mark.parametrize(
    ("status", "expected"),
    [(429, LLMLimitError), (500, LLMUnavailableError), (503, LLMUnavailableError)],
)
def test_temporary_error_gives_up_after_two_retries(
    status: int, expected: type[Exception]
) -> None:
    gemini = Gemini(*[fail(status) for _ in range(3)])

    with pytest.raises(expected):
        gemini.run()
    assert len(gemini.requests) == 3


def test_network_error_is_retried() -> None:
    gemini = Gemini(httpx2.ConnectError("no network"), ok(GOOD))

    assert gemini.run() == City(name="Delhi")


@pytest.mark.parametrize(
    "problem", [fail(503), fail(429), httpx2.ReadTimeout("too slow")]
)
def test_backup_model_answers_at_once_when_the_main_one_cannot(
    problem: httpx2.Response | Exception,
) -> None:
    gemini = Gemini(problem, ok(GOOD))

    assert gemini.run_with_backup() == City(name="Delhi")
    assert gemini.models == ["test-model", "backup-model"]
    assert gemini.sleeps == []


def test_backup_model_is_used_for_the_rest_of_the_call() -> None:
    gemini = Gemini(fail(503), ok("bad"), fail(503), ok(GOOD))

    assert gemini.run_with_backup() == City(name="Delhi")
    assert gemini.models == ["test-model"] + ["backup-model"] * 3
    assert len(gemini.sleeps) == 1


def test_both_models_down_gives_up_after_three_requests() -> None:
    gemini = Gemini(*[fail(503) for _ in range(3)])

    with pytest.raises(LLMUnavailableError):
        gemini.run_with_backup()
    assert len(gemini.requests) == 3


@pytest.mark.parametrize("reply", [ok(GOOD), fail(400), fail(401)])
def test_backup_model_is_not_used_without_need(reply: httpx2.Response) -> None:
    gemini = Gemini(reply)

    try:
        gemini.run_with_backup()
    except (LLMConfigError, LLMRequestError):
        pass
    assert gemini.models == ["test-model"]


def test_both_retry_kinds_together_stay_within_four_requests() -> None:
    gemini = Gemini(fail(503), ok("bad"), fail(429), ok("bad"))

    with pytest.raises(LLMInvalidOutputError):
        gemini.run()
    assert len(gemini.requests) == 4


@pytest.mark.parametrize(
    ("reply", "expected", "hint"),
    [
        (fail(401), LLMConfigError, "GEMINI_API_KEY"),
        (fail(403), LLMConfigError, "GEMINI_API_KEY"),
        (WRONG_KEY, LLMConfigError, "GEMINI_API_KEY"),
        (fail(404), LLMConfigError, "GEMINI_MODEL"),
        (fail(400), LLMRequestError, "rejected"),
    ],
)
def test_permanent_error_is_clear_and_not_retried(
    reply: httpx2.Response, expected: type[Exception], hint: str
) -> None:
    gemini = Gemini(reply)

    with pytest.raises(expected, match=hint) as caught:
        gemini.run()
    assert len(gemini.requests) == 1
    assert PROMPT not in str(caught.value)


@pytest.mark.parametrize(
    ("key", "model", "hint"), [("", "m", "GEMINI_API_KEY"), ("k", "", "GEMINI_MODEL")]
)
def test_missing_settings_give_a_clear_error(key: str, model: str, hint: str) -> None:
    with pytest.raises(LLMConfigError, match=hint):
        GeminiClient(key, model)


def test_logs_hold_no_prompt_output_or_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    Gemini(fail(503), ok("bad"), ok(GOOD)).run()

    assert "purpose=test" in caplog.text
    for private in (PROMPT, "Delhi", "test-key"):
        assert private not in caplog.text


def test_fake_client_replays_replies_and_records_calls() -> None:
    fake = FakeLLMClient(City(name="Pune"), GOOD, LLMLimitError("limit"), "bad")

    assert fake.generate_json("p1", City, "first") == City(name="Pune")
    assert fake.generate_json("p2", City, "second") == City(name="Delhi")
    with pytest.raises(LLMLimitError):
        fake.generate_json("p3", City, "third")
    with pytest.raises(LLMInvalidOutputError):
        fake.generate_json("p4", City, "fourth")
    with pytest.raises(AssertionError):
        fake.generate_json("p5", City, "fifth")
    assert [call.purpose for call in fake.calls][:2] == ["first", "second"]


def test_every_request_is_reported() -> None:
    gemini = Gemini(fail(503), ok("bad"), ok(GOOD))
    calls = []
    gemini.client.reporting_to(calls.append).generate_json(PROMPT, City, "test")

    assert calls == [
        ("test", "test-model", None, "LLMUnavailableError", 1),
        ("test", "test-model", 12, "LLMInvalidOutputError", 1),
        ("test", "test-model", 12, "ok", 1),
    ]
    assert gemini.client._on_call is None  # the shared client is not changed
