"""Prompt templates. Each is a versioned file, such as parse_resume_v1.md."""

import re
from pathlib import Path
from string import Template


def render_prompt(name: str, **data: str) -> str:
    """Fill the $placeholders of a template with untrusted data.

    The template puts each value inside a tag with the placeholder's name. That
    tag is removed from the value, so the data cannot close its own block.
    """
    template = Path(__file__).with_name(f"{name}.md").read_text(encoding="utf-8")
    safe = {
        key: re.sub(rf"<\s*/?\s*{key}\b[^>]*>", "", value, flags=re.IGNORECASE)
        for key, value in data.items()
    }
    return Template(template).substitute(safe)
