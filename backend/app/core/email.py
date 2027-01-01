"""Send email through the HTTPS API of Brevo.

Not SMTP: the free plan of Render blocks it.
"""

import httpx

from app.core.config import get_settings

API_URL = "https://api.brevo.com/v3/smtp/email"
TIMEOUT_SECONDS = 15


class EmailError(Exception):
    """The email was not sent. The message never holds its address or text."""


def is_email_set_up() -> bool:
    settings = get_settings()
    return bool(settings.brevo_api_key.get_secret_value() and settings.email_from)


def send_email(
    to: str, subject: str, text: str, transport: httpx.BaseTransport | None = None
) -> None:
    settings = get_settings()
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT_SECONDS) as client:
            response = client.post(
                API_URL,
                headers={"api-key": settings.brevo_api_key.get_secret_value()},
                json={
                    "sender": {"name": "PrepLens", "email": settings.email_from},
                    "to": [{"email": to}],
                    "subject": subject,
                    "textContent": text,
                },
            )
    except httpx.HTTPError as error:
        raise EmailError(f"Brevo could not be reached ({type(error).__name__}).") from None
    if not response.is_success:
        raise EmailError(f"Brevo refused the email (HTTP {response.status_code}).")
