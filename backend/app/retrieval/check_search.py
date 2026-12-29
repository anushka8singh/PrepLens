"""Search a repo by hand:

python -m app.retrieval.check_search https://github.com/owner/repo "login check" --username asha

The first search of a commit saves its chunks for that user and makes a vector
for each, which can take some minutes. Later searches use what is saved. If it
stops, run it again: it continues where it was.
"""

import argparse
import logging
import sys

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.database import new_session
from app.ingest.chunker import chunk_files
from app.ingest.repo import RepoError, get_github, read_code
from app.llm.errors import LLMError
from app.models import Repo, RepoChunk, RepoStatus, User
from app.retrieval.embeddings import (
    Embedder,
    add_chunks,
    count_missing,
    embed_missing,
    get_embedder,
)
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
            repo = index_repo(db, user, args.link, embedder)
            for query in args.query:
                print(f"\n{query}")
                for result in search(db, repo.id, query, embedder):
                    chunk = result.chunk
                    print(
                        f"  {result.similarity:.2f}  {chunk.file_path}:"
                        f"{chunk.start_line}-{chunk.end_line}  {chunk.symbol or '(module)'}"
                    )
    except (RepoError, LLMError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def index_repo(db: Session, user: User, link: str, embedder: Embedder) -> Repo:
    github = get_github()
    commit = github.latest_commit(link)
    repo = db.scalar(
        select(Repo)
        .where(
            Repo.user_id == user.id,
            Repo.url == commit.url,
            Repo.commit_sha == commit.sha,
            exists().where(RepoChunk.repo_id == Repo.id),
        )
        .limit(1)
    )
    if repo is None:
        chunks = chunk_files(read_code(github.download(commit)).files).chunks
        repo = Repo(
            user_id=user.id, url=commit.url, owner=commit.owner, name=commit.name,
            commit_sha=commit.sha, status=RepoStatus.EMBEDDING,
        )  # fmt: skip
        db.add(repo)
        db.flush()
        add_chunks(db, repo.id, chunks)
        db.commit()
    print(f"{count_missing(db, repo.id)} chunks need a vector", flush=True)
    embed_missing(db, repo.id, embedder)
    repo.status = RepoStatus.READY
    db.commit()
    return repo


if __name__ == "__main__":
    sys.exit(main())
