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
        "postgresql://preplens:preplens_local@127.0.0.1:5433/preplens"
    )

    # Signs the login cookies. The app does not start without it.
    jwt_secret: SecretStr = SecretStr("")
    # Websites that may change data. Separate them with commas. Port 8000 is
    # the backend's own /docs page.
    allowed_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8000,http://127.0.0.1:8000"
    )
    # For one username from one IP address, and for one username from anywhere.
    login_max_failures: int = 5
    login_max_failures_per_username: int = 30
    login_window_minutes: int = 15
    # New accounts from one IP address, and all attempts to make one.
    signups_per_ip: int = 5
    signup_tries_per_ip: int = 20
    signup_window_minutes: int = 60
    # Requested password reset emails.
    resets_per_email: int = 3
    resets_per_ip: int = 10
    reset_window_minutes: int = 60
    # Vercel sends it with every request. Only then we believe its IP header.
    proxy_secret: SecretStr = SecretStr("")

    # The address of the website, for links in emails. Never taken from a request:
    # a stranger could put their own website there.
    app_url: str = "http://localhost:5173"
    # Without these two, the app works but cannot send password reset emails.
    brevo_api_key: SecretStr = SecretStr("")
    email_from: str = ""

    # Empty means "not set": the app still starts, and the LLM client explains
    # what is missing when it is first used.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    # Empty means no backup: the main model is tried again instead.
    gemini_backup_model: str = ""
    gemini_embedding_model: str = ""

    # Takes over when the limit of Gemini is reached. Without a key there is no backup.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-120b"
    groq_tokens_per_minute: int = 8_000

    # Empty works too, but GitHub then allows only 60 requests an hour.
    github_token: SecretStr = SecretStr("")
    repo_max_files: int = 200
    repo_max_file_kb: int = 100
    repo_max_download_mb: int = 50
    repo_max_unzipped_mb: int = 200
    repo_max_chunks: int = 600

    resume_max_mb: int = 5
    resume_max_pages: int = 5
    resume_max_chars: int = 30_000
    answer_max_chars: int = 3000
    interviews_per_day: int = 5
    repos_per_day: int = 3
    resumes_per_day: int = 10
    # For the whole app. Keep them below the real quota of the models.
    ai_requests_per_day: int = 200
    embedding_requests_per_day: int = 900

    @property
    def allowed_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
