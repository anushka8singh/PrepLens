"""Search a repo by hand:

python -m app.retrieval.check_search https://github.com/owner/repo "login check" --username asha

The first search of a commit saves its chunks for that user and makes a vector
for each, which can take some minutes. Later searches use what is saved. If it
stops, run it again: it continues where it was.
"""

import argparse
import logging
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import new_session
from app.core.errors import AppError
from app.ingest.repo import RepoError, get_github
from app.ingest.repo_tasks import claim_repo, run_indexing
from app.llm.errors import LLMError
from app.models import Repo, RepoStatus, User
from app.retrieval.embeddings import get_embedder
from app.retrieval.search import search


def main() -> int:
    parser = argparse.ArgumentParser(description="Search the code of a GitHub repo.")
    parser.add_argument("link")
    parser.add_argument("query", nargs="+", help='one or more searches, each in "quotes"')
    parser.add_argument("--username", required=True, help="an existing user")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")

    try:
        embedder = get_embedder()
        with new_session() as db:
            user = db.scalar(select(User).where(User.username == args.username))
            if user is None:
                print("There is no user with this name.", file=sys.stderr)
                return 1
            repo = index_repo(db, user, args.link)
            if repo is None:
                return 1
            for query in args.query:
                print(f"\n{query}")
                for result in search(db, repo.id, query, embedder):
                    chunk = result.chunk
                    print(
                        f"  {result.similarity:.2f}  {chunk.file_path}:"
                        f"{chunk.start_line}-{chunk.end_line}  {chunk.symbol or '(module)'}"
                    )
    except (AppError, RepoError, LLMError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def index_repo(db: Session, user: User, link: str) -> Repo | None:
    """The same steps as the API, but we wait for them here."""
    repo, needs_run = claim_repo(db, user, get_github().latest_commit(link))
    if needs_run:
        print("Indexing the repo. This can take some minutes.", flush=True)
        run_indexing(repo.id, repo.processing_started_at)
        db.refresh(repo)
    if repo.status != RepoStatus.READY:
        print(f"The repo is {repo.status}. {repo.error or ''}", file=sys.stderr)
        return None
    return repo


if __name__ == "__main__":
    sys.exit(main())
