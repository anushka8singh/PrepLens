"""A stand-in for the real client, so tests never call an LLM."""

from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from app.llm.client import parse_output

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class FakeCall:
    prompt: str
    schema: type[BaseModel]
    purpose: str


class FakeLLMClient:
    """Returns the queued replies in order and records every call.

    A reply is a Pydantic object, a raw JSON string (checked against the schema
    like real output) or an exception to raise. There are no retries here.
    """

    def __init__(self, *replies: BaseModel | str | Exception) -> None:
        self._replies = list(replies)
        self.calls: list[FakeCall] = []

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        self.calls.append(FakeCall(prompt, schema, purpose))
        if not self._replies:
            raise AssertionError(f"FakeLLMClient has no reply left for '{purpose}'")
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else reply.model_dump_json()
        return parse_output(text, schema)
