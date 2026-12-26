"""One GET for the arXiv and Hugging Face adapters, with short, plain failures."""

from collections.abc import Mapping
from urllib.parse import urlsplit

import httpx

from app.services.errors import InvalidInputError, UpstreamError

MAX_BYTES = 30 * 1024 * 1024
TIMEOUT_SECONDS = 45.0
MAX_URL = 2048  # the checks on discovery_papers


class SourceError(UpstreamError):
    """A paper source did not answer as it should; the message is shown on the run."""

    code = "source_error"

    def __init__(self, message: str, *, status: int | None = None, passing: bool = False) -> None:
        super().__init__(message)
        self.status = status  # the HTTP status, when there was an answer
        self.passing = passing  # worth one more try


def get(client: httpx.Client, url: str, params: Mapping[str, str | int], *, name: str) -> bytes:
    """The body of a successful answer; everything else is a `SourceError`."""
    try:
        with client.stream(
            "GET", url, params=dict(params), headers={"Accept": "*/*"}, timeout=TIMEOUT_SECONDS
        ) as response:
            status = response.status_code
            if status == 429:
                raise SourceError(f"{name} is rate limiting.", status=status, passing=True)
            if status >= 400:
                raise SourceError(
                    f"{name} answered {status}.", status=status, passing=status >= 500
                )
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise SourceError(f"{name} sent more than {MAX_BYTES // 1024**2} MiB.")
            return bytes(body)
    except httpx.TimeoutException:
        raise SourceError(f"{name} timed out.", passing=True) from None
    except httpx.HTTPError as exc:
        raise SourceError(f"{name} unreachable: {type(exc).__name__}.", passing=True) from None
    except InvalidInputError:  # the SSRF guard: the host does not resolve (offline)
        raise SourceError(f"{name} unreachable: its address does not resolve.") from None


def web_url(value: object) -> str | None:
    """`value` when it is an absolute http(s) URL that fits its column, else None."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    try:
        parts = urlsplit(url)
        valid = parts.scheme in {"http", "https"} and bool(parts.hostname)
    except ValueError:
        return None
    clean = url.isprintable() and not any(c.isspace() for c in url)
    return url if valid and clean and len(url) <= MAX_URL else None
