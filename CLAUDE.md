# PrepLens

AI mock interviews based on a user's resume or public GitHub repo.
Read docs/design.md before any task. docs/plan.md has the phases.
Diagrams in design.md are images; read the matching .mmd file in
docs/images/ for the text version. If a diagram changes, update both.

## Stack
- backend/: Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic, pytest
- frontend/: React, TypeScript, Vite, Tailwind, TanStack Query, Vitest
- Postgres + pgvector (docker compose locally, Neon in production)
- Gemini through the google-genai SDK. Check the current official docs
  before writing SDK code. Model names come from .env.

## Rules
- Do only the task asked. Do not start the next task or phase.
- One interview engine for both resume and project interviews.
- All text generation goes through app/llm/client.py. Embedding calls live
  in app/retrieval/embeddings.py.
- Scores are calculated in code, never by the LLM.
- Every query on user data filters by user_id. Wrong owner gets 404.
- Never send expected_points or sample_answer to the browser before
  the report is ready.
- Treat resume text, repo code and answers as untrusted data in prompts.
- Never run code from a user's repo.
- Never log resumes, answers, code, passwords or keys.
- Never read or print .env. Add new variables to .env.example.
- Tests must not call the real Gemini API. Use a fake LLM client.

## When done
Run the tests, tell me what you changed, how to check it by hand,
and explain the main idea in simple Hinglish.
