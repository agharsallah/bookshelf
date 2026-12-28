"""A large response kept ready to send: its JSON, the same compressed, and an ETag.

Building the models, writing the JSON and compressing it can cost more than the query, so
a cached answer keeps the bytes. A browser that has them already gets a 304.
"""

import gzip
import hashlib
from dataclasses import dataclass

from fastapi import Request, Response
from pydantic import BaseModel

_LEVEL = 6
# Ask every time, reuse the copy when the ETag still matches.
_CACHE_CONTROL = "private, no-cache"


@dataclass(frozen=True, slots=True)
class EncodedJson:
    body: bytes
    gzipped: bytes
    etag: str


def encode(model: BaseModel, *, exclude_defaults: bool = False) -> EncodedJson:
    body = model.model_dump_json(exclude_defaults=exclude_defaults).encode()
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
