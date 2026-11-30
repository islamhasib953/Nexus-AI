"""Input validation helpers for account data."""

import re

# Conservative address check: one "@", a dotted domain, and none of the characters that
# matter for HTML/JS/SQL/header injection (< > " ' ` ( ) , ; \ or control characters).
_EMAIL = re.compile(
    r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9\-]+)+$"
)


def is_valid_email(value: str) -> bool:
    return len(value) <= 254 and bool(_EMAIL.match(value))
