"""What the app says about each paper you can meet, and the explanations it already has.

* **Discover**: papers a digest delivered and papers you saved. Abstract and overview; the
  terms its overview explains.
* **Library**: papers on the shelf. Abstract, library card, blurb and the paper card's summary;
  the concepts, glossary and maths words written for it.
"""

import hashlib
import json
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlmodel import Session, col, or_, select

from app.discovery.domain.vocabulary import DiscoveryFeedbackKind
from app.distillation.application import artifacts
from app.distillation.domain.bodies import iter_objects, plain_text
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.glossary.domain.names import Finder
from app.graph.application.names import live_concepts
from app.library.application import catalogue
from app.library.application.blurbs import blurbs
from app.library.domain.vocabulary import Genre
from app.models import (
    Artifact,
    DiscoveryFeedback,
    DiscoveryPaper,
    DiscoveryPick,
    Document,
    PaperMeta,
)

MAX_TEXT = 4000  # characters of one text; an abstract is 1,000 to 2,000
OVERVIEW_PARTS = ("takeaway", "problem", "idea", "key_result", "limits", "for_whom")
_WITH_DEFINITIONS = (ArtifactType.GLOSSARY, ArtifactType.MATH_EXPLAINER)


@dataclass(frozen=True, slots=True)
class PaperTexts:
    title: str
    texts: tuple[str, ...]
    paper_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    # Terms its overview explains: name → explanation, however hard
    terms: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> uuid.UUID:
        found = self.paper_id or self.document_id
        assert found is not None  # noqa: S101  (one of the two is always given)
        return found

    @property
    def body(self) -> str:
        return "\n\n".join(self.texts)

    @property
    def hash(self) -> str:
        return hashlib.sha256(json.dumps(self.texts).encode()).hexdigest()


def _texts(values: Iterable[Any]) -> tuple[str, ...]:
    return tuple(v.strip()[:MAX_TEXT] for v in values if isinstance(v, str) and v.strip())


def _discover(session: Session) -> list[PaperTexts]:
    delivered = select(DiscoveryPick.paper_id)
    saved = select(DiscoveryFeedback.paper_id).where(
        DiscoveryFeedback.kind == DiscoveryFeedbackKind.SAVE
    )
    rows = session.exec(
        select(
            DiscoveryPaper.id,
            DiscoveryPaper.title,
            DiscoveryPaper.abstract,
            DiscoveryPaper.overview,
        )
        .where(or_(col(DiscoveryPaper.id).in_(delivered), col(DiscoveryPaper.id).in_(saved)))
        .order_by(col(DiscoveryPaper.first_seen_at).desc(), col(DiscoveryPaper.id))
    ).all()
    out = []
    for paper_id, title, abstract, overview in rows:
        overview = overview or {}
        out.append(
            PaperTexts(
                title=title,
                texts=_texts([abstract, *(overview.get(part) for part in OVERVIEW_PARTS)]),
                paper_id=paper_id,
                terms={t["term"]: t["meaning"] for t in overview.get("terms") or []},
            )
        )
    return out


def _bodies(
    session: Session, ids: Sequence[uuid.UUID], kinds: Sequence[ArtifactType]
) -> dict[tuple[uuid.UUID, ArtifactType], dict[str, Any]]:
    """The preferred book-wide artifact of each kind, per document."""
    rows = session.exec(
        select(Artifact)
        .where(
            col(Artifact.document_id).in_(ids),
            col(Artifact.type).in_(kinds),
            col(Artifact.anchor).is_(None),
            Artifact.review != Review.REJECTED,
        )
        .order_by(col(Artifact.version))
    ).all()
    best = artifacts.pick_preferred(rows, lambda row: (row.document_id, row.type))
    return {scope: artifact.body for scope, artifact in best.items()}


def _library(session: Session) -> list[PaperTexts]:
    rows = session.exec(
        select(Document.id, Document.title, PaperMeta.abstract)
        .outerjoin(PaperMeta, col(PaperMeta.document_id) == col(Document.id))
        .where(Document.genre == Genre.PAPER, col(Document.archived_at).is_(None))
        .order_by(col(Document.created_at).desc(), col(Document.id))
    ).all()
    ids = [row[0] for row in rows]
    if not ids:
        return []
    summaries = _bodies(session, ids, [ArtifactType.PAPER_CARD])
    cards, lines = catalogue.cards(session, ids), blurbs(session, ids)
    out = []
    for document_id, title, abstract in rows:
        summary = summaries.get((document_id, ArtifactType.PAPER_CARD), {})
        texts = [
            abstract,
            cards.get(document_id, {}).get("description"),
            lines.get(document_id),
            plain_text(summary.get("tldr")),
            plain_text(summary.get("question")),
        ]
        out.append(PaperTexts(title=title, texts=_texts(texts), document_id=document_id))
    return out


def explanations(session: Session, papers: Sequence[PaperTexts]) -> dict[str, str]:
    """Name → the explanation the app already has, for names the papers' texts use: their
    overviews' terms, then the glossaries and maths words of papers on the shelf, then concepts."""
    found = {
        name: (name, c.blurb)
        for c in live_concepts(session)
        if c.blurb
        for name in (*c.aliases, c.canonical)
    }
    ids = [p.document_id for p in papers if p.document_id]
    for body in _bodies(session, ids, _WITH_DEFINITIONS).values() if ids else ():
        for block in iter_objects(body):
            name, text = block.get("term"), plain_text(block.get("spans"))
            if block.get("type") == "definition" and isinstance(name, str) and text:
                found[name] = (name, text)
    for paper in reversed(papers):
        found |= {name: (name, meaning) for name, meaning in paper.terms.items()}
    return dict(sorted(Finder(found).find("\n\n".join(p.body for p in papers))))


def all_texts(session: Session) -> list[PaperTexts]:
    """Every paper with something to read: Discover's first, newest first."""
    return [p for p in (*_discover(session), *_library(session)) if p.texts]
