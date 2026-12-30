"""Read-side helpers shared by enrich, candidates and watch: the papers on your shelf, their
identifiers, and your latest rating of each.

`ShelfIndex.match` answers "is this work already on the shelf?" by OpenAlex id, DOI or
arXiv id, then by a close title (with years, when both are known, at most one apart).
Snapshots are plain frozen dataclasses, so they stay valid after the session is released
for slow HTTP work.
"""

import uuid
from collections.abc import Iterable

from sqlmodel import Session, col, select

from app.library.domain.vocabulary import Genre
from app.models import Document, PaperMeta, PaperRating
from app.papers.domain.shelf_index import ShelfIndex, ShelfPaper

WATCH_MIN_STARS = 4  # papers you rated this high are watched and seed "similar"


def load_shelf(session: Session) -> ShelfIndex:
    """Every `genre = paper` document with its `paper_meta` identifiers (if any)."""
    rows = session.exec(
        select(Document, PaperMeta)
        .join(PaperMeta, col(PaperMeta.document_id) == col(Document.id), isouter=True)
        .where(Document.genre == Genre.PAPER)
        .order_by(col(Document.created_at), col(Document.id))
    ).all()
    return ShelfIndex(
        papers=tuple(
            ShelfPaper(
                document_id=document.id,
                title=document.title,
                year=(meta.year if meta and meta.year else None) or document.year,
                openalex_id=meta.openalex_id if meta else None,
                doi=meta.doi if meta else None,
                arxiv_id=meta.arxiv_id if meta else None,
                abstract=meta.abstract if meta else None,
            )
            for document, meta in rows
        )
    )


def latest_ratings(
    session: Session, document_ids: Iterable[uuid.UUID] | None = None
) -> dict[uuid.UUID, int]:
    """Your latest stars per document (ratings are append-only; the newest wins)."""
    query = select(PaperRating).order_by(
        col(PaperRating.document_id),
        col(PaperRating.created_at).desc(),
        col(
            PaperRating.id
        ).desc(),  # the same tie-break as the shelf (papers.application.paper_shelf)
    )
    if document_ids is not None:
        query = query.where(col(PaperRating.document_id).in_(list(document_ids)))
    latest: dict[uuid.UUID, int] = {}
    for rating in session.exec(query):
        latest.setdefault(rating.document_id, rating.stars)
    return latest


def watched(ratings: dict[uuid.UUID, int]) -> list[uuid.UUID]:
    """Documents whose latest rating is at least `WATCH_MIN_STARS`, in a stable order."""
    return sorted(d for d, stars in ratings.items() if stars >= WATCH_MIN_STARS)
