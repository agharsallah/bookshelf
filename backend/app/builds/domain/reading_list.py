"""The papers and pages an agent may read beside the paper, and the file that lists them."""

import re
import unicodedata
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from app.schemas.build_options import BuildReference

REFERENCES_DIR = "docs/references"

Source = Literal["code", "data", "paper", "cited", "shelf"]


@dataclass(frozen=True, slots=True)
class Suggestion:
    kind: Literal["url", "shelf"]
    url: str | None
    document_id: uuid.UUID | None
    title: str
    source: Source


def url_title(url: str, prefix: str) -> str:
    parts = urlsplit(url)
    where = f"{parts.netloc}{parts.path}".rstrip("/") or url
    return f"{prefix}: {where}"[:200]


def dedupe(items: Iterable[Suggestion]) -> list[Suggestion]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = item.url.rstrip("/").lower() if item.url else f"doc:{item.document_id}"
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def slugify(text: str, limit: int = 50) -> str:
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")
    return slug[:limit].rstrip("-") or "reference"


def reference_path(number: int, ref: BuildReference) -> str | None:
    """Where reference `number` (1-based) is written: a snapshot or a shelf brief."""
    if ref.kind == "shelf" or ref.snapshot:
        return f"{REFERENCES_DIR}/{number:02d}-{slugify(ref.title)}.md"
    return None


def render_references_md(
    refs: Sequence[BuildReference],
    shelf_titles: Mapping[uuid.UUID, str],
    files: Mapping[int, str] | None = None,
) -> str:
    """docs/REFERENCES.md. `files` maps a 1-based number to the file written for it (a
    snapshot, a shelf brief); a reference without one is a link only."""
    files = files or {}
    lines = [
        "# References",
        "",
        "Material the reader chose for this build. A file under `docs/references/` holds",
        "the text itself; a reference without one is a name and a link only.",
        "",
    ]
    for number, ref in enumerate(refs, 1):
        if ref.kind == "url":
            head = f"{number}. **[{ref.title}]({ref.url})**"
        else:
            shelf = shelf_titles.get(ref.document_id) if ref.document_id else None
            extra = f" (the paper *{shelf}*)" if shelf and shelf != ref.title else ""
            head = f"{number}. **{ref.title}**{extra}, a paper from the reader's shelf"
        lines.append(head)
        if ref.note:
            lines.append(f"   - Why: {ref.note.strip()}")
        if path := files.get(number):
            label = "snapshot" if ref.kind == "url" else "brief"
            lines.append(f"   - {label}: [{path}]({path.removeprefix('docs/')})")
    return "\n".join(lines).rstrip() + "\n"


@dataclass(frozen=True, slots=True)
class FetchedText:
    url: str  # after redirects
    title: str | None
    text: str  # readable Markdown
