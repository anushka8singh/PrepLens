"""Try it by hand:

python -m app.interview.check_project_questions https://github.com/owner/repo --username asha

Prints questions with a link to the code behind each one. A repo that is not
indexed yet is indexed first. Uses one or two real LLM calls. The questions are
not saved.
"""

import argparse
import logging
import sys
from urllib.parse import quote

from sqlalchemy import select

from app.core.database import new_session
from app.core.errors import AppError
from app.ingest.repo import RepoError
from app.ingest.repo_schemas import RepoSummary
from app.interview.project_questions import ProjectMaterial, find_code
from app.interview.questions import NotEnoughQuestionsError, make_questions
from app.llm.client import get_llm_client
from app.llm.errors import LLMError
from app.models import User
from app.retrieval.check_search import index_repo
from app.retrieval.embeddings import get_embedder


def main() -> int:
    parser = argparse.ArgumentParser(description="Make questions about a GitHub repo.")
    parser.add_argument("link")
    parser.add_argument("--username", required=True, help="an existing user")
    parser.add_argument("--count", type=int, choices=(6, 7, 8), default=7)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")

    try:
        with new_session() as db:
            user = db.scalar(select(User).where(User.username == args.username))
            if user is None:
                print("There is no user with this name.", file=sys.stderr)
                return 1
            repo = index_repo(db, user, args.link)
            if repo is None:
                return 1
            parts = find_code(db, repo.id, get_embedder())
        material = ProjectMaterial(RepoSummary(**repo.summary), parts)
        print(f"Topics: {', '.join(material.topics)}", flush=True)
        questions = make_questions(material, args.count, get_llm_client())
    except (AppError, RepoError, LLMError, NotEnoughQuestionsError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1

    for number, question in enumerate(questions, start=1):
        source = question.source
        lines = f"#L{source['start_line']}-L{source['end_line']}"
        print(f"\n{number}. [{question.topic}, {question.difficulty}] {question.text}")
        print(f"   {repo.url}/blob/{repo.commit_sha}/{quote(source['file'])}{lines}")
        for point in question.expected_points:
            print(f"   - {point}")
        print(f"   Sample: {question.sample_answer}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
