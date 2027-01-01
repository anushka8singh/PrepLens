"""Ask Gemini only once for the same thing. Replies are kept in files."""

import json
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.llm.client import LLMClient
from app.retrieval.embeddings import GeminiEmbedder
from evals.files import write

T = TypeVar("T", bound=BaseModel)


class CachedLLM:
    """An LLMClient for one piece of work, such as the questions of one resume."""

    def __init__(self, llm: LLMClient, model: str, folder: Path) -> None:
        self._llm = llm
        self._model = model
        self._folder = folder
        self._seen: Counter[str] = Counter()
        self._used: list[Path] = []
        # The templates of all prompts, in the order of their first use.
        self.prompts: list[str] = []
        self.new_calls = 0

    def generate_json(self, prompt: str, schema: type[T], purpose: str) -> T:
        version = getattr(prompt, "version", "unknown")
        if version not in self.prompts:
            self.prompts.append(version)
        key = _key(self._model, prompt, json.dumps(schema.model_json_schema()))
        # The app sometimes sends the same prompt again to get a better reply.
        # That second call must not get the first reply back.
        self._seen[key] += 1
        path = self._folder / f"{key}-{self._seen[key]}.json"
        self._used.append(path)
        if path.exists():
            reply = json.loads(path.read_text(encoding="utf-8"))["reply"]
            return schema.model_validate(reply)

        result = self._llm.generate_json(prompt, schema, purpose)
        self.new_calls += 1
        write(
            path,
            {
                "purpose": purpose,
                "model": self._model,
                "prompt": version,
                "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "reply": result.model_dump(mode="json"),
            },
        )
        return result

    def forget(self) -> None:
        """Delete the replies of this work, so the next run asks again."""
        for path in self._used:
            path.unlink(missing_ok=True)


class CachedEmbedder(GeminiEmbedder):
    """Keeps every vector, so a large repo can be finished on another day."""

    def __init__(self, api_key: str, model: str, folder: Path) -> None:
        super().__init__(api_key, model)
        self._folder = folder

    def _embed(self, texts: Sequence[str], purpose: str) -> list[list[float]]:
        # Here the texts are exactly what Gemini gets, so a change of their
        # format also makes new vectors.
        paths = [self._folder / f"{_key(self._model, text)}.json" for text in texts]
        missing = {p: t for p, t in zip(paths, texts, strict=True) if not p.exists()}
        if missing:
            vectors = super()._embed(list(missing.values()), purpose)
            for path, vector in zip(missing, vectors, strict=True):
                write(path, vector)
        return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def _key(*parts: str) -> str:
    return sha256(json.dumps(parts).encode()).hexdigest()[:32]
