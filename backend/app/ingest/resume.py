"""Turn a resume PDF into text, and the text into structured data."""

import re
import unicodedata
from threading import Lock

import pymupdf

from app.core.config import get_settings
from app.ingest.personal_details import (
    remove_contact_details,
    remove_personal_details,
)
from app.llm.client import LLMClient
from app.llm.prompts import render_prompt
from app.llm.schemas import ParsedResume

MIN_TEXT_CHARS = 200

# MuPDF prints its own warnings to the console. Keep file details out of logs.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


# PyMuPDF must not run in two threads at once, and FastAPI uses many threads.
_pymupdf_lock = Lock()


class ResumeError(Exception):
    """The file cannot be used. `message` is safe to show to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract_text(pdf: bytes) -> str:
    """Check the PDF and return its text without personal details.

    The original text never leaves this function, so nobody can save it.
    """
    settings = get_settings()
    if len(pdf) > settings.resume_max_mb * 1024 * 1024:
        raise ResumeError(
            "RESUME_TOO_LARGE", f"The file is larger than {settings.resume_max_mb} MB."
        )
    # The header may sit after a few stray bytes. MuPDF also opens other formats.
    if b"%PDF-" not in pdf[:1024]:
        raise ResumeError("RESUME_NOT_PDF", "Please upload a PDF file.")

    try:
        with _pymupdf_lock, pymupdf.open(stream=pdf, filetype="pdf") as document:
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
    return remove_personal_details(text)


def parse_resume(text: str, llm: LLMClient) -> ParsedResume:
    """Structure the text from extract_text."""
    # extract_text did this already. This is a second lock on the same door.
    safe_text = remove_contact_details(text)
    prompt = render_prompt("parse_resume_v1", resume_text=safe_text)
    return llm.generate_json(prompt, ParsedResume, purpose="parse_resume")


def _tidy(text: str) -> str:
    # NFKC turns PDF ligatures and full-width digits into plain characters.
    text = unicodedata.normalize("NFKC", text)
    # Invisible characters could hide a phone number from the patterns.
    text = re.sub(r"[\u00ad\u200b-\u200f\u2060\ufeff\x00]", "", text)
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
