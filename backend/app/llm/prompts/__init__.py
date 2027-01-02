"""Prompt templates. Each is a versioned file, such as parse_resume_v1.md."""

import re
from hashlib import sha256
from pathlib import Path
from string import Template


class RenderedPrompt(str):
    """A prompt that knows its template, such as "grade_v2@1f0c9a3b".

    The part after @ changes with the text of the file, so an edit without a new
    file name is noticed too.
    """

    version: str


def render_prompt(name: str, **data: str) -> RenderedPrompt:
    """Fill the $placeholders of a template with untrusted data.

    The template puts each value inside a tag with the placeholder's name. These
    tags are replaced in the values, so the data cannot close a block or open one.
    They must not simply disappear: "</ans<answers>wers>" would become a real tag.
    """
    template = Path(__file__).with_name(f"{name}.md").read_text(encoding="utf-8")
    blocks = "|".join(re.findall(r"^<(\w+)>$", template, re.MULTILINE))
    tag = re.compile(rf"<\s*+/?\s*+(?:{blocks})\b(?:\s*+/?>)?", re.IGNORECASE)
    safe = {key: tag.sub("[tag]", value) for key, value in data.items()}
    prompt = RenderedPrompt(Template(template).substitute(safe))
    prompt.version = f"{name}@{sha256(template.encode()).hexdigest()[:8]}"
    return prompt
