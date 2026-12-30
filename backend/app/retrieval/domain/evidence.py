"""What an answer rests on: numbered passages, and the cites that point back at them."""

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from app.distillation.domain.bodies import leaf_spans
from app.distillation.domain.render_markdown import body_blocks
from app.retrieval.domain.parts import parts_of
from app.schemas.search import CiteSource, DocumentRef

DISTILLATION_CHARS = 4000


def qualify(slug: str, anchor: str) -> str:
    return f"{slug}:{anchor}"


def split_cite(cite: str) -> tuple[str | None, str]:
    """`slug:anchor` → (slug, anchor); a bare anchor → (None, anchor)."""
    slug, sep, anchor = cite.partition(":")
    return (slug, anchor) if sep else (None, cite)


@dataclass(slots=True)
class EvidenceItem:
    kind: Literal["distillation", "passage", "paper"]
    document: DocumentRef
    anchor: str | None
    label: str  # the bracketed key the prompt shows: `slug:anchor`, or `slug` for a book
    detail: str  # "passage", or the artifact type
    text: str


@dataclass(slots=True)
class Evidence:
    items: list[EvidenceItem] = field(default_factory=list)
    valid: dict[str, CiteSource] = field(default_factory=dict)

    def allow(self, document: DocumentRef, anchor: str) -> None:
        source = CiteSource(document=document, anchor=anchor)
        self.valid.setdefault(qualify(document.slug, anchor), source)

    @property
    def documents(self) -> list[DocumentRef]:
        seen: dict[uuid.UUID, DocumentRef] = {}
        for item in self.items:
            seen.setdefault(item.document.id, item.document)
        return list(seen.values())


def cited_text(blocks: Any, slug: str) -> str:
    """The spans of render blocks with their cites inline and qualified:
    `text [slug:ch01/p002]`."""
    parts: list[str] = []
    for span in leaf_spans(blocks):
        cites = [qualify(slug, c) for c in span["cites"] if isinstance(c, str)]
        parts.append(f"{span['text']} [{'; '.join(cites)}]" if cites else span["text"])
    return "\n".join(parts)


def matched_text(
    body: dict[str, Any], slug: str, part: int | None, limit: int = DISTILLATION_CHARS
) -> str:
    """A body as cited text, at most `limit` characters. A long one is shown around the part
    that matched the question: that part, then what follows it, then what comes before."""
    texts: list[str] = [cited_text(block, slug) for block in body_blocks(body)]
    parts = parts_of(body)
    if sum(len(t) + 1 for t in texts) <= limit or not part or part >= len(parts):
        return "\n".join(t for t in texts if t)[:limit]
    first = parts[part].first
    order: list[int] = [*range(first, len(texts)), *range(first - 1, -1, -1)]
    shown: set[int] = set()
    left = limit
    for index in order:
        if len(texts[index]) + 1 > left:
            if shown:
                break
            return texts[index][:limit]
        shown.add(index)
        left -= len(texts[index]) + 1
    return "\n".join(texts[i] for i in sorted(shown) if texts[i])
