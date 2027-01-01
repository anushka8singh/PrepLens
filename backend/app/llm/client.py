"""The only place in the app that generates text with an LLM.

Gemini does the work. Groq takes over a call when the limit of Gemini is reached.
"""

import json
import logging
import math
import random
import time
from collections.abc import Callable
from copy import copy
from functools import lru_cache
from typing import Any, NamedTuple, Protocol, TypeVar

import httpx
from google import genai
from google.genai import types

# The SDK has no public module for the Interactions API errors yet, so
# google-genai is pinned in requirements.txt. Check this import when upgrading.
from google.genai._interactions import APIConnectionError, APIError
from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.llm.errors import (
    LLMConfigError,
    LLMError,
    LLMInvalidOutputError,
    LLMLimitError,
    LLMRequestError,
    LLMUnavailableError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_TRANSIENT_RETRIES = 2
MAX_INVALID_OUTPUT_RETRIES = 1
BASE_DELAY_SECONDS = 1.0
# For one request. A stuck model must not keep the user waiting for minutes.
TIMEOUT_MS = 60_000

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TIMEOUT_SECONDS = 60
GROQ_MAX_RETRIES = 2
# Its limits are per minute, so one minute is the longest useful wait.
GROQ_MAX_WAIT_SECONDS = 65.0
# Room for the longest answer we ask for, 11 questions, and some thinking.
GROQ_OUTPUT_TOKENS = 4_000


class LLMCall(NamedTuple):
    """One request to the provider. `status` is "ok" or the name of the error."""

    purpose: str
    model: str
    tokens: int | None
    status: str
    # More than one for a batch of embeddings, as the provider counts it.
    requests: int = 1


class LLMClient(Protocol):
    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        """Return the model's answer as a validated `schema` object.

        `purpose` is a short label for logs, such as "grade_answers".
        Raises a subclass of LLMError on failure.
        """
        ...


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        backup_model: str = "",
        sleep: Callable[[float], None] = time.sleep,
        client_args: dict | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set. Add it to .env.")
        if not model:
            raise LLMConfigError("GEMINI_MODEL is not set. Add it to .env.")
        self._model = model
        # Used when the main model is busy, too slow or over its limit.
        self._backup_model = backup_model or model
        self._sleep = sleep
        self._on_call: Callable[[LLMCall], None] | None = None
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS,
                # One attempt: the SDK's own retries would multiply ours.
                retry_options=types.HttpRetryOptions(attempts=1),
                client_args=client_args,
            ),
        )

    def reporting_to(self, on_call: Callable[["LLMCall"], None]) -> "GeminiClient":
        """The same client, but `on_call` hears about every request."""
        client = copy(self)
        client._on_call = on_call
        return client

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        # Both budgets cover the whole call, so it sends at most 4 requests.
        model = self._model
        transient_retries = 0
        invalid_retries = 0
        was_limited = False
        while True:
            tokens = None
            try:
                interaction = self._request(model, prompt, schema)
                tokens = interaction.usage.total_tokens if interaction.usage else None
                if interaction.status != "completed":
                    raise LLMInvalidOutputError(
                        f"The model did not finish its answer (status: {interaction.status})."
                    )
                result = parse_output(interaction.output_text or "", schema)
            except LLMError as error:
                self._report(purpose, model, tokens, type(error).__name__)
                was_limited = was_limited or isinstance(error, LLMLimitError)
                if isinstance(error, (LLMLimitError, LLMUnavailableError)):
                    if transient_retries == MAX_TRANSIENT_RETRIES:
                        if was_limited and not isinstance(error, LLMLimitError):
                            # The main model is over its limit, and the backup
                            # model is busy. The limit is the real problem.
                            raise LLMLimitError("Gemini usage limit reached.") from None
                        raise
                    if model != self._backup_model:
                        # Another model: no reason to wait first.
                        model = self._backup_model
                    else:
                        delay = BASE_DELAY_SECONDS * 2**transient_retries
                        self._sleep(delay + random.uniform(0, delay / 2))
                    transient_retries += 1
                elif isinstance(error, LLMInvalidOutputError):
                    if invalid_retries == MAX_INVALID_OUTPUT_RETRIES:
                        raise
                    invalid_retries += 1
                else:
                    raise
                logger.warning(
                    "LLM retry purpose=%s reason=%s next_model=%s",
                    purpose, type(error).__name__, model,
                )  # fmt: skip
            else:
                self._report(purpose, model, tokens, "ok")
                return result

    def _request(
        self, model: str, prompt: str, schema: type[BaseModel]
    ) -> Interaction:
        try:
            return self._client.interactions.create(
                model=model,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema.model_json_schema(),
                },
                # Google stores requests by default. Prompts can hold resumes.
                store=False,
            )
        except APIError as error:
            # "from None" keeps the provider's message, which may repeat parts
            # of the prompt, out of tracebacks.
            raise _to_llm_error(error) from None

    def _report(
        self, purpose: str, model: str, tokens: int | None, status: str
    ) -> None:
        _report(self._on_call, LLMCall(purpose, model, tokens, status))


class GroqClient:
    """The same job with Groq. Its free limits are small, so it is only a backup."""

    def __init__(
        self,
        api_key: str,
        model: str,
        tokens_per_minute: int,
        *,
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigError("GROQ_API_KEY is not set. Add it to .env.")
        if not model:
            raise LLMConfigError("GROQ_MODEL is not set. Add it to .env.")
        self._api_key = api_key
        self._model = model
        self._tokens_per_minute = tokens_per_minute
        self._sleep = sleep
        self._transport = transport
        self._on_call: Callable[[LLMCall], None] | None = None

    def reporting_to(self, on_call: Callable[[LLMCall], None]) -> "GroqClient":
        client = copy(self)
        client._on_call = on_call
        return client

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        body = self._body(prompt, schema)
        # The docs do not say if the answer counts for the limit too, so it does here.
        needed = estimate_tokens(json.dumps(body, ensure_ascii=False)) + GROQ_OUTPUT_TOKENS
        if needed > self._tokens_per_minute:
            raise LLMRequestError(
                f"The prompt is too long for Groq (about {needed} tokens with the answer)."
            )

        retries = 0
        while True:
            tokens, wait = None, None
            try:
                response = self._request(body)
                wait = _groq_wait(response)
                answer = _read_groq(response, self._model)
                tokens = answer.tokens
                result = parse_output(answer.text, schema)
            except LLMError as error:
                self._report(purpose, tokens, type(error).__name__)
                if retries == GROQ_MAX_RETRIES or not _can_retry_groq(error, wait):
                    raise
                retries += 1
                logger.warning("Groq retry purpose=%s reason=%s", purpose, type(error).__name__)
                if not isinstance(error, LLMInvalidOutputError):
                    self._sleep(wait if wait is not None else BASE_DELAY_SECONDS * 2**retries)
            else:
                self._report(purpose, tokens, "ok")
                return result

    def _body(self, prompt: str, schema: type[BaseModel]) -> dict[str, Any]:
        body = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_completion_tokens": GROQ_OUTPUT_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": strict_schema(schema.model_json_schema()),
                },
            },
        }
        if self._model.startswith("openai/gpt-oss"):
            # Thinking also uses up the few tokens there are.
            body |= {"reasoning_effort": "low", "include_reasoning": False}
        return body

    def _request(self, body: dict[str, Any]) -> httpx.Response:
        try:
            with httpx.Client(
                transport=self._transport, timeout=GROQ_TIMEOUT_SECONDS
            ) as client:
                headers = {"Authorization": f"Bearer {self._api_key}"}
                return client.post(GROQ_URL, headers=headers, json=body)
        except httpx.HTTPError:
            raise LLMUnavailableError(
                "Could not reach Groq, or it took too long."
            ) from None

    def _report(self, purpose: str, tokens: int | None, status: str) -> None:
        _report(self._on_call, LLMCall(purpose, self._model, tokens, status))


class ClientWithBackup:
    """Asks `main`. If its limit is reached, `backup` gets the same prompt."""

    def __init__(self, main: LLMClient, backup: LLMClient) -> None:
        self._main = main
        self._backup = backup

    def reporting_to(self, on_call: Callable[[LLMCall], None]) -> "ClientWithBackup":
        return ClientWithBackup(
            self._main.reporting_to(on_call), self._backup.reporting_to(on_call)
        )

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        try:
            return self._main.generate_json(prompt, schema, purpose)
        except LLMLimitError as limit:
            logger.warning("LLM limit reached purpose=%s, trying the backup", purpose)
            try:
                return self._backup.generate_json(prompt, schema, purpose)
            except LLMError as error:
                logger.warning("The backup did not help: %s", error)
                # The user sees "try again in a while", which is still true.
                raise limit from None


def _report(on_call: Callable[[LLMCall], None] | None, call: LLMCall) -> None:
    logger.info(
        "LLM call purpose=%s model=%s status=%s tokens=%s",
        call.purpose, call.model, call.status, call.tokens,
    )  # fmt: skip
    if on_call:
        on_call(call)


def estimate_tokens(text: str) -> int:
    """A careful guess. English has about 4 letters for a token, code about 3.5.
    Other scripts, such as Hindi, can need a token for every letter."""
    plain = sum(letter.isascii() for letter in text)
    return math.ceil(plain / 3.5) + len(text) - plain


def strict_schema(schema: Any) -> Any:
    """Groq's strict mode: no extra fields, and every field is required."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {}
    for key, value in schema.items():
        if key in ("properties", "$defs"):
            # The keys in here are names of ours, so a field may be called "title".
            result[key] = {name: strict_schema(part) for name, part in value.items()}
        elif key not in ("title", "default"):
            result[key] = strict_schema(value)
    if schema.get("type") == "object":
        result["additionalProperties"] = False
        result["required"] = list(result.get("properties", {}))
    return result


class _GroqAnswer(NamedTuple):
    text: str
    tokens: int | None


def _read_groq(response: httpx.Response, model: str) -> _GroqAnswer:
    """The text of the answer, or our error. Never with Groq's own message, which may
    repeat parts of the prompt."""
    status = response.status_code
    if status in (413, 429):
        raise LLMLimitError(f"Groq usage limit reached (HTTP {status}).")
    if status >= 500:
        raise LLMUnavailableError(f"Groq is not available right now (HTTP {status}).")
    if status in (401, 403):
        raise LLMConfigError(
            f"Groq did not accept the API key (HTTP {status}). Check GROQ_API_KEY in .env."
        )
    if status == 404:
        raise LLMConfigError(f"Groq does not have the model {model}. Check GROQ_MODEL in .env.")
    if status != 200:
        raise LLMRequestError(f"Groq rejected the request (HTTP {status}).")
    try:
        body = response.json()
        choice = body["choices"][0]
        text, reason = choice["message"]["content"], choice["finish_reason"]
        tokens = body.get("usage", {}).get("total_tokens")
    except (ValueError, LookupError, TypeError, AttributeError):
        raise LLMInvalidOutputError("Groq sent an unknown kind of answer.") from None
    if reason != "stop" or not isinstance(text, str):
        raise LLMInvalidOutputError("Groq did not finish its answer.")
    return _GroqAnswer(text, tokens)


def _groq_wait(response: httpx.Response) -> float | None:
    """How many seconds Groq asks us to wait. Only sent with a 429."""
    try:
        return float(response.headers["retry-after"]) + 1
    except (KeyError, ValueError):
        return None


def _can_retry_groq(error: LLMError, wait: float | None) -> bool:
    if isinstance(error, LLMLimitError):
        # Without a short wait it is the limit of the day, or the prompt is too long.
        return wait is not None and wait <= GROQ_MAX_WAIT_SECONDS
    return isinstance(error, (LLMUnavailableError, LLMInvalidOutputError))


def parse_output(text: str, schema: type[T]) -> T:
    """Validate raw model output. The error never includes the output itself."""
    try:
        return schema.model_validate_json(text)
    except ValidationError as error:
        kinds = ", ".join(sorted({item["type"] for item in error.errors()}))
        raise LLMInvalidOutputError(
            f"The model's output does not match {schema.__name__} ({kinds})."
        ) from None


def _to_llm_error(error: APIError) -> LLMError:
    if isinstance(error, APIConnectionError):
        return LLMUnavailableError("Could not reach Gemini, or it took too long.")

    status = error.status_code
    code = _error_code(error)
    detail = f"HTTP {status}, {code}" if code else f"HTTP {status}"

    if status == 429:
        return LLMLimitError(f"Gemini usage limit reached ({detail}).")
    if status is not None and status >= 500:
        return LLMUnavailableError(f"Gemini is not available right now ({detail}).")
    if status in (401, 403) or _is_invalid_key(error):
        return LLMConfigError(
            f"Gemini did not accept the API key ({detail}). Check GEMINI_API_KEY in .env."
        )
    if status == 404:
        return LLMConfigError(
            f"Gemini model not found ({detail}). "
            "Check GEMINI_MODEL and GEMINI_BACKUP_MODEL in .env."
        )
    return LLMRequestError(f"Gemini rejected the request ({detail}).")


def _error_body(error: APIError) -> dict:
    body = error.body
    # The docs show a plain object, but a wrong key comes back inside a list.
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body["error"]
    return {}


def _error_code(error: APIError) -> str | None:
    body = _error_body(error)
    # Two formats exist: "code" is a name, or a number with the name in "status".
    for value in (body.get("code"), body.get("status")):
        if isinstance(value, str):
            return value
    return None


def _is_invalid_key(error: APIError) -> bool:
    # Google also reports a wrong key as a plain 400.
    message = str(_error_body(error).get("message", ""))
    return error.status_code == 400 and "api key" in message.lower()


def get_llm_client(on_call: Callable[[LLMCall], None] | None = None) -> LLMClient:
    client = _shared_client()
    return client.reporting_to(on_call) if on_call else client


@lru_cache
def _shared_client() -> GeminiClient | ClientWithBackup:
    settings = get_settings()
    gemini = GeminiClient(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        backup_model=settings.gemini_backup_model,
    )
    if not settings.groq_api_key.get_secret_value():
        return gemini
    return ClientWithBackup(gemini, get_groq_client())


def get_groq_client() -> GroqClient:
    settings = get_settings()
    return GroqClient(
        api_key=settings.groq_api_key.get_secret_value(),
        model=settings.groq_model,
        tokens_per_minute=settings.groq_tokens_per_minute,
    )
