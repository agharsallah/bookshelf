"""A large response kept ready to send: its JSON, the same compressed, and an ETag.

Building the models, writing the JSON and compressing it can cost more than the query, so
a cached answer keeps the bytes. A browser that has them already gets a 304.
"""

import functools
import gzip
import hashlib
import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Request, Response
from pydantic import BaseModel, TypeAdapter
from sqlmodel import Session

from app.db.derived import derived

_LEVEL = 6
# Ask every time, reuse the copy when the ETag still matches.
_CACHE_CONTROL = "private, no-cache"


@dataclass(frozen=True, slots=True)
class EncodedJson:
    body: bytes
    gzipped: bytes
    etag: str


def encode(model: BaseModel, *, exclude_defaults: bool = False) -> EncodedJson:
    return encode_json(model.model_dump_json(exclude_defaults=exclude_defaults).encode())


def encode_json(body: bytes) -> EncodedJson:
    digest = hashlib.sha256(body).hexdigest()[:24]
    # Weak: the same content whatever the compression on the way (the web server's own).
    return EncodedJson(body, gzip.compress(body, _LEVEL, mtime=0), f'W/"{digest}"')


def _matches(request: Request, etag: str) -> bool:
    sent = request.headers.get("if-none-match", "")
    return any(tag.strip() in (etag, "*") for tag in sent.split(","))


def send(request: Request, encoded: EncodedJson) -> Response:
    headers = {"etag": encoded.etag, "cache-control": _CACHE_CONTROL, "vary": "Accept-Encoding"}
    if _matches(request, encoded.etag):
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["content-encoding"] = "gzip"
        return Response(encoded.gzipped, media_type="application/json", headers=headers)
    return Response(encoded.body, media_type="application/json", headers=headers)


def kept[**P, T](route: Callable[P, T]) -> Callable[..., Response]:
    """A GET route whose answer is kept, ready to send, until a table it read changes
    (`app.db.derived`). Goes under `@router.get`. Only for routes that depend on nothing but
    their parameters and the database: not on the time, files or settings."""
    signature = inspect.signature(route)
    answer: TypeAdapter[T] = TypeAdapter(signature.return_annotation)

    @functools.wraps(route)
    def respond(request: Request, **params: Any) -> Response:
        session: Session = params["session"]
        asked = tuple(sorted((k, v) for k, v in params.items() if k != "session"))
        encoded = derived(
            session,
            (route.__module__, route.__qualname__, asked),
            lambda: encode_json(answer.dump_json(route(**params), by_alias=True)),  # type: ignore[call-arg]
        )
        return send(request, encoded)

    asks = inspect.Parameter("request", inspect.Parameter.KEYWORD_ONLY, annotation=Request)
    own = [p.replace(kind=inspect.Parameter.KEYWORD_ONLY) for p in signature.parameters.values()]
    respond.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=[asks, *own], return_annotation=Response
    )
    return respond
