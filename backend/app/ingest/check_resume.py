"""Try a resume by hand: python -m app.ingest.check_resume resume.pdf [--text-only]

Prints the exact text that goes to the LLM, then the parsed JSON.
--text-only stops before the LLM call.
"""

import argparse
import sys
from pathlib import Path

from app.ingest.personal_details import remove_personal_details
from app.ingest.resume import ResumeError, extract_text, parse_resume
from app.llm.client import get_llm_client
from app.llm.errors import LLMError


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse a resume PDF.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--text-only", action="store_true", help="do not call the LLM")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    try:
        text = extract_text(args.pdf.read_bytes())
        print("--- Text sent to the LLM ---")
        print(remove_personal_details(text))
        if args.text_only:
            return 0
        print("\n--- Parsed JSON ---", flush=True)
        print(parse_resume(text, get_llm_client()).model_dump_json(indent=2))
    except (OSError, ResumeError, LLMError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
