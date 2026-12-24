"""Shapes of the JSON the LLM returns.

Every field is required, as Gemini's docs advise. "" or [] means "not given".
"""

from pydantic import BaseModel, Field


class Project(BaseModel):
    name: str
    description: str = Field(description="What it does and what the candidate did.")
    tech_stack: list[str]


class Experience(BaseModel):
    company: str
    role: str
    duration: str = Field(description='As written, for example "Jun 2025 - Aug 2025".')
    highlights: list[str] = Field(description="One item per task or achievement.")


class Education(BaseModel):
    institution: str
    degree: str
    duration: str
    score: str = Field(description="CGPA or percentage, as written.")


class ParsedResume(BaseModel):
    skills: list[str] = Field(description="One skill per item, without duplicates.")
    projects: list[Project]
    experience: list[Experience] = Field(description="Jobs and internships.")
    education: list[Education]
