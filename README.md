# PrepLens

**AI mock interviews about your own work: your resume or your GitHub project.**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)

Most interview practice uses a fixed list of questions. PrepLens reads a student's resume or
code and asks what a real interviewer would ask about it. It then grades each answer point by
point and shows the exact words that earned credit.

![Landing page](screenshots/landing.png)

**What makes it different**

- **Questions come from real code.** Every project question points to a file and line range in
  the user's repo. The server drops questions whose source does not exist.
- **Grading needs evidence.** The AI has to quote the answer for every point it gives. The
  server checks that the quote is really there.
- **Scores are calculated in code.** The AI judges single points and never picks the score.

[Features](#features) · [How it works](#how-it-works) · [Engineering decisions](#engineering-decisions) · [Tech stack](#tech-stack) · [Testing](#testing) · [Run it locally](#run-it-locally)

## Features

The screenshots show the real app with a made-up user, resume and repo. The AI replies in them
are sample data.

### Interview on your own code

Paste the link of a public GitHub repo with Python, JavaScript or TypeScript code. PrepLens
finds the code behind topics such as database, security and error handling, and shows it next
to each question.

![A question about a function in the user's repo](screenshots/interview-project.png)

### Interview on your resume

Upload a PDF, correct what was detected, and choose 6 to 8 questions on projects, experience,
skills, CS fundamentals and behaviour.

![Checking the details found in a resume](screenshots/resume-confirm.png)

### Listen and speak

Hear the question read aloud, and answer by typing or by voice in English or Hindi. Spoken words
become text that can be edited. Recording appears only in browsers that support it.

![Answering by voice](screenshots/interview-voice.png)

### A report that shows its reasons

Each answer gets a score, the points covered and missed, feedback and a sample answer. The
highlighted words are the ones that earned credit. An "I disagree" button flags a grading that
looks wrong.

![One graded answer with highlighted evidence](screenshots/report-question.png)

### Weak topics and practice

The report scores each topic. One click starts a short interview with 4 questions on the
weakest ones.

![Report with topic scores](screenshots/report.png)

### Progress in one place

The dashboard shows past interviews and weak topics. Saved resumes and projects can be used
again, and a new interview avoids the questions of earlier ones.

![Dashboard](screenshots/dashboard.png)

### Also included

- Signup, login, and password reset by email
- Answers saved on every step, so a refresh continues where the user stopped
- Live progress while a repo is being read, and a retry that keeps finished work
- A privacy notice and consent before any upload
- Deleting a resume, project, interview or the whole account
- Layouts for desktop and mobile

<details>
<summary><b>More screenshots: upload with consent, repo progress</b></summary>

![Upload with a privacy notice](screenshots/resume-upload.png)
![Progress while a repo is being read](screenshots/repo-progress.png)

</details>

## How it works

```mermaid
flowchart TB
    pdf["Resume PDF"] --> clean["Extract text,<br/>remove contact details"]
    repo["GitHub repo"] --> chunk["Split by function and class,<br/>remove secrets"]
    chunk --> index[("Embeddings in<br/>pgvector")]
    index --> search["Hybrid search<br/>for each topic"]
    clean --> q
    search --> q
    subgraph engine["One interview engine for both"]
        q["Make questions,<br/>check their sources"] --> a["Interview:<br/>type or speak"]
        a --> g["Grade each point,<br/>check the quotes"]
        g --> r["Report and<br/>weak topics"]
    end
```

**Reading a repo.** The app downloads the latest commit as a zip and keeps the useful code
files. It splits Python with `ast` and JavaScript/TypeScript with Tree-sitter, so a piece of
code is a whole function or class where possible. Each piece gets a 768-dimension embedding.

**Finding the right code (RAG).** For each topic, the app runs a vector search and a Postgres
full-text search and merges the rankings with reciprocal rank fusion. Only the best matches go
to the AI.

**Grading.** Each question has 3 to 5 expected points, which stay on the server until the report
is ready. The AI marks each point as covered (1), partial (0.5) or missing (0). If a quote is
not in the answer, that answer is graded once more. A point that still has no real quote earns
nothing.

### Architecture

```mermaid
flowchart TB
    web["React app<br/>TanStack Query, browser speech APIs"]
    api["FastAPI backend<br/>auth, ingest, retrieval, interview, report"]
    db[("PostgreSQL + pgvector")]
    gemini["Gemini<br/>text and embeddings"]
    groq["Groq<br/>backup for text"]
    github["GitHub API"]
    mail["Brevo<br/>reset emails"]
    web <-->|"JSON, HttpOnly cookie"| api
    api <--> db
    api --> gemini
    api -.->|"Gemini limit reached"| groq
    api --> github
    api --> mail
```

## Engineering decisions

| Problem | Solution |
| --- | --- |
| AI models invent facts | Replies must match a Pydantic schema. Code then checks that files, lines, function names, resume lines and quotes exist |
| Reading a repo or grading takes too long for one request | The API answers `202` at once, works in the background, and the page polls for progress. Work that gets stuck can be retried |
| A retry and a slow old run can overlap | Every run has its own ticket, so an old run cannot overwrite newer results |
| Free AI limits run out | Short retries, then a second Gemini model, then Groq if the prompt fits its limit. Grading saves after each batch, so a retry only does what is left |
| Two inputs could mean two codebases | Resume and project interviews share one engine. Only the source of the questions differs |
| A changed prompt can quietly make results worse | Prompts are versioned files. An [eval tool](backend/evals/README.md) compares questions, grades and code search with labels made by hand |

### Security and privacy

- Passwords are hashed with Argon2. The login is a JWT in an `HttpOnly`, `SameSite=Lax` cookie, and
  requests that change data must come from an allowed origin.
- Every query for user data checks the owner. Someone else's resume, repo, interview or report gives the same
  `404` as one that does not exist, and tests cover this.
- Failed logins, signups, reset emails, interviews, resumes, new repos and the app's total AI use have limits.
- The PDF is never stored. Email addresses, phone numbers, postal addresses and links that are found in its text
  are removed before the text is saved or sent to the AI.
- Repo code is never run or written to disk as files. Zip sizes and paths are checked, and likely keys and passwords are
  removed before the code is stored.
- Logs hold no resumes, answers, code or passwords.

## Tech stack

| Part | Tools |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, React Router |
| Backend | Python 3.13, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 17 with pgvector |
| AI | Gemini for text and embeddings, Groq (`gpt-oss-120b`) as a backup |
| Reading files | PyMuPDF, Python `ast`, Tree-sitter |
| Tests | pytest, Vitest, Testing Library, Playwright |

```text
backend/
  app/auth         signup, login, password reset, limits
  app/ingest       reading resumes and repos
  app/retrieval    embeddings and code search
  app/interview    questions, answers, grading
  app/report       reports and topic statistics
  app/llm          the only place that generates text, and the prompts
  evals/           measuring the quality of the AI
  tests/
frontend/
  src/             pages, components, hooks, API client
  e2e/             browser tests
```

## Testing

More than 800 automated tests: 669 for the backend, 197 for the frontend, and 3 that use the
whole app in a real browser. Backend tests run against a real PostgreSQL database. No test calls
a real AI model: they use a fake one, so they are free and give the same result every time.

<details>
<summary><b>Run the tests</b></summary>

The database must be running. The tests use their own database, `preplens_test`.
From the project root:

```powershell
cd backend; .venv\Scripts\python -m pytest; cd ..
cd frontend; npm test; npm run build; cd ..
```

The last tests go through the whole app in a real browser, from signup to report.
They start their own frontend and backend with a fake AI, fake emails and a separate database,
`preplens_e2e`, which is made new for each run. They need no Gemini key and do not touch your data:

```powershell
cd frontend; npm run test:e2e; cd ..
```

On Windows they use Edge. On Mac or Linux, run `npx playwright install chromium` once.

</details>

## Status

All features above work locally. The app is not deployed yet.

**Next:** deployment, and follow-up questions that react to the user's answer.

## Run it locally

These steps are for Windows. You need Python 3.13, Node.js LTS and Docker Desktop (running).
Run the commands in PowerShell, starting from the project root:

```powershell
git clone https://github.com/anushka8singh/PrepLens.git
cd PrepLens
```

### 1. First-time setup

```powershell
Copy-Item .env.example .env
py -3.13 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
npm --prefix frontend ci
```

If you already have a `.env`, skip the first command: it would overwrite your file.
Add any variables that are new in `.env.example` by hand.

Make a secret for the login cookies and put it in `.env` as `JWT_SECRET`:

```powershell
py -3.13 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then put your Gemini API key from [Google AI Studio](https://aistudio.google.com) in `.env`
as `GEMINI_API_KEY`. To check it with one small real request:

```powershell
cd backend; .venv\Scripts\python -m app.llm.check; cd ..
```

To read GitHub repos, make a [fine-grained token](https://github.com/settings/personal-access-tokens/new):
under "Repository access" choose public repositories only, and add no permissions.
Put it in `.env` as `GITHUB_TOKEN`. To check it, list the files the app would read from a repo:

```powershell
cd backend; .venv\Scripts\python -m app.ingest.check_repo https://github.com/owner/repo; cd ..
```

### 2. Start the database

```powershell
docker compose up -d --wait
```

It listens on port 5433, so it does not clash with a Postgres installed on 5432.

Create or update the tables, now and whenever you pull new migrations:

```powershell
cd backend; .venv\Scripts\python -m alembic upgrade head; cd ..
```

### 3. Start the backend (terminal 1)

```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:app --reload
```

### 4. Start the frontend (terminal 2)

```powershell
cd frontend
npm run dev
```

Open http://localhost:5173. Sign up with any made-up email.
If the dashboard opens, the frontend, backend and database all work together.
The API docs are at http://127.0.0.1:8000/docs.

### 5. Stop

Press `Ctrl+C` in both terminals, then run `docker compose down`.
Your data stays in a Docker volume. `docker compose down -v` deletes it.

### Optional setup

<details>
<summary><b>Groq as a backup for Gemini</b></summary>

Optional: put a key from [Groq](https://console.groq.com) in `.env` as `GROQ_API_KEY`. Groq
then does the work when the limit of Gemini is reached. Long prompts, such as those of most
project interviews, do not fit into its free limit. To check the key, and then a whole
resume interview as if Gemini had reached its limit:

```powershell
cd backend
.venv\Scripts\python -m app.llm.check --groq
.venv\Scripts\python -m app.interview.terminal resume.pdf --count 6 --gemini-limit
cd ..
```

</details>

<details>
<summary><b>Password reset emails</b></summary>

The app sends them through the HTTPS API of [Brevo](https://www.brevo.com). Without the
settings below everything else works, and "Forgot password" says that emails cannot be sent.

1. Make a Brevo account and add your email address as a sender. Brevo sends you an email to
   verify it.
2. Make an API key. Put it in `.env` as `BREVO_API_KEY`, and the sender as `EMAIL_FROM`.
3. Send yourself a test email:

```powershell
cd backend; .venv\Scripts\python -m app.core.check_email you@example.com; cd ..
```

In production, also set `APP_URL` to the address of the website: the links in the emails
start with it. If the emails work on your computer but not on the server, look at the
authorised IP addresses in the security settings of Brevo. They can block a new server.

</details>

<details>
<summary><b>The visitor's IP address in production</b></summary>

The limits for signups and logins need the IP address of the visitor. In production
all requests reach the backend through Vercel, which sends the address in the
`x-real-ip` header. Anyone could write that header, so the backend believes it only
when the request also has the right `x-proxy-secret`.

1. Make a secret in the same way as `JWT_SECRET`, but use a new one.
2. Set it as `PROXY_SECRET` in Render and in Vercel.
3. In `vercel.json`, send `/api` to Render with this route. `set` replaces a value
   that a visitor may have sent:

```json
{
  "src": "/api/(.*)",
  "dest": "https://YOUR-BACKEND.onrender.com/api/$1",
  "transforms": [
    {
      "type": "request.headers",
      "op": "set",
      "target": { "key": "x-proxy-secret" },
      "args": "$PROXY_SECRET",
      "env": ["PROXY_SECRET"]
    }
  ]
}
```

After the first deployment, check it: make 5 accounts while sending a different made-up
`x-real-ip` header each time, once through Vercel and once directly to Render. The next
signup must be refused both times. If it is not, the header can be faked.

Without `PROXY_SECRET`, all visitors in production share one limit.

Also set `APP_ENV=production` and `ALLOWED_ORIGINS` to the `https` address of the website.
The backend does not start in production while a `localhost` or `http` address is allowed.

</details>

## Author

Built by [@anushka8singh](https://github.com/anushka8singh).
