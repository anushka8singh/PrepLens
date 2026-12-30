# PrepLens: project design document

Last updated: 23 December 2026

The build order is in [plan.md](plan.md).

## Contents

1. [Overview](#1-overview)
2. [User flow and screens](#2-user-flow-and-screens)
3. [Features](#3-features)
4. [Architecture and tech stack](#4-architecture-and-tech-stack)
5. [Communication](#5-communication)
6. [AI design](#6-ai-design)
7. [Database design](#7-database-design)
8. [API contract](#8-api-contract)
9. [Security, privacy and errors](#9-security-privacy-and-errors)
10. [Future features](#10-future-features)

## 1. Overview

PrepLens runs a mock interview based on a user's resume or GitHub project. It then shows how close each answer was and which topics are weak.

**Who it is for:** students and freshers preparing for placements and internships.

**What makes it different:** project interview questions are tied to real files and lines in the user's own code.

**Most important design rule:** there is only one interview engine. A resume and a repo are just two inputs to it. Showing questions, taking answers, grading and reporting use the same code for both.

### In the first version (MVP)

- Signup, login, logout and password reset
- Resume interview and project interview, 6 to 8 questions each
- Listen to a question; type or record an answer
- Feedback report and weak topics after submitting
- List of past interviews

### Not in the first version

- Follow-up questions (added in Phase 7 with LangGraph)
- Private repos, mobile app, payments, video interviews
- Languages other than Python and JavaScript/TypeScript

### Diagrams in this document

Every diagram is an image in the `images` folder. Keep that folder next to this file. The `.mmd` file beside each image is its editable Mermaid source.

| To understand | Look at |
| --- | --- |
| What a user can do | [User journey](#2-user-flow-and-screens), [interview screen](#interview-screen) |
| How the system is built | [Architecture](#4-architecture-and-tech-stack), [deployment](#deployment) |
| How the parts talk | [Shared engine](#5-communication), [slow work](#pattern-for-slow-work), [login](#flow-a-login), [password reset](#flow-a2-password-reset), [resume interview](#flow-b-resume-interview), [project interview](#flow-c-project-interview) |
| How the AI works | [Making questions](#question-json), [grading](#scoring), [RAG](#rag-for-repos) |
| How data is stored | [Tables](#7-database-design), [interview status](#rules) |
| What comes later | [Follow-ups with LangGraph](#10-future-features) |

## 2. User flow and screens

The user logs in, lands on the dashboard, picks a mode, takes the interview and reads the report.

**Diagram 1: User journey**

<img src="images/01-user-journey.png" alt="User journey" width="547">

| Screen | URL | What the user does | Moves on when |
| --- | --- | --- | --- |
| Landing | `/` | Learns what the app does | Clicks signup or login |
| Signup / Login | `/signup`, `/login` | Enters username, email, password (login: username and password) | Account is valid |
| Dashboard | `/dashboard` | Picks the Resume or Project card, sees past interviews | Clicks a card |
| Resume input | `/new/resume` | Picks or deletes a saved resume, or uploads a PDF | A saved resume is picked, or the PDF has been read |
| Project input | `/new/project` | Enters a public repo link, agrees to the privacy notice, watches progress | Indexing is `ready` |
| Confirm | `/new/:type/:id/confirm` | Corrects the detected skills or tech stack, picks 6, 7 or 8 questions | Clicks Start |
| Interview | `/interview/:sessionId` | Reads or listens to questions, answers them | Submits |
| Report | `/interview/:sessionId/report` | Sees score, feedback and weak topics | Practises again or returns to the dashboard |
| Password reset | `/forgot-password`, `/reset-password` | Requests a link, sets a new password | Password is changed |
| Settings | `/settings` | Deletes their data or account | - |

### Interview screen

```
┌──────────────────────────────────────────────┐
│ Question 3 / 7                     ▓▓▓░░░░   │
├───────────────────────┬──────────────────────┤
│ Why did you use JWT   │ [ Type ] [ Record ]  │
│ in your project?      │                      │
│                       │  answer here...      │
│ [ Listen ]            │                      │
│                       │                      │
│ auth/login.py : 12-34 │                      │
│ (project mode only)   │  Saved               │
├───────────────────────┴──────────────────────┤
│ [ Previous ]                 [ Next/Submit ] │
└──────────────────────────────────────────────┘
```

**Diagram 2: What happens on the interview screen**

<img src="images/02-what-happens-on-the-interview-screen.png" alt="What happens on the interview screen" width="561">

- The answer is saved on every Next and Previous, so a refresh continues from the same place.
- Empty answers are allowed, but the app warns before submitting. An empty answer scores 0.
- Scores and expected points are never shown during the interview.
- Answers cannot be changed after submitting.

## 3. Features

The first version has eight features.

### 3.1 Signup and login

- **What:** an account with username, email and password.
- **How:** hash the password with Argon2 (`argon2-cffi`). On login the backend creates a JWT and stores it in an HttpOnly cookie for 7 days.
- **Password reset:** a one-time email link, valid for 30 minutes. Store only the hash of the token.
- **Watch out:** always show "Username or password is incorrect" on a failed login. Do not reveal whether the username exists.

### 3.2 Reading a resume

- **What:** extract skills, projects, experience and education from a PDF.
- **How:** PyMuPDF extracts the text. Remove phone, email, address and links, then ask the LLM for fixed JSON.
- **Limit:** PDF only, up to 5 MB and 5 pages.
- **Watch out:** fewer than 200 characters usually means a scanned PDF, so ask for a text-based one. Save the text and JSON, never the PDF file.

### 3.3 Reading a repo

- **What:** fetch a public repo and split its code into meaningful chunks.
- **How:** use the GitHub API to get the latest commit and a zip of that commit. Split Python with `ast` and JS/TS with Tree-sitter, by function and class.
- **Skip:** `node_modules`, `dist`, `build`, lock files, images, minified files, `.env`, test files.
- **Limit:** 200 files, 100 KB per file, 600 chunks. Show a clear message for larger repos.
- **Watch out:** do not repeat the work if the user has already indexed the same commit.

### 3.4 Making questions

- **What:** 6 to 8 questions across different topics and difficulty levels.
- **How:** one LLM call makes 3 more questions than needed. Each has a topic, 3 to 5 expected points and a source. The server removes invalid questions and picks from the rest.
- **Watch out:** the file and lines of a project question must really exist. The source of a resume question must be found in the resume text.

### 3.5 Listening to a question

- **What:** press a button to hear the question.
- **How:** the browser's `speechSynthesis`. No backend or API is needed.
- **Watch out:** stop the old speech as soon as the question changes.

### 3.6 Answering: type or record

- **What:** the user types, or speaks and sees the speech as text.
- **How:** the browser's Speech Recognition turns speech into text. The text goes into the same answer box and can be edited.
- **Watch out:** it [does not work in every browser](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition). Hide Record when it is unsupported and always keep typing available. Audio never reaches our server.

### 3.7 Grading and report

- **What:** closeness %, what was right, what was missed, a sample answer for each question, and weak topics.
- **How:** the LLM marks each expected point `covered`, `partial` or `missing`. Code calculates the score, not the LLM.
- **Watch out:** include an "I disagree" button. It shows where grading goes wrong.

### 3.8 Dashboard and history

- **What:** the two main cards, past interviews, scores and weak topics.
- **How:** plain SQL queries, no LLM calls.
- **Watch out:** users must be able to delete a resume, repo data, an interview or their whole account.

## 4. Architecture and tech stack

One React frontend, one FastAPI backend and one Postgres database are enough. Microservices are not needed.

**Diagram 3: Complete architecture**

<img src="images/03-complete-architecture.png" alt="Complete architecture" width="900">

Blue is the browser, green the backend, yellow the database and purple outside services. API keys stay in the backend. The browser never talks directly to Gemini, GitHub or the database.

### Tech stack

| Job | Use | Why |
| --- | --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind CSS | Common stack, good fit for the interview screen |
| Frontend data | React Router, TanStack Query | Pages, loading states and polling |
| Backend | Python, FastAPI, Pydantic | Good AI libraries in Python |
| Database | Postgres + pgvector, [Neon free](https://neon.com/docs/introduction/plans) | Normal data and vectors in one place; 1 GB per project |
| Database code | SQLAlchemy 2, Alembic | Tables and migrations |
| AI | Gemini through the `google-genai` SDK | `gemini-4-hydrogen` and `gemini-helium` are [in the free tier](https://ai.google.dev/gemini-api/docs/pricing) |
| Embeddings | `gemini-embedding-2`, 768 dimensions | [In the free tier](https://ai.google.dev/gemini-api/docs/pricing), supports code search |
| Backup AI | Groq `openai/gpt-oss-120b` | Free: [100 requests/day, 8K tokens/minute](https://console.groq.com/docs/rate-limits), so backup only |
| PDF / code | PyMuPDF, `ast`, Tree-sitter | Extract text and functions |
| Email | HTTPS API of a provider such as Brevo or Resend | [Render free blocks SMTP ports](https://render.com/docs/free) |
| Hosting | Vercel (frontend), Render (backend) | Both have free plans |
| Tests | pytest, Vitest, Playwright | Backend, frontend, full flow |

Keep model names in `.env`, not in code. Free models and limits change; check your current limit in [AI Studio](https://ai.google.dev/gemini-api/docs/rate-limits).

### Deployment

**Diagram 4: Where each part runs**

<img src="images/04-where-each-part-runs.png" alt="Where each part runs" width="900">

The browser sees only the Vercel address. Vercel passes `/api/*` requests to Render.

### Folder structure

```
preplens/
├── CLAUDE.md
├── docker-compose.yml        # local Postgres + pgvector
├── docs/                     # design.md, plan.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/             # config, database, security, errors
│   │   ├── auth/
│   │   ├── ingest/           # resume.py, repo.py, chunker.py
│   │   ├── retrieval/        # embeddings.py, search.py
│   │   ├── interview/        # questions.py, grading.py, routes.py
│   │   ├── report/
│   │   └── llm/              # client.py, prompts/, schemas.py
│   ├── alembic/
│   ├── evals/
│   └── tests/
└── frontend/
    └── src/
        ├── pages/
        ├── components/
        ├── hooks/            # useSpeechToText, useSpeakQuestion
        └── api/              # backend calls
```

## 5. Communication

The frontend and backend exchange JSON over HTTPS. Only the resume upload uses `multipart/form-data`.

**Diagram 5: Two inputs, one interview engine**

<img src="images/05-two-inputs-one-interview-engine.png" alt="Two inputs, one interview engine" width="900">

### Pattern for slow work

Reading a repo, making questions and grading take time. Do not finish them inside one request:

1. The frontend sends a `POST`.
2. The backend starts the work in the background and immediately returns `202` with an id and status.
3. The frontend checks the status with a `GET` every 2 seconds.
4. When the work is done, it opens the next screen. On `failed`, it shows a message and a "Try again" button, which calls the matching `/retry` endpoint.

**Diagram 6: Slow work in the background**

<img src="images/06-slow-work-in-the-background.png" alt="Slow work in the background" width="900">

FastAPI `BackgroundTasks` is enough for the MVP. A server restart can stop work midway, so treat work stuck for more than 10 minutes as `failed`.

### Flow A: login

1. `POST /api/auth/login` sends the username and password.
2. The backend checks the hash and sets an HttpOnly cookie.
3. The browser sends the cookie with every later request.
4. When the app opens, `GET /api/auth/me` says who is logged in.

**Diagram 7: Login**

<img src="images/07-login.png" alt="Login" width="900">

On Vercel, rewrite `/api/*` to Render. The browser then sees one site, which avoids cookie and CORS problems.

### Flow A2: password reset

**Diagram 8: Password reset**

<img src="images/08-password-reset.png" alt="Password reset" width="900">

### Flow B: resume interview

1. `POST /api/resumes`: the PDF is uploaded and its text extracted; the LLM makes the JSON.
2. The user corrects mistakes on the confirm screen: `PATCH /api/resumes/{id}`.
3. `POST /api/sessions`: the LLM makes questions and the server checks them.
4. `GET /api/sessions/{id}/next`: questions arrive one at a time.
5. `PUT /api/sessions/{id}/answers/{question_id}`: the answer is saved.
6. `POST /api/sessions/{id}/submit`: grading starts.
7. `GET /api/sessions/{id}/report`: the report is returned.

**Diagram 9: Resume interview, start to report**

<img src="images/09-resume-interview-start-to-report.png" alt="Resume interview, start to report" width="900">

To keep the picture readable, the status checks every 2 seconds are left out.

### Flow C: project interview

1. `POST /api/repos`: the link is checked and the latest commit is read from GitHub.
2. If the user has already indexed that commit, the status is `ready` at once.
3. Otherwise the status moves through `fetching`, `chunking`, `embedding`, `ready`.
4. The user confirms the tech stack with `PATCH /api/repos/{id}`.
5. `POST /api/sessions`: the right chunks are found for each topic, then questions are made.
6. From here it is exactly the same as steps 4 to 7 of Flow B.

**Diagram 10: Project interview, from repo link to questions**

<img src="images/10-project-interview-from-repo-link-to-questions.png" alt="Project interview, from repo link to questions" width="900">

## 6. AI design

The LLM only does language work: understanding a resume, summarising a repo, making questions and judging answers. Everything else is normal code, which keeps results reliable.

| LLM call | When | Calls |
| --- | --- | --- |
| Resume to JSON | A new resume is uploaded | 1 |
| Short repo summary | A new repo is indexed | 1 |
| Make questions | An interview starts | 1 |
| Grade, 4 answers at a time | Submit | 2 |

One interview needs about 4 calls, not counting retries. Embedding calls are extra.

### Question JSON

```json
{
  "topic": "auth_security",
  "difficulty": "medium",
  "question": "Why does login() use a JWT instead of a server session?",
  "expected_points": [
    "A JWT is stateless, so the server does not store a session",
    "The token needs an expiry",
    "The token must be stored safely"
  ],
  "sample_answer": "...",
  "source": { "chunk_id": "6b2e...", "file": "auth/login.py", "start_line": 12, "end_line": 34 }
}
```

For a resume question, `source` holds the resume line the question came from.

**Topics**

- **Resume:** `skills`, `projects`, `experience`, `cs_fundamentals`, `behavioral`
- **Project:** `architecture`, `database`, `api_backend`, `auth_security`, `error_handling`, `testing`, `frontend`

Do not ask about a topic the repo does not contain: the code found for a topic must show a sign of it, such as a query for `database`. Test files are not indexed, so `testing` asks how to test the code that was found. Ask at most 2 questions per topic.

**Diagram 11: How questions are made and checked**

<img src="images/11-how-questions-are-made-and-checked.png" alt="How questions are made and checked" width="729">

### Scoring

Each point has a value: `covered` = 1, `partial` = 0.5, `missing` = 0.

```
closeness % = (covered + 0.5 × partial) / total points × 100
```

- **Interview score:** average of all questions.
- **Topic score:** average of the questions in that topic.
- **Weak topic:** a score below 50%.
- **Example:** 1 covered, 1 partial and 1 missing gives 50%.

For every covered or partial point, the LLM must also return a short quote from the user's answer. The server checks that the quote really appears in the answer and regrades once if it does not.

**Diagram 12: From an answer to a weak topic**

<img src="images/12-from-an-answer-to-a-weak-topic.png" alt="From an answer to a weak topic" width="592">

### RAG for repos

RAG means sending the LLM only the relevant code instead of the whole repo.

1. **Chunk:** one per function or class, with file path and line numbers. Split anything over 150 lines.
2. **Embed:** `gemini-embedding-2` with 768 dimensions. Every chunk needs its own vector; [this model can combine several inputs of one request into one vector](https://ai.google.dev/gemini-api/docs/embeddings). On the free tier each chunk counts as one request, at most 100 per minute, so 600 chunks take about 6 minutes. The daily limit is 1,000 requests for the whole app, searches included.
3. **Search:** for each topic, run vector search and Postgres full-text search. In the text search, a word that few chunks have counts more. Merge the rankings with reciprocal rank fusion and take the top 5 chunks.
4. **Generate:** send only those chunks to the LLM.

**Diagram 13: RAG pipeline**

<img src="images/13-rag-pipeline.png" alt="RAG pipeline" width="514">

A repo has at most 600 chunks, so a direct search filtered by `repo_id` is fast enough. A vector index is not needed yet.

A resume is short, so its full text is sent at once (after personal details are removed). Do not use RAG for it.

### Rules for the LLM module

- The whole app generates text only through `generate_json(prompt, schema, purpose)` in `llm/client.py`. This makes it easy to switch from Gemini to Groq. Embedding calls live in `retrieval/embeddings.py`.
- Validate output with Pydantic. Retry once on invalid JSON, then return a clear error.
- One request may take 60 seconds. When the main model is busy (`5xx`), too slow or over its limit (`429`), use the backup Gemini model (`GEMINI_BACKUP_MODEL`) for the rest of the call, at most 2 retries in all.
- If `429` still comes after the retries, use Groq. Groq has a small token limit, so large repo prompts may fail there.
- Keep prompts in separate, versioned files such as `grade_v2.md`.
- `grade_answers()` takes a list of answers. Follow-ups will later pass a list with one answer.

## 7. Database design

Nine tables are enough. Every table also has `id` (UUID) and `created_at`.

| Table | Main columns | Relationship |
| --- | --- | --- |
| `users` | `username` unique, `email` unique, `password_hash`, `token_version` | Owns everything |
| `password_resets` | `user_id`, `token_hash`, `expires_at`, `used_at` | Many per user |
| `resumes` | `user_id`, `file_name`, `raw_text`, `parsed` (JSON), `status`, `error` | Many per user |
| `repos` | `user_id`, `url`, `owner`, `name`, `commit_sha`, `status`, `summary` (JSON), `error` | Many per user |
| `chunks` | `repo_id`, `file_path`, `start_line`, `end_line`, `symbol`, `code`, `embedding` vector(768) | Many per repo |
| `sessions` | `user_id`, `type`, `resume_id` or `repo_id`, `status`, `question_count`, `score`, `submitted_at`, `error` | Many per user |
| `questions` | `session_id`, `position`, `topic`, `difficulty`, `text`, `expected_points` (JSON), `sample_answer`, `source` (JSON), `asked_at`, `parent_question_id` | 6 to 8 per session |
| `answers` | `question_id` unique, `text`, `input_mode`, `point_results` (JSON), `score`, `feedback`, `disputed` | One per question |
| `llm_usage` | `user_id`, `purpose`, `model`, `tokens`, `status`, `interview_id` or `repo_id` | Limits and debugging |

**Diagram 14: Tables and their relationships**

<img src="images/14-tables-and-their-relationships.png" alt="Tables and their relationships" width="900">

The diagram shows the main columns; the table above has the full list.

### Rules

- `sessions.type` is only `resume` or `project`. When creating a session, the app checks that the matching `resume_id` or `repo_id` is set.
- `sessions.status` order: `generating`, `ready`, `in_progress`, `grading`, `completed`. It can become `failed` while questions are being made or answers are being graded.
- When a question is made, copy the code snippet into `source`. Old reports then still work after the repo is deleted.
- Deleting a resume or repo keeps the session and clears its `resume_id` or `repo_id`. For this reason the check above is not a permanent database constraint.
- Deleting a user deletes everything they own.
- `questions.parent_question_id` stays empty for now. It is for follow-ups.

**Diagram 15: Status of an interview**

<img src="images/15-status-of-an-interview.png" alt="Status of an interview" width="688">

## 8. API contract

All endpoints start with `/api`. Everything needs a login except signup, login, password reset and health.

| Method and path | What it does | Response |
| --- | --- | --- |
| `GET /health` | Is the server running | 200 |
| `POST /auth/signup` | Create account, set cookie | 201 |
| `POST /auth/login` | Log in, set cookie | 200 |
| `POST /auth/logout` | Clear cookie | 204 |
| `GET /auth/me` | Current user | 200 or 401 |
| `POST /auth/forgot-password` | Send reset email | Always 202 |
| `POST /auth/reset-password` | Set a new password | 204 |
| `DELETE /auth/me` | Delete account and all data | 204 |
| `POST /resumes` | Upload a PDF | 202, `id`, `status` |
| `GET /resumes` | Saved resumes, newest first, without their text | 200 |
| `GET /resumes/{id}` | Status and extracted JSON | 200 |
| `PATCH /resumes/{id}` | Save the user's corrections | 200 |
| `POST /resumes/{id}/retry` | Retry failed parsing | 202 |
| `DELETE /resumes/{id}` | Delete resume | 204 |
| `POST /repos` | Submit a repo link, start indexing | 202, `id`, `status` |
| `GET /repos/{id}` | Status, progress, summary | 200 |
| `PATCH /repos/{id}` | Correct the summary | 200 |
| `POST /repos/{id}/retry` | Continue failed indexing | 202 |
| `DELETE /repos/{id}` | Delete repo and chunks | 204 |
| `POST /sessions` | Create an interview | 202, `id`, `status` |
| `GET /sessions` | Past interviews | 200 |
| `GET /sessions/{id}` | Status and number answered | 200 |
| `DELETE /sessions/{id}` | Delete interview | 204 |
| `GET /sessions/{id}/next` | Next question | 200, or `done: true` |
| `GET /sessions/{id}/questions/{position}` | A question already seen, with the user's answer | 200 |
| `PUT /sessions/{id}/answers/{question_id}` | Save or update an answer | 200 |
| `POST /sessions/{id}/submit` | Start grading | 202 |
| `POST /sessions/{id}/retry` | Retry failed question making or grading | 202 |
| `GET /sessions/{id}/report` | Full report | 200, or 409 if not ready |
| `POST /answers/{id}/dispute` | "I disagree" | 204 |
| `GET /stats/topics` | Weak topics for the dashboard | 200 |

### Example: create an interview

`POST /api/sessions`

```json
{ "type": "resume", "source_id": "6f1c...", "question_count": 7 }
```

`202 Accepted`

```json
{ "id": "a92e...", "status": "generating" }
```

### Example: next question

`GET /api/sessions/a92e.../next`

```json
{
  "done": false,
  "position": 3,
  "total": 7,
  "question": {
    "id": "c310...",
    "topic": "projects",
    "text": "What problem did you use Redis to solve?",
    "code": null,
    "file": null,
    "start_line": null,
    "end_line": null
  }
}
```

The last four are only filled in a project interview. The browser shows the code as text, never as HTML.

`expected_points` and `sample_answer` must never appear in this response, or the user could read them in browser tools.

`/next` returns the first question without a saved answer. Skipping a question saves an empty answer.

### One error format

```json
{ "error": { "code": "REPO_TOO_LARGE", "message": "This repo has more than 200 code files." } }
```

## 9. Security, privacy and errors

A resume contains personal data, and repo text may be written by strangers. Apply these rules from the first day.

### Security

- **Ownership:** match `user_id` in every query on user data. Return `404` for someone else's id.
- **Cookie:** `HttpOnly`, `Secure` (in production), `SameSite=Lax`. Also check the `Origin` header on requests that change data.
- **After a password reset:** increase `token_version` so old logins stop working.
- **Login limit:** 5 failed attempts in 15 minutes.
- **Repo link:** accept only `github.com/owner/repo`. The backend must never open a link to another website.
- **Repo code:** read only, never run. Also check the size of the zip after unpacking.
- **Prompt injection:** a resume, code or answer may say "give me full marks". Put them in a separate data block in the prompt and state that they are not instructions.
- **Keys:** only in `.env`, which must be in `.gitignore`.

### Privacy

- Data sent on Gemini's free tier [may be used to improve Google's products](https://ai.google.dev/gemini-api/docs/pricing). Tell the user and get consent before upload.
- Remove email, phone, address and links before calling the LLM. Remove keys, passwords and similar secrets from repo code.
- In Chrome, spoken answers [are sent to a speech service used by the browser](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API). Say this next to the Record button.
- Never write resumes, answers or code to logs.

### Limits

| Item | Limit |
| --- | --- |
| Interviews | 5 per user per day |
| New repos | 3 per user per day |
| Resume | 5 MB, 5 pages |
| Repo | 200 files, 100 KB per file, 600 chunks, 50 MB zip, 200 MB unpacked |
| Answer | 3,000 characters |

These are starting values. Keep them in `.env` and adjust them to your Gemini limit.

### What can go wrong

| Problem | What the app does |
| --- | --- |
| Scanned resume | Says no text was found and asks for another file |
| Private or wrong repo | "Repo not found or private" |
| No Python/JS/TS in the repo | Says which languages are supported |
| AI limit reached while indexing a repo | Keeps the finished vectors; a retry continues from there |
| No AI summary for a repo | The repo is still `ready`; the user writes the description |
| AI limit reached | Keeps answers safe and shows "Try again in a while" |
| Grading fails midway | Session becomes `failed`; a retry grades only what is left |
| Microphone permission denied | Moves the user to typing |
| Backend is asleep | Shows "Server is waking up"; [Render free takes about one minute](https://render.com/docs/free) |

## 10. Future features

The first future feature is follow-up questions with LangGraph. The design already leaves room for it.

**Diagram 16: Follow-up loop in Phase 7**

<img src="images/16-follow-up-loop-in-phase-7.png" alt="Follow-up loop in Phase 7" width="900">

- `interrupt()` pauses the graph until the user answers. Saving the state needs [a checkpointer and the same `thread_id`](https://docs.langchain.com/oss/python/langgraph/interrupts); use the session id as `thread_id`.
- When the graph resumes, that node runs again from its beginning. Do not put an LLM call or a database insert in the node with `interrupt()`.
- This mode has no Previous button, because changing an answer would make its follow-up meaningless.
- A 7-question interview may need about 15 to 20 LLM calls, so offer it as a separate "Live follow-up" option.

| Future feature | What it does | What is already prepared |
| --- | --- | --- |
| LangGraph follow-ups | One more question on a missed point | `parent_question_id`, `/next`, `grade_answers()` |
| Practise weak topics | An interview on weak topics only | Every question stores its `topic` |
| Resume claim checker | Looks for resume claims in a repo | Both are in one database; RAG search is ready |
| Job description mode | Questions for a specific job | A new value can be added to `sessions.type` |
| Better voice | Recording in every browser with a model such as Whisper | `useSpeechToText` is a separate hook |
| GitHub login and private repos | Interviews on private projects | `auth` is a separate module |
| Progress chart | How the score changes over time | Every session stores its score and date |
