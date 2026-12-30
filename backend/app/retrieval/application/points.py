"""What gets indexed: nodes and **approved** artifacts turned into point specs.

Pure reads from Postgres, no vectors. Each `PointSpec` carries the text to embed, the
payload of §10, and a content hash; `indexing` compares hashes (and `model_id`) against
what Qdrant holds so only changed points are re-embedded.

Point ids are UUIDv5, stable across runs and re-parses (anchors are stable, D4):
blocks `(document_id, anchor)`, distillations `(document_id, anchor, type[, note_id][, part])`
(one point per part of a long artifact, `parts`; the first part carries no number),
documents the document id itself (the `with_lookup` join target).
"""

import uuid
from collections.abc import Iterable

from sqlmodel import Session, col, select

from app.distillation.domain.vocabulary import ArtifactType, Review
from app.models import Artifact, Document
from app.models.document import not_archived
from app.retrieval.domain.points import INDEXED_TYPES

# --- Text -----------------------------------------------------------------------------


# --- Blocks ---------------------------------------------------------------------------


# --- Distillations --------------------------------------------------------------------


def approved_artifacts(session: Session, document_id: uuid.UUID) -> list[Artifact]:
    """The latest approved version per (anchor, type, note) of every indexed type."""
    rows = session.exec(
        select(Artifact)
        .where(
            Artifact.document_id == document_id,
            Artifact.review == Review.APPROVED,
            col(Artifact.type).in_(list(INDEXED_TYPES)),
        )
        .order_by(col(Artifact.version).desc(), col(Artifact.created_at).desc())
    ).all()
    latest: dict[tuple[str | None, ArtifactType, uuid.UUID | None], Artifact] = {}
    for artifact in rows:
        latest.setdefault((artifact.anchor, artifact.type, artifact.note_id), artifact)
    return list(latest.values())


def undistilled_documents(session: Session) -> list[uuid.UUID]:
    """The documents with nothing in `distillations`: books added as they are, or not yet
    distilled. Search has only their blocks to find them by."""
    distilled = select(Artifact.document_id).where(
        Artifact.review == Review.APPROVED, col(Artifact.type).in_(list(INDEXED_TYPES))
    )
    return list(
        session.exec(
            select(Document.id).where(not_archived(), col(Document.id).not_in(distilled))
        ).all()
    )


# --- Documents ------------------------------------------------------------------------


def all_documents(session: Session) -> Iterable[Document]:
    """What the index holds: every document on the shelf (archived ones are purged)."""
    return session.exec(
        select(Document).where(not_archived()).order_by(col(Document.created_at))
    ).all()
