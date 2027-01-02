"""Remove email, phone, address and links from resume text.

Emails, phones and links follow fixed patterns. Addresses do not, so they are
found by where they sit (the header, a "Contact" section) and by how they look.
When unsure, this prefers to remove a little too much.

The text is written by strangers. Repeats in the patterns have limits, or one very
long word would keep the whole server busy for minutes.
"""

import re
from typing import Any

_EMAIL = re.compile(
    r"[\w.+%-]{1,64}@(?=[\w.-]*[A-Za-z])[\w.-]+"  # needs a letter: keeps "recall@10"
    r"|[\w.+%-]{1,64}\s?(?:@|[\[(]\s?at\s?[\])])\s?[\w-]+(?:\s?(?:\.|[\[(]\s?dot\s?[\])])\s?[\w-]+)+",
    re.IGNORECASE,
)

_PROFILE_SITES = (
    r"linkedin|github|gitlab|bitbucket|leetcode|hackerrank|hackerearth|codechef"
    r"|codeforces|geeksforgeeks|kaggle|medium|behance|dribbble|stackoverflow"
    r"|twitter|instagram|facebook"
)
_LINKS = (
    re.compile(r"(?:\bhttps?://|\bwww\.)\S+", re.IGNORECASE),
    re.compile(rf"\b(?:[\w-]{{1,63}}\.){{0,5}}(?:{_PROFILE_SITES})\.(?:com|org|io|net)\b\S*", re.IGNORECASE),
    # Other bare domains. Lower case only, so "ASP.NET" and "backend.In" stay.
    re.compile(
        r"(?<![\w.])(?!(?:socket|draw|asp|together)\.)(?:[a-z0-9-]{1,63}\.){1,5}"
        r"(?:com|in|io|dev|me|app|net|org|co|ai|tech|xyz|site|online|page|link)\b(?:/\S*)?"
    ),
)

_PHONE = re.compile(r"(?<!\d)\+?\(?\d(?:[ \t().\u2010-\u2015-]*\d){7,}(?!\d)")
_YEAR = re.compile(r"(?:19|20)\d\d")

_HEADING = re.compile(
    r"^\W*(?:(?:technical|key|core|professional|work|academic|personal|relevant|major"
    r"|notable|career|programming|soft|tech|internship)\s+)?"
    r"(?:skills?|stack|projects?|experience|employment|internships?|education|qualifications?"
    r"|summary|objective|profile|about(?:\s+me)?|achievements?|awards?|certifications?"
    r"|courses|coursework|publications?|activities|languages|interests|hobbies"
    r"|positions?\s+of\s+responsibility|leadership|volunteering|declaration)"
    r"(?:\s*(?:&|and|/)\s*\w+)?\s*(?:[:|\u2010-\u2015-].*)?$",
    re.IGNORECASE,
)
_PRIVATE_HEADING = re.compile(
    r"^\W*(?:contact(?:\s+(?:me|details|info|information))?"
    r"|personal\s+(?:details|info|information|data))\s*(?:[:|\u2010-\u2015-].*)?$",
    re.IGNORECASE,
)
_ADDRESS_LABEL = re.compile(
    r"^\W*(?:(?:permanent|current|present|residential|home|postal|mailing)\s+)?"
    r"address\s*(?:[:\u2010-\u2015-]\s*.*)?$",
    re.IGNORECASE,
)
_STREET_WORD = (
    r"\b(?:road|rd|street|st|nagar|colony|marg|sector|society|apartments?|apt|vihar"
    r"|enclave|layout|lane|avenue|ave|block|phase|floor|chowk|puram|cross|near|opp)\b"
)
_ADDRESS_LINE = re.compile(
    # "Flat 12, MG Road" or "221-B, Baker Street", but not "2023 - Road detection"
    r"^\W*(?!(?:19|20)\d\d\b)(?:(?:flat|house|plot|door|room|h\.?)\s*(?:no\.?)?[\s:#-]*)?"
    rf"\d[\w/-]*[\s,].*{_STREET_WORD}",
    re.IGNORECASE,
)
# "Pune - 411001", "Maharashtra 411 001", "PIN: 411001"
_PIN_CODE = re.compile(
    r"(?:\b[A-Z][A-Za-z]+\s*[,\u2010-\u2015-]?\s*|\b(?i:pin(?:\s?code)?|zip)\W*)"
    r"[1-9]\d{2}\s?\d{3}\s*(?:$|[,.|)]|India\b)"
)

_MAX_HEADER_LINES = 8
_MAX_PRIVATE_LINES = 8
_MAX_ADDRESS_LINES = 3
_PROSE_WORDS = 8


def remove_personal_details(text: str) -> str:
    """The full clean-up, for text that comes straight from a PDF.

    Run it only once: on a second run the first lines of the real content could
    be taken for a header.
    """
    return remove_contact_details("\n".join(_drop_header(_non_empty_lines(text))))


def remove_contact_details(text: str) -> str:
    """Everything except the header rule. Safe to run again on clean text."""
    lines = _drop_private_sections(_non_empty_lines(text))
    lines = _drop_addresses(lines)
    return "\n".join(line for line in map(_clean_line, lines) if line)


def clean_details(value: Any) -> Any:
    """The same for every text inside lists and dicts, such as a parsed resume."""
    if isinstance(value, str):
        return remove_contact_details(value)
    if isinstance(value, list):
        # A text that was only a phone number leaves nothing behind.
        return [item for item in map(clean_details, value) if item != ""]
    if isinstance(value, dict):
        return {key: clean_details(item) for key, item in value.items()}
    return value


def _non_empty_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _clean_line(line: str) -> str:
    line = _EMAIL.sub(" ", line)
    for pattern in _LINKS:
        line = pattern.sub(" ", line)
    line = _PHONE.sub(_phone_or_dates, line)
    line = re.sub(r"[ \t]{2,}", " ", line).strip()
    return line if re.search(r"\w", line) else ""


def _phone_or_dates(match: re.Match[str]) -> str:
    text = match.group()
    groups = re.findall(r"\d+", text)
    is_dates = any(_YEAR.fullmatch(g) for g in groups) and all(
        _YEAR.fullmatch(g) or len(g) <= 2 for g in groups
    )
    digits = sum(map(len, groups))
    if is_dates or (digits < 10 and not text.startswith("+")):
        return text
    return " "


def _is_heading(line: str) -> bool:
    parts = line.split()
    if len(parts) > 3 and all(len(part) == 1 for part in parts):
        line = "".join(parts)  # "S K I L L S"
    return bool(_HEADING.match(line) or _PRIVATE_HEADING.match(line))


def _looks_like_address(line: str) -> bool:
    return bool(
        _ADDRESS_LABEL.match(line)
        or _ADDRESS_LINE.match(line)
        or ("," in line and _PIN_CODE.search(line))
        or (len(line.split()) <= 4 and _PIN_CODE.search(line))
    )


def _drop_header(lines: list[str]) -> list[str]:
    """Above the first heading, keep only sentences: the rest is name and contact."""
    end = next((i for i, line in enumerate(lines) if _is_heading(line)), None)
    if end is None:
        return lines
    header = lines[: min(end, _MAX_HEADER_LINES)]
    kept = [
        line
        for line in header
        if len(line.split()) >= _PROSE_WORDS
        and not re.search(rf"\||{_STREET_WORD}", line, re.IGNORECASE)
    ]
    return kept + lines[len(header) :]


def _drop_private_sections(lines: list[str]) -> list[str]:
    kept = []
    to_drop = 0
    for line in lines:
        if _PRIVATE_HEADING.match(line):
            to_drop = _MAX_PRIVATE_LINES
        elif _is_heading(line):
            to_drop = 0
            kept.append(line)
        elif to_drop:
            to_drop -= 1
        else:
            kept.append(line)
    return kept


def _drop_addresses(lines: list[str]) -> list[str]:
    kept = []
    to_drop = 0
    for line in lines:
        if _ADDRESS_LABEL.match(line):
            # The address may continue on the next lines.
            to_drop = _MAX_ADDRESS_LINES
        elif _looks_like_address(line):
            continue
        elif to_drop and not _is_heading(line) and re.search(r"[,\d]", line):
            to_drop -= 1
        else:
            to_drop = 0
            kept.append(line)
    return kept
