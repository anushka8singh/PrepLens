"""Find the tech stack of a repo with plain code: no LLM, so nothing is made up."""

import json
import re
import tomllib
from collections.abc import Iterator, Sequence
from pathlib import PurePosixPath
from typing import Any

from app.ingest.repo import RepoFile

MAX_ITEMS = 30

_LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
    ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".mts": "TypeScript", ".cts": "TypeScript",
}  # fmt: skip

# Only what is worth a question. Most packages of a project are small helpers.
_PACKAGES = {
    # Python
    "fastapi": "FastAPI", "django": "Django", "djangorestframework": "Django REST Framework",
    "flask": "Flask", "starlette": "Starlette", "streamlit": "Streamlit", "gradio": "Gradio",
    "sqlalchemy": "SQLAlchemy", "sqlmodel": "SQLModel", "alembic": "Alembic",
    "pydantic": "Pydantic", "celery": "Celery", "pytest": "pytest", "pandas": "pandas",
    "numpy": "NumPy", "scikit-learn": "scikit-learn", "torch": "PyTorch",
    "tensorflow": "TensorFlow", "keras": "Keras", "transformers": "Hugging Face Transformers",
    "opencv-python": "OpenCV", "langchain": "LangChain", "langgraph": "LangGraph",
    "psycopg": "PostgreSQL", "psycopg2": "PostgreSQL", "psycopg2-binary": "PostgreSQL",
    "asyncpg": "PostgreSQL", "pg8000": "PostgreSQL", "pgvector": "pgvector",
    "pymongo": "MongoDB", "motor": "MongoDB", "pymysql": "MySQL", "mysqlclient": "MySQL",
    "boto3": "AWS SDK", "google-genai": "Gemini API", "google-generativeai": "Gemini API",
    "anthropic": "Claude API", "scrapy": "Scrapy", "selenium": "Selenium",
    "beautifulsoup4": "Beautiful Soup",
    # JavaScript and TypeScript
    "react": "React", "react-native": "React Native", "next": "Next.js", "vue": "Vue",
    "nuxt": "Nuxt", "svelte": "Svelte", "@angular/core": "Angular", "expo": "Expo",
    "express": "Express", "@nestjs/core": "NestJS", "fastify": "Fastify", "koa": "Koa",
    "hono": "Hono", "vite": "Vite", "webpack": "webpack", "tailwindcss": "Tailwind CSS",
    "@mui/material": "Material UI", "bootstrap": "Bootstrap", "redux": "Redux",
    "@reduxjs/toolkit": "Redux Toolkit", "zustand": "Zustand",
    "@tanstack/react-query": "TanStack Query", "react-router": "React Router",
    "react-router-dom": "React Router", "@apollo/client": "Apollo GraphQL",
    "graphql": "GraphQL", "@trpc/server": "tRPC", "zod": "Zod", "prisma": "Prisma",
    "@prisma/client": "Prisma", "drizzle-orm": "Drizzle ORM", "typeorm": "TypeORM",
    "sequelize": "Sequelize", "mongoose": "Mongoose", "mongodb": "MongoDB",
    "pg": "PostgreSQL", "mysql2": "MySQL", "socket.io": "Socket.IO",
    "firebase": "Firebase", "firebase-admin": "Firebase", "jest": "Jest", "vitest": "Vitest",
    "cypress": "Cypress", "@playwright/test": "Playwright", "electron": "Electron",
    "three": "Three.js", "d3": "D3", "@anthropic-ai/sdk": "Claude API",
    "@google/genai": "Gemini API",
    # Both
    "@supabase/supabase-js": "Supabase", "supabase": "Supabase", "redis": "Redis",
    "ioredis": "Redis", "openai": "OpenAI API", "stripe": "Stripe", "playwright": "Playwright",
    "jsonwebtoken": "JWT", "pyjwt": "JWT", "python-jose": "JWT",
}  # fmt: skip

# Signs that are a file or folder and not a package.
_PLACES = (
    (re.compile(r"(?:.*/)?(?:dockerfile[^/]*|(?:docker-)?compose[^/]*\.ya?ml)"), "Docker"),
    (re.compile(r"\.github/workflows/.+"), "GitHub Actions"),
    (re.compile(r"(?:.*/)?(?:k8s|kubernetes|helm)/.+"), "Kubernetes"),
    (re.compile(r".+\.tf"), "Terraform"),
    (re.compile(r"(?:.*/)?supabase/.+"), "Supabase"),
    (re.compile(r"(?:.*/)?prisma/schema\.prisma"), "Prisma"),
)


def find_tech_stack(paths: Sequence[str], manifests: Sequence[RepoFile]) -> list[str]:
    """Languages first, then packages in the order of the files, then tools."""
    suffixes = [PurePosixPath(path.lower()).suffix for path in paths]
    languages = {_LANGUAGES[s] for s in suffixes if s in _LANGUAGES}
    found = sorted(
        languages, key=lambda name: -sum(_LANGUAGES.get(s) == name for s in suffixes)
    )
    for manifest in manifests:
        found += [
            _PACKAGES[name] for name in _package_names(manifest) if name in _PACKAGES
        ]
    found += [
        name
        for pattern, name in _PLACES
        if any(pattern.fullmatch(path.lower()) for path in paths)
    ]
    return list(dict.fromkeys(found))[:MAX_ITEMS]


def _package_names(manifest: RepoFile) -> Iterator[str]:
    name = PurePosixPath(manifest.path.lower()).name
    try:
        if name == "package.json":
            data = json.loads(manifest.text)
            for part in ("dependencies", "devDependencies"):
                yield from _keys(data, part)
        elif name == "pyproject.toml":
            yield from _from_pyproject(tomllib.loads(manifest.text))
        else:
            yield from _from_requirements(manifest.text.splitlines())
    except (ValueError, RecursionError):
        return  # a broken file: the user can still add what is missing


def _from_pyproject(data: dict[str, Any]) -> Iterator[str]:
    project = data.get("project")
    if isinstance(project, dict):
        yield from _from_requirements(project.get("dependencies"))
        for name in _keys(project, "optional-dependencies"):
            yield from _from_requirements(project["optional-dependencies"][name])
    for name in _keys(data, "dependency-groups"):
        yield from _from_requirements(data["dependency-groups"][name])

    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    yield from _clean(_keys(poetry, "dependencies"))
    yield from _clean(_keys(poetry, "dev-dependencies"))
    for name in _keys(poetry, "group"):
        yield from _clean(_keys(poetry["group"][name], "dependencies"))


def _from_requirements(lines: Any) -> Iterator[str]:
    """"FastAPI[standard]>=0.1 ; python_version > '3'" is "fastapi"."""
    if isinstance(lines, list):
        matches = (re.match(r"\s*([\w.-]+)", line) for line in lines if isinstance(line, str))
        yield from _clean(match[1] for match in matches if match)


def _clean(names: Iterator[str]) -> Iterator[str]:
    # Python treats "Scikit_Learn" and "scikit-learn" as the same package.
    return (re.sub(r"[-_.]+", "-", name).lower() for name in names)


def _keys(data: Any, part: str) -> Iterator[str]:
    """A repo can hold anything, so nothing here trusts the shape of a file."""
    inner = data.get(part) if isinstance(data, dict) else None
    return iter(inner if isinstance(inner, dict) else ())
