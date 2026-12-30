"""The process-wide Qdrant client and the prefixed collection names.

`BOOKSHELF_QDRANT_URL` set → the remote cluster (with `BOOKSHELF_QDRANT_API_KEY`); unset →
the embedded on-disk store at `qdrant_path` (§18). Same code path either way.

The embedded store takes a file lock on its directory, so only one process can open it:
the API. It searches, and its lifespan runs `embed` jobs in-process (`app.jobs.embedded`)
while the standalone worker skips them. With a server (Docker or Cloud) both may connect.

Tests swap the client with `set_client(QdrantClient(":memory:"))`.

Docs: https://qdrant.tech/documentation/quickstart/ (local mode: "QdrantClient(path=...)").
"""

import threading
from enum import StrEnum
from typing import TYPE_CHECKING

from app.core.config import get_settings

if TYPE_CHECKING:  # `import qdrant_client` also loads fastembed + onnxruntime: only on use
    from qdrant_client import QdrantClient


class Collection(StrEnum):
    """The collections of §10 (plus the claim tracker's, docs/PAPERS.md §5).
    `collection_name()` applies `qdrant_collection_prefix`."""

    BLOCKS = "blocks"
    DISTILLATIONS = "distillations"
    DOCUMENTS = "documents"
    CLAIMS = "claims"  # one point per paper claim (app.papers.application.claim_points)


def collection_name(collection: Collection) -> str:
    return f"{get_settings().qdrant_collection_prefix}{collection.value}"


_lock = threading.Lock()
_client: "QdrantClient | None" = None


def make_client() -> "QdrantClient":
    """A new client from settings: remote when a URL is configured, else embedded."""
    from qdrant_client import QdrantClient

    settings = get_settings()
    if settings.qdrant_url:
        return QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            timeout=settings.qdrant_timeout_seconds,
        )
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_path))


def get_client() -> "QdrantClient":
    """The shared client, created on first use."""
    global _client
    with _lock:
        if _client is None:
            _client = make_client()
        return _client


def set_client(client: "QdrantClient | None") -> None:
    """Replace the shared client (tests), or drop it with `None` so the next call rebuilds."""
    global _client
    with _lock:
        _client = client


def close_client() -> None:
    """Close and drop the shared client, if one was opened (releases the embedded store's
    directory lock). Called at API shutdown; the next `get_client()` reopens it."""
    global _client
    with _lock:
        client, _client = _client, None
    if client is not None:
        client.close()
