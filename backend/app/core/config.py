from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """App settings. Environment variables win over .env, then the defaults."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "production"] = "development"
    # SecretStr keeps the password out of logs and error messages.
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://preplens:preplens_local@127.0.0.1:5433/preplens"
    )

    # Empty means "not set": the app still starts, and the LLM client explains
    # what is missing when it is first used.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""

    resume_max_mb: int = 5
    resume_max_pages: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
