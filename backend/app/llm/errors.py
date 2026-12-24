"""Errors raised by the LLM module.

Messages never contain prompt text, model output or keys, so they are safe to log.
"""


class LLMError(Exception):
    """Base class for every LLM failure."""


class LLMConfigError(LLMError):
    """The API key or model name is missing or was not accepted."""


class LLMLimitError(LLMError):
    """The provider's rate limit or quota is reached, even after retries."""


class LLMUnavailableError(LLMError):
    """The provider is down or unreachable, even after retries."""


class LLMRequestError(LLMError):
    """The provider rejected this request, so sending it again will not help."""


class LLMInvalidOutputError(LLMError):
    """The model did not return JSON that matches the schema, even after a retry."""
