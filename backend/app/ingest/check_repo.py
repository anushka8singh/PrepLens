"""Try a repo by hand: python -m app.ingest.check_repo https://github.com/owner/repo

Prints the files the app would use. --show PATH prints one file as the app sees
it, without secrets. Nothing is saved and no LLM is called.
"""

import argparse
import sys

from app.ingest.repo import RepoError, get_github, read_code


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a public GitHub repo.")
    parser.add_argument("link")
    parser.add_argument("--show", metavar="PATH", help="print one file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    try:
        github = get_github()
        commit = github.latest_commit(args.link)
        code = read_code(github.download(commit))
    except RepoError as error:
        print(f"{error.code}: {error}", file=sys.stderr)
        return 1

    if args.show:
        text = next((file.text for file in code.files if file.path == args.show), None)
        if text is None:
            print("This file is not in the list.", file=sys.stderr)
            return 1
        print(text)
        return 0
    print(f"{commit.url} at {commit.sha}")
    for file in code.files:
        print(f"  {file.path} ({file.text.count(chr(10)) + 1} lines)")
    print(f"{len(code.files)} files, {len(code.skipped)} skipped")
    for path in code.skipped:
        print(f"  skipped: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
