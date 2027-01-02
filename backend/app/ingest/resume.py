"""Turn a resume PDF into text, and the text into structured data."""

import re
import unicodedata
import zlib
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
# The drawing commands of all pages, unpacked. A normal resume has far less than
# 1 MB, also one full of graphics. Reading 3 MB takes one or two seconds.
MAX_CONTENT_BYTES = 3 * 1024 * 1024
MAX_UNUSUAL_STREAM = 200 * 1024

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
            if _is_overfull(document):
                raise _too_much_text()
            pages = [page.get_text() for page in document]
    except (RuntimeError, ValueError, pymupdf.mupdf.FzErrorBase, zlib.error):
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
    if len(text) > settings.resume_max_chars:
        raise _too_much_text()
    return remove_personal_details(text)


def _too_much_text() -> ResumeError:
    limit = get_settings().resume_max_chars
    return ResumeError(
        "RESUME_TOO_LONG", f"The resume has more than {limit:,} characters of text."
    )


def _is_overfull(document: pymupdf.Document) -> bool:
    """Look at the size of the pages before reading them.

    A PDF of 60 KB can unpack to many MB of text. Reading that blocks the whole
    server, because PyMuPDF does not let other threads work meanwhile.
    """
    left = MAX_CONTENT_BYTES
    for page in document:
        # Forms are pieces of a page that are stored on their own.
        parts = page.get_contents() + [form[0] for form in page.get_xobjects()]
        for xref in parts:
            raw = document.xref_stream_raw(xref) or b""
            if document.xref_get_key(xref, "Filter")[1] == "/FlateDecode":
                # Unpacks only as much as we still allow.
                left -= len(zlib.decompressobj().decompress(raw, left + 1))
            elif len(raw) > MAX_UNUSUAL_STREAM:
                return True
            else:
                left -= len(document.xref_stream(xref) or b"")
            if left < 0:
                return True
    return False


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
