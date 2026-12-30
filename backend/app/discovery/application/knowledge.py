"""What you already know about a paper's subject: the claims of your papers, the summaries of your
books' chapters, your notes, and the papers of earlier digests, nearest to it by meaning
(docs/DISCOVERY.md §12).

The texts are embedded in the worker and compared in memory: the embedded Qdrant store belongs to
the API process, and a shelf holds a few thousand of these at most. A vector is kept for as long
as the process lives, so only the first paper of a run pays for them.
"""

import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from itertools import batched
from typing import Any, Literal

from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application.paper_vectors import vectors_of
from app.discovery.domain.scoring import cosine
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.models import (
    Artifact,
    Claim,
    DiscoveryPaper,
    DiscoveryPick,
    DiscoveryRun,
    Document,
    Node,
    Note,
)
from app.models.document import not_archived
from app.papers.application.shelf import load_shelf
from app.retrieval.domain.points import flatten_body
from app.retrieval.infrastructure.embedding import Embedder

KnownKind = Literal["claim", "chapter", "digest", "note"]

NEAR = 0.62  # below this, bge-small calls almost any two texts about AI alike
SHOWN = 12  # items the model is given
PER_SOURCE = 3  # from one book or paper, so that one does not take every place
MAX_PER_KIND = 3000  # the newest
MIN_NOTE = 20  # characters: "yes!" is not knowledge
TEXT_CHARS = 700
_BATCH = 64
_CACHE_MAX = 20_000

_vectors: dict[tuple[str, str], list[float]] = {}  # (model, text) → vector


@dataclass(frozen=True, slots=True)
class Known:
    """One thing you know, and where to open it: a shelf document or a digest's paper."""

    kind: KnownKind
    title: str  # the book or paper it is from
    text: str
    slug: str | None = None
    anchor: str | None = None
    paper_id: str | None = None

    @property
    def source(self) -> str:
        return self.slug or self.paper_id or self.title

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def nearest(
    session: Session, paper: DiscoveryPaper, *, embedder: Embedder, run_id: uuid.UUID | None = None
) -> list[Known]:
    """The things you know that are closest to `paper`, best first. Papers of `run_id`, the digest
    being written, are left out: you have not met them yet."""
    itself = _own_document(session, paper)
    kept = [
        *_claims(session, itself),
        *_chapters(session, itself),
        *_notes(session, itself),
    ]
    met = _digest_papers(session, paper, run_id)
    stored = vectors_of(session, [i for i, _ in met], embedder.model_id)
    release(session)  # nothing open while embedding
    about = embedder.dense([_about(paper)])[0]
    scored = [
        *zip(kept, _embed(embedder, [k.text for k in kept]), strict=True),
        *((known, stored[i]) for i, known in met if i in stored),
    ]
    ranked = sorted(
        ((cosine(about, vector), known) for known, vector in scored),
        key=lambda pair: (-pair[0], pair[1].source, pair[1].text),
    )
    out: list[Known] = []
    per_source: Counter[str] = Counter()
    for closeness, known in ranked:
        if closeness < NEAR or len(out) == SHOWN:
            break
        if per_source[known.source] < PER_SOURCE:
            per_source[known.source] += 1
            out.append(known)
    return out


def _about(paper: DiscoveryPaper) -> str:
    overview = paper.overview or {}
    parts = [overview.get(k) for k in ("takeaway", "idea", "key_result")]
    said = " ".join(p for p in parts if p) or paper.abstract or ""
    return f"{paper.title}. {said}".strip()


def _embed(embedder: Embedder, texts: Sequence[str]) -> list[list[float]]:
    model = embedder.model_id
    missing = list(dict.fromkeys(t for t in texts if (model, t) not in _vectors))
    if len(_vectors) + len(missing) > _CACHE_MAX:
        _vectors.clear()
        missing = list(dict.fromkeys(texts))
    for batch in batched(sorted(missing, key=len), _BATCH):
        for text, vector in zip(batch, embedder.dense(list(batch)), strict=True):
            _vectors[model, text] = vector
    return [_vectors[model, t] for t in texts]


def _own_document(session: Session, paper: DiscoveryPaper) -> uuid.UUID | None:
    """The paper's own copy on the shelf: it is no news about itself."""
    return load_shelf(session).match(
        openalex_id=paper.openalex_id,
        doi=paper.doi,
        arxiv_id=paper.arxiv_id,
        title=paper.title,
        year=paper.published_on.year,
    )


def _other(itself: uuid.UUID | None) -> Callable[[uuid.UUID], bool]:
    return lambda document_id: document_id != itself


def _claims(session: Session, itself: uuid.UUID | None) -> list[Known]:
    rows = session.exec(
        select(Claim, Document)
        .join(Document, col(Document.id) == col(Claim.document_id))
        .where(not_archived())
        .order_by(col(Claim.created_at).desc(), col(Claim.id))
        .limit(MAX_PER_KIND)
    ).all()
    other = _other(itself)
    return [
        Known("claim", d.title, c.text, d.slug, c.evidence[0] if c.evidence else None)
        for c, d in rows
        if other(d.id)
    ]


def _chapters(session: Session, itself: uuid.UUID | None) -> list[Known]:
    """The newest approved summary of each chapter."""
    rows = session.exec(
        select(Artifact, Document, Node.heading)
        .join(Document, col(Document.id) == col(Artifact.document_id))
        .join(
            Node,
            (col(Node.document_id) == col(Artifact.document_id))
            & (col(Node.anchor) == col(Artifact.anchor)),
        )
        .where(
            Artifact.type == ArtifactType.CHAPTER_SUMMARY,
            Artifact.review == Review.APPROVED,
            not_archived(),
        )
        .order_by(col(Artifact.version).desc(), col(Artifact.created_at).desc())
        .limit(MAX_PER_KIND)
    ).all()
    other = _other(itself)
    latest: dict[tuple[uuid.UUID, str | None], Known] = {}
    for artifact, document, heading in rows:
        text = flatten_body(artifact.body)[:TEXT_CHARS]
        key = (document.id, artifact.anchor)
        if text and other(document.id) and key not in latest:
            title = f"{document.title}: {heading}" if heading else document.title
            latest[key] = Known("chapter", title, text, document.slug, artifact.anchor)
    return list(latest.values())


def _notes(session: Session, itself: uuid.UUID | None) -> list[Known]:
    rows = session.exec(
        select(Note, Document)
        .join(Document, col(Document.id) == col(Note.document_id))
        .where(col(Note.raw).is_not(None), not_archived())
        .order_by(col(Note.created_at).desc())
        .limit(MAX_PER_KIND)
    ).all()
    other = _other(itself)
    return [
        Known("note", d.title, n.raw.strip()[:TEXT_CHARS], d.slug, n.anchor)
        for n, d in rows
        if n.raw and len(n.raw.strip()) >= MIN_NOTE and other(d.id)
    ]


def _digest_papers(
    session: Session, paper: DiscoveryPaper, run_id: uuid.UUID | None
) -> list[tuple[uuid.UUID, Known]]:
    """Papers earlier digests told you about."""
    run = session.get(DiscoveryRun, run_id) if run_id else None
    query = (
        select(DiscoveryPaper)
        .join(DiscoveryPick, col(DiscoveryPick.paper_id) == col(DiscoveryPaper.id))
        .where(DiscoveryPaper.id != paper.id, col(DiscoveryPaper.overview).is_not(None))
        .order_by(col(DiscoveryPick.created_at).desc())
        .limit(MAX_PER_KIND)
    )
    if run is not None:
        query = query.where(DiscoveryPick.run_id != run.id)
    out = []
    for row in session.exec(query):
        overview = row.overview or {}
        said = overview.get("takeaway") or overview.get("key_result")
        if said:
            out.append((row.id, Known("digest", row.title, said, paper_id=str(row.id))))
    return out
