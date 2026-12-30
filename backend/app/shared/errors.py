"""Expected failures every context can raise, with no web framework behind them.

`app.core.errors` renders any `AppError` in the standard envelope; `status_code` is the HTTP
status it answers with, a plain number so the rules that raise these stay free of FastAPI.
"""

from typing import Any


class AppError(Exception):
    """Base class for expected, client-visible domain failures."""

    status_code: int = 400
    code: str = "bad_request"

    def __init__(self, message: str, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"


class InvalidInputError(AppError):
    """Input that is well-formed JSON but invalid against the stored data (`422`).

    Uses the same `validation_error` code as request-schema failures, so clients handle
    "the body is wrong" in one place whether Pydantic or a service noticed.
    """

    status_code = 422
    code = "validation_error"

    def __init__(self, message: str, *, field: str | None = None, **extra: Any) -> None:
        details = [{"field": field, "message": message, **extra}] if field else []
        super().__init__(message, details)


class UpstreamError(AppError):
    """A remote server we fetched from failed or timed out (`502`)."""

    status_code = 502
    code = "upstream_error"
