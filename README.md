# PrepLens

AI mock interviews based on your resume or public GitHub repo.

## Run locally on Windows

You need Python 3.13, Node.js LTS and Docker Desktop (running).
Run these commands in PowerShell, starting from the project root.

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

## Run the tests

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

## Measure the quality of the AI

`python -m evals.run` compares questions, grades and code searches with labels made by hand.
Run it after every change of a prompt. [backend/evals/README.md](backend/evals/README.md)
explains the files and the steps.

## Password reset emails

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

## The visitor's IP address in production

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

## Stop

Press `Ctrl+C` in both terminals, then run `docker compose down`.
Your data stays in a Docker volume. `docker compose down -v` deletes it.
