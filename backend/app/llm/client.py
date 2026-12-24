"""The only place in the app that generates text with an LLM."""

import logging
import random
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Protocol, TypeVar

from google import genai
from google.genai import types

# The SDK has no public module for the Interactions API errors yet, so
# google-genai is pinned in requirements.txt. Check this import when upgrading.
from google.genai._interactions import APIConnectionError, APIError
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
TIMEOUT_MS = 120_000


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
        sleep: Callable[[float], None] = time.sleep,
        client_args: dict | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set. Add it to .env.")
        if not model:
            raise LLMConfigError("GEMINI_MODEL is not set. Add it to .env.")
        self._model = model
        self._sleep = sleep
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS,
                # One attempt: the SDK's own retries would multiply ours.
                retry_options=types.HttpRetryOptions(attempts=1),
                client_args=client_args,
            ),
        )

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        # Both budgets cover the whole call, so it sends at most 4 requests.
        transient_retries = 0
        invalid_retries = 0
        while True:
            try:
                text = self._request(prompt, schema, purpose)
                return parse_output(text, schema)
            except (LLMLimitError, LLMUnavailableError) as error:
                if transient_retries == MAX_TRANSIENT_RETRIES:
                    raise
                delay = BASE_DELAY_SECONDS * 2**transient_retries
                transient_retries += 1
                self._log_retry(purpose, error)
                self._sleep(delay + random.uniform(0, delay / 2))
            except LLMInvalidOutputError as error:
                if invalid_retries == MAX_INVALID_OUTPUT_RETRIES:
                    raise
                invalid_retries += 1
                self._log_retry(purpose, error)

    def _request(self, prompt: str, schema: type[BaseModel], purpose: str) -> str:
        try:
            interaction = self._client.interactions.create(
                model=self._model,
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

        usage = interaction.usage
        logger.info(
            "LLM call purpose=%s model=%s status=%s tokens=%s",
            purpose,
            self._model,
            interaction.status,
            usage.total_tokens if usage else None,
        )
        if interaction.status != "completed":
            raise LLMInvalidOutputError(
                f"The model did not finish its answer (status: {interaction.status})."
            )
        return interaction.output_text or ""

    @staticmethod
    def _log_retry(purpose: str, error: LLMError) -> None:
        logger.warning("LLM retry purpose=%s reason=%s", purpose, type(error).__name__)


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
            f"Gemini model not found ({detail}). Check GEMINI_MODEL in .env."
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


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    return GeminiClient(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
    )
