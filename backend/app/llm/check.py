"""Send one small prompt to the real API: python -m app.llm.check [--groq]"""

import argparse
import sys

from pydantic import BaseModel

from app.llm.client import get_groq_client, get_llm_client
from app.llm.errors import LLMError


class Capital(BaseModel):
    country: str
    capital: str


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the AI settings.")
    parser.add_argument("--groq", action="store_true", help="ask Groq, not Gemini")
    args = parser.parse_args()
    try:
        client = get_groq_client() if args.groq else get_llm_client()
        result = client.generate_json(
            "What is the capital of India?", Capital, purpose="manual_check"
        )
    except LLMError as error:
        print(f"{type(error).__name__}: {error}")
        return 1
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
