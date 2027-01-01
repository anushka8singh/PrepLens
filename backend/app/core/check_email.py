"""Send one real test email: python -m app.core.check_email you@example.com"""

import sys

from app.core.email import EmailError, is_email_set_up, send_email


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 1
    if not is_email_set_up():
        print("Set BREVO_API_KEY and EMAIL_FROM in .env first.", file=sys.stderr)
        return 1
    try:
        send_email(sys.argv[1], "PrepLens test", "Emails from PrepLens work.")
    except EmailError as error:
        print(error, file=sys.stderr)
        return 1
    print("Brevo accepted the email. Look in your inbox and in the spam folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
