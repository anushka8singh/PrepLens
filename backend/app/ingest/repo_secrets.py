"""Remove likely keys, passwords and tokens from code.

Nobody can find every secret with patterns. When unsure, this removes a little
too much. Two things must stay true: the number of lines does not change, and
quotes stay in place so the code can still be parsed.

Repo text is written by strangers, so repeats in the patterns have limits: a
strange file must not make them slow.
"""

import re

REMOVED = "[removed]"

_PRIVATE_KEY = re.compile(
    # Stops at brackets, so code that only mentions the header is left alone.
    r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----(?:(?!-----)[^(){}<>;]){0,20000}"
)
_KEY_TEXT = re.compile(r"\\[nr]|[A-Za-z0-9+/=]{20,}")

# Tokens with a well-known start.
_KNOWN_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}"  # AWS
    r"|gh[pousr]_[\w.-]{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}"  # GitHub, GitLab
    r"|AIza[\w-]{30,}|AQ\.[\w-]{30,}"  # Google
    r"|[sr]k[-_][\w-]{20,}|whsec_\w{16,}"  # OpenAI, Anthropic, Stripe
    r"|gsk_\w{20,}|hf_\w{20,}|npm_\w{20,}|pypi-[\w-]{20,}"
    r"|SG\.[\w-]{16,}\.[\w-]{16,}|xox[a-z]-[\w-]{10,}"  # SendGrid, Slack
    r"|\d{8,10}:[\w-]{35}"  # Telegram
    r"|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]*"  # JWT
    r")"
)
_WEBHOOK = re.compile(
    r"(hooks\.slack\.com/services/|discord(?:app)?\.com/api/webhooks/)[\w/-]+"
)
_AUTH_HEADER = re.compile(r"\b((?:Bearer|Basic)\s)[\w.~+/=-]{16,}")
# postgres://user:password@host
_URL_PASSWORD = re.compile(
    r"(://[^\s:/@\"'`]{0,100}:)(?![{$%<])[^\s@/\"'`]{1,200}(?=@)"
)

_SECRET_NAME = (
    r"(?:(?i:passwo?r?d|passwd|passphrase|pwd|secret|credential|token(?!iz)"
    r"|(?:api|access|private|encryption|signing|auth|jwt|client)[_-]?key)"
    r"|(?<![a-z])pass|(?<![A-Z])PASS|Pass)"
)
_STRING = r"(?P<quote>\"\"\"|'''|[\"'`])(?P<value>(?:\\.|(?!(?P=quote))[^\\\n]){4,500})(?P=quote)"
_NAMED_SECRETS = (
    # password = "x", "password": "x", password: str = "x", password == "x",
    # process.env.SECRET || "x"
    re.compile(
        rf"(?P<before>{_SECRET_NAME}[\w-]{{0,40}}"
        r"[\"'`\])]{0,3}\s{0,20}"
        r"(?::[\w.\[\] |]{1,40}=(?!=)|[!=]?={1,2}|=>|:|\|\||\?\?|\bor\b)"
        rf"\s{{0,80}}\(?\s{{0,80}}[rbufRBUF]{{0,2}}){_STRING}"
    ),
    # decode(token, "x"), but not the next key in {"token": token, "email": email}
    re.compile(
        rf"(?P<before>{_SECRET_NAME}[\w-]{{0,40}}\s{{0,20}},\s{{0,80}}[rbufRBUF]{{0,2}})"
        rf"{_STRING}(?!\s{{0,20}}:)"
    ),
    # os.getenv("JWT_SECRET", "x"): only capitals, so ["password", "email"] stays
    re.compile(
        r"(?P<before>(?:PASSW|PASS\b|PWD|SECRET|TOKEN|KEY|CREDENTIAL)[A-Z0-9_]{0,40}"
        rf"[\"'`]\s{{0,20}},\s{{0,80}}[rbufRBUF]{{0,2}}){_STRING}"
    ),
)
# "Password is required", "${TOKEN}", "/reset-password", "https://site.com/token",
# token_type = "bearer"
_NOT_SECRET = re.compile(r".*\s.*|.*[{<].*|%.*|\.{0,2}/[a-z/_:.-]*|https?://.*|[Bb]earer")

_LONG_STRING = re.compile(r"(?P<quote>[\"'`])(?P<value>[\w+/=-]{32,})(?P=quote)")


def remove_secrets(text: str) -> str:
    text = _PRIVATE_KEY.sub(lambda match: _KEY_TEXT.sub(_key_text, match[0]), text)
    text = _KNOWN_TOKEN.sub(REMOVED, text)
    text = _WEBHOOK.sub(rf"\1{REMOVED}", text)
    text = _AUTH_HEADER.sub(rf"\1{REMOVED}", text)
    text = _URL_PASSWORD.sub(rf"\1{REMOVED}", text)
    for pattern in _NAMED_SECRETS:
        text = pattern.sub(_named_secret, text)
    return _LONG_STRING.sub(_long_string, text)


def _key_text(match: re.Match[str]) -> str:
    # Keep a written "\n", or the string around it would no longer be valid.
    # A line of a key always has a digit, "+" or "/". Long names mostly do not.
    is_key = not match[0].startswith("\\") and re.search(r"[\d+/]", match[0])
    return REMOVED if is_key else match[0]


def _named_secret(match: re.Match[str]) -> str:
    if _NOT_SECRET.fullmatch(match["value"]):
        return match[0]
    return f"{match['before']}{match['quote']}{REMOVED}{match['quote']}"


def _long_string(match: re.Match[str]) -> str:
    """A long mix of letters and digits is a key or a hash, not a word."""
    value = match["value"]
    if sum(c.isdigit() for c in value) < 4 or not any(c.isalpha() for c in value):
        return match[0]
    return f"{match['quote']}{REMOVED}{match['quote']}"
