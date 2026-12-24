"""Turn a resume PDF into text, and the text into structured data."""

import re
import unicodedata

import pymupdf

from app.core.config import get_settings
from app.ingest.personal_details import remove_personal_details
from app.llm.client import LLMClient
from app.llm.prompts import render_prompt
from app.llm.schemas import ParsedResume

MIN_TEXT_CHARS = 200

# MuPDF prints its own warnings to the console. Keep file details out of logs.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class ResumeError(Exception):
    """The file cannot be used. `message` is safe to show to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract_text(pdf: bytes) -> str:
    """Check the PDF and return its text, personal details included."""
    settings = get_settings()
    if len(pdf) > settings.resume_max_mb * 1024 * 1024:
        raise ResumeError(
            "RESUME_TOO_LARGE", f"The file is larger than {settings.resume_max_mb} MB."
        )
    # The header may sit after a few stray bytes. MuPDF also opens other formats.
    if b"%PDF-" not in pdf[:1024]:
        raise ResumeError("RESUME_NOT_PDF", "Please upload a PDF file.")

    try:
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            if document.needs_pass:
                raise ResumeError(
                    "RESUME_LOCKED", "This PDF has a password. Please upload one without it."
                )
            if document.page_count > settings.resume_max_pages:
                raise ResumeError(
                    "RESUME_TOO_LONG",
                    f"The resume has more than {settings.resume_max_pages} pages.",
                )
            pages = [page.get_text() for page in document]
    except (RuntimeError, ValueError, pymupdf.mupdf.FzErrorBase):
        raise ResumeError(
            "RESUME_UNREADABLE", "This PDF is damaged and could not be read."
        ) from None

    text = _tidy("\n".join(pages))
    if len(text) < MIN_TEXT_CHARS:
        raise ResumeError(
            "RESUME_NO_TEXT",
            "Very little text was found. This may be a scanned PDF. "
            "Please upload a text-based one.",
        )
    return text


def parse_resume(text: str, llm: LLMClient) -> ParsedResume:
    """Structure the text from extract_text. Personal details never reach the LLM."""
    prompt = render_prompt("parse_resume_v1", resume_text=remove_personal_details(text))
    return llm.generate_json(prompt, ParsedResume, purpose="parse_resume")


def _tidy(text: str) -> str:
    # NFKC turns PDF ligatures and full-width digits into plain characters.
    text = unicodedata.normalize("NFKC", text)
    # Invisible characters could hide a phone number from the patterns.
    text = re.sub(r"[\u00ad\u200b-\u200f\u2060\ufeff\x00]", "", text)
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
