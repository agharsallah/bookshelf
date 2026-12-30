"""The words an account limit is reported with."""

import re

_LIMIT_TEXT = re.compile(r"\b(usage|session|weekly|rate|daily)[ -]limit\b|hit your .*limit", re.I)


def usage_limit_message(detail: str) -> bool:
    """Whether `detail` is an account limit (the queue should pause, not retry blindly)."""
    return _LIMIT_TEXT.search(detail) is not None
