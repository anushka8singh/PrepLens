from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from app.llm.schemas import Education, Experience, ParsedResume, Project
from app.models import ResumeStatus

# The corrections go into LLM prompts, so they cannot be endless.
MAX_PARSED_CHARS = 20_000


class ResumeStarted(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: ResumeStatus


class ResumeListItem(ResumeStarted):
    """For choosing a saved resume. Nothing from inside the resume."""

    file_name: str
    created_at: datetime


class ResumeResponse(ResumeStarted):
    file_name: str
    created_at: datetime
    parsed: ParsedResume | None
    error: str | None


class ResumeUpdate(BaseModel):
    """Send only the parts that change. Each part replaces the old one."""

    model_config = ConfigDict(extra="forbid")

    skills: list[str] | None = None
    projects: list[Project] | None = None
    experience: list[Experience] | None = None
    education: list[Education] | None = None

    @model_validator(mode="after")
    def check_text(self) -> Self:
        text = self.model_dump_json()
        if len(text) > MAX_PARSED_CHARS:
            raise ValueError("The resume details are too long.")
        if "\\u0000" in text:
            raise ValueError("The text has a character that cannot be saved.")
        return self
