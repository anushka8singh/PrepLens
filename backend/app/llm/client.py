"""The only place in the app that generates text with an LLM."""

import logging
import random
import time
from collections.abc import Callable
from copy import copy
from functools import lru_cache
from typing import NamedTuple, Protocol, TypeVar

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
                if isinstance(error, (LLMLimitError, LLMUnavailableError)):
                    if transient_retries == MAX_TRANSIENT_RETRIES:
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
        logger.info(
            "LLM call purpose=%s model=%s status=%s tokens=%s",
            purpose, model, status, tokens,
        )  # fmt: skip
        if self._on_call:
            self._on_call(LLMCall(purpose, model, tokens, status))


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
def _shared_client() -> GeminiClient:
    settings = get_settings()
    return GeminiClient(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        backup_model=settings.gemini_backup_model,
    )
