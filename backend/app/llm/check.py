"""Send one small prompt to the real API: python -m app.llm.check"""

import sys

from pydantic import BaseModel

from app.llm.client import get_llm_client
from app.llm.errors import LLMError


class Capital(BaseModel):
    country: str
    capital: str


def main() -> int:
    try:
        result = get_llm_client().generate_json(
            "What is the capital of India?", Capital, purpose="manual_check"
        )
    except LLMError as error:
        print(f"{type(error).__name__}: {error}")
        return 1
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
