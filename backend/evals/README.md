# AI evals

These numbers show if a change of a prompt made the AI better or worse.

| Number | Target |
| --- | --- |
| Questions tied to a correct source | at least 95% |
| Questions marked generic | under 20% |
| Point marks of the model that match yours | at least 80% |
| Searches with the right code in the top 5 | none yet |

## Set up once

The database must be running (`docker compose up -d --wait`).

1. Make the folder `backend/evals/data` and copy `sources.example.json` there as `sources.json`.
2. Put 3 resume PDFs into `data/resumes` and the links of 3 public repos into `sources.json`.
   Use only resumes whose owner agreed. Their text goes to Gemini, without contact details.
   Leave `commit` empty: the first run fills in the latest one. Do not change it later,
   because your labels point to lines of that commit.
3. In `backend`, run `.venv\Scripts\python -m evals.run`. It makes the files to label.
4. Label them as explained below and run the same command again.

Each code chunk costs one embedding request of the daily quota. Choose small repos. If the
quota runs out, run again the next day: finished work is kept.

Everything in `data` is private and ignored by git. Make your own backup of the labels.

## What to label

A number appears when every item in its file is labelled. Delete an item to leave it out.

**`data/questions/*.json`**: 5 questions for each resume and repo, 30 in all.

```json
{
  "id": "repo1-2",
  "topic": "database",
  "question": "Why does find_book() open a new connection each time?",
  "source": "https://github.com/owner/repo/blob/<commit>/app/books.py#L4-L9",
  "source_correct": true,
  "generic": false
}
```

- `source_correct`: open the source. Is the question really about it, and is what the
  question says about it true?
- `generic`: could the same question be asked to someone with another resume or project?

**`data/answers.json`**: 30 answers. The questions and points are there already. Write an
`answer` and your own `mark` for each point: `covered`, `partial` or `missing`. Mix good,
half-right, wrong and very short answers, or the number will look better than it is.
Mark before you see what the model says.

```json
{
  "id": "repo1-2",
  "question": "Why does find_book() open a new connection each time?",
  "code": "def find_book(book_id): ...",
  "answer": "It is simple and no connection stays open for long.",
  "points": [
    {"point": "No connection is shared between threads", "mark": "missing"},
    {"point": "Opening one each time costs time", "mark": "missing"},
    {"point": "It is simple for a small app", "mark": "covered"}
  ]
}
```

Keep this file as it is later. Other answers give numbers that cannot be compared.

**`data/searches.json`**: the 7 searches of the app for each repo. Find the right code on
GitHub yourself and write its file and a line inside it. Any one of several places is
enough. Delete a search if the repo has no such code. You can add your own.

```json
{"repo": "repo1", "query": "database models, queries and transactions", "expected": ["app/books.py:5"]}
```

## After each change of a prompt

```powershell
.venv\Scripts\python -m evals.run --note "stricter grading rules"
```

- **Grading and searches** are compared with your old labels at once.
- **Questions:** a new prompt writes new questions, so a new file appears with 15 or 30 to
  label. A question that stayed the same keeps its label. Old files are never changed.

The table shows the new number next to the last different one. Each new result is added to
`history.jsonl` with the model and the version of every prompt, such as `grade_v2@1f0c9a3b`.
The part after `@` changes with the text of the file. The history holds only numbers and your
notes, so it can be committed.

With 30 questions, one question is 3.3%. Do not trust small differences.

## Good to know

- Replies of Gemini and vectors are kept in `data/cache`. A second run without changes makes
  no LLM calls. Delete `data/cache/llm` to ask for everything again.
- Only `GEMINI_MODEL` is used, never the backup, so that the numbers belong to one model.
  If it is busy, run again: only the missing part is asked.
- These calls use your Gemini quota, but the app's own daily limit does not count them.
- The repos are indexed in a separate database, `preplens_evals`, which is deleted after
  each run. The data of the app is not touched.
- With 5 questions for a repo, `testing` and `frontend` come up only when other topics are
  missing. Raise `questions_per_source` to see them more often.
