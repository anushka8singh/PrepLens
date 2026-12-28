"""Try a repo by hand: python -m app.ingest.check_repo https://github.com/owner/repo

Prints the files the app would use. --show PATH prints one file as the app sees
it, without secrets. --chunks prints a link to the lines of each chunk. Nothing is saved and no LLM is called.
"""

import argparse
import sys
from urllib.parse import quote

from app.ingest.chunker import chunk_files
from app.ingest.repo import RepoError, get_github, read_code


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a public GitHub repo.")
    parser.add_argument("link")
    parser.add_argument("--show", metavar="PATH", help="print one file")
    parser.add_argument("--chunks", action="store_true", help="list the chunks")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    try:
        github = get_github()
        commit = github.latest_commit(args.link)
        code = read_code(github.download(commit))
        chunked = chunk_files(code.files) if args.chunks else None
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
    if chunked:
        for chunk in chunked.chunks:
            lines = f"#L{chunk.start_line}-L{chunk.end_line}"
            print(chunk.symbol or "(module)")
            print(f"  {commit.url}/blob/{commit.sha}/{quote(chunk.file_path)}{lines}")
        print(f"{len(chunked.chunks)} chunks, {len(chunked.skipped)} files not parsed")
        for path in chunked.skipped:
            print(f"  not parsed: {path}")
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
