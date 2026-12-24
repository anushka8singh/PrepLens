"""Compare text by its words, ignoring case, punctuation and spacing."""

import re
import unicodedata


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[^\W_]+(?:[+#]+)?", text)


def contains_words(text: str, wanted: str) -> bool:
    """True if all words of `wanted` appear in `text`, together and in order."""
    needle = " ".join(words(wanted))
    # The outer spaces stop "Java" from matching inside "JavaScript".
    return bool(needle) and f" {needle} " in f" {' '.join(words(text))} "
