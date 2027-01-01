from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from app.models import RepoStatus

# The corrections go into LLM prompts, so they cannot be endless.
MAX_SUMMARY_CHARS = 5_000


class RepoSummary(BaseModel):
    """What the user can correct. Stored as JSON in repos.summary."""

    description: str
    tech_stack: list[str]


class RepoCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str


class RepoStarted(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: RepoStatus


class RepoListItem(RepoStarted):
    """For choosing a saved project. Nothing from inside the code."""

    owner: str
    name: str
    created_at: datetime


class RepoResponse(RepoStarted):
    url: str
    owner: str
    name: str
    commit_sha: str
    created_at: datetime
    # Progress of the longest step, "embedding". Both are 0 before that.
    chunks_done: int
    chunks_total: int
    summary: RepoSummary | None
    error: str | None


class RepoUpdate(BaseModel):
    """Send only the parts that change. Each part replaces the old one."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    tech_stack: list[str] | None = None

    @model_validator(mode="after")
    def check_text(self) -> Self:
        text = self.model_dump_json()
        if len(text) > MAX_SUMMARY_CHARS:
            raise ValueError("The project details are too long.")
        if "\\u0000" in text:
            raise ValueError("The text has a character that cannot be saved.")
        return self
