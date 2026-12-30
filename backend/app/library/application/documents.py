"""Document queries and edits: lookup by id or slug, filtered listing with aggregate
pipeline stats (a fixed number of grouped queries per page, never one per row),
metadata edits, deletion, and the outline override."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import case, func, null
from sqlmodel import Session, col, select
from sqlmodel.sql.expression import SelectOfScalar

from app.audio.infrastructure import store as audio_store
from app.core.config import get_settings
from app.db.sql import contains_pattern
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.domain.hashing import input_hash
from app.distillation.domain.vocabulary import Review
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind, JobState
from app.library.application import catalogue
from app.library.application.blurbs import blurbs
from app.library.domain.vocabulary import LEAF_KINDS, DocumentStatus, Genre, NodeKind
from app.library.infrastructure import library_folder as library
from app.library.infrastructure.media import prune_document_media
from app.models import Artifact, Document, Job, Node, Note
from app.models.document import not_archived
from app.settings.application import app_settings
from app.shared.errors import ConflictError, InvalidInputError, NotFoundError

PURGE = "purge"  # `embed` job payload key: a deleted or archived document to drop from search


def get_document(session: Session, ref: str) -> Document:
    """Look a document up by uuid or by slug."""
    document: Document | None
    try:
        document = session.get(Document, uuid.UUID(ref))
    except ValueError:
        document = session.exec(select(Document).where(Document.slug == ref)).first()
    if document is None:
        raise NotFoundError(f"Document {ref} does not exist.")
    return document


@dataclass(frozen=True, slots=True)
class DocumentFilters:
    tag: str | None = None
    status: DocumentStatus | None = None
    author: str | None = None
    q: str | None = None
    genre: Genre | None = None
    ids: Sequence[uuid.UUID] | None = None  # a collection's members; empty matches nothing
    archived: bool = False  # the archived documents instead of the shelf


def _filtered[Q: SelectOfScalar[Any]](query: Q, filters: DocumentFilters) -> Q:
    query = query.where(~not_archived() if filters.archived else not_archived())
    if filters.tag:
        query = query.where(col(Document.tags).contains([filters.tag]))
    if filters.status:
        query = query.where(Document.status == filters.status)
    if filters.genre:
        query = query.where(Document.genre == filters.genre)
    if filters.ids is not None:
        query = query.where(col(Document.id).in_(filters.ids))
    if filters.author:
        authors = func.array_to_string(col(Document.authors), " ")
        query = query.where(authors.ilike(contains_pattern(filters.author), escape="\\"))
    if filters.q:
        query = query.where(col(Document.title).ilike(contains_pattern(filters.q), escape="\\"))
    return query


def list_documents(
    session: Session, filters: DocumentFilters, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    """One page of documents, newest first, and the total match count."""
    total = session.exec(_filtered(select(func.count()).select_from(Document), filters)).one()
    page = _filtered(select(Document), filters).order_by(
        col(Document.created_at).desc(), col(Document.id)
    )
    return list(session.exec(page.offset(offset).limit(limit))), int(total)


@dataclass(slots=True)
class DocumentStats:
    chapters: int = 0
    blocks: int = 0
    figures: int = 0
    notes: int = 0
    artifacts: dict[str, int] = field(default_factory=dict)
    latest_job: Job | None = None
    blurb: str | None = None
    catalogue: dict[str, Any] | None = None


def document_stats(session: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, DocumentStats]:
    """Node, note, artifact, latest-job, blurb and library-card stats for many documents in
    seven queries."""
    stats = {doc_id: DocumentStats() for doc_id in ids}
    if not ids:
        return stats

    def count_where(condition: Any) -> Any:
        return func.count(case((condition, 1)))

    node_rows = session.exec(
        select(
            Node.document_id,
            count_where(Node.kind == NodeKind.CHAPTER),
            count_where(col(Node.kind).in_(LEAF_KINDS)),
            count_where(Node.kind == NodeKind.FIGURE),
        )
        .where(col(Node.document_id).in_(ids))
        .group_by(col(Node.document_id))
    )
    for doc_id, chapters, blocks, figures in node_rows:
        stats[doc_id].chapters, stats[doc_id].blocks, stats[doc_id].figures = (
            chapters,
            blocks,
            figures,
        )

    note_rows = session.exec(
        select(Note.document_id, func.count())
        .where(col(Note.document_id).in_(ids))
        .group_by(col(Note.document_id))
    )
    for doc_id, notes in note_rows:
        stats[doc_id].notes = notes

    artifact_rows = session.exec(
        select(Artifact.document_id, Artifact.review, func.count())
        .where(col(Artifact.document_id).in_(ids))
        .group_by(col(Artifact.document_id), col(Artifact.review))
    )
    for doc_id, review, count in artifact_rows:
        stats[doc_id].artifacts[Review(review).value] = count

    latest = session.exec(
        select(Job)
        .where(col(Job.document_id).in_(ids))
        .distinct(col(Job.document_id))
        .order_by(col(Job.document_id), col(Job.created_at).desc())
    )
    for job in latest:
        assert job.document_id is not None  # noqa: S101 - filtered above
        stats[job.document_id].latest_job = job

    for doc_id, blurb in blurbs(session, ids).items():
        stats[doc_id].blurb = blurb
    for doc_id, card in catalogue.cards(session, ids).items():
        stats[doc_id].catalogue = card
    return stats


def job_summary(session: Session, document_id: uuid.UUID) -> dict[JobKind, dict[JobState, int]]:
    rows = session.exec(
        select(Job.kind, Job.state, func.count())
        .where(Job.document_id == document_id)
        .group_by(col(Job.kind), col(Job.state))
    )
    summary: dict[JobKind, dict[JobState, int]] = defaultdict(dict)
    for kind, state, count in rows:
        summary[JobKind(kind)][JobState(state)] = count
    return dict(summary)


_EDITABLE = frozenset({"title", "authors", "year", "tags", "language", "genre", "category"})
# `documents.meta` key: set when a human chose the genre, so detection never overrides it.
GENRE_SOURCE = "genre_source"


def human_genre_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """`meta` marked as carrying a human-chosen genre (a new dict: jsonb needs reassigning)."""
    return {**meta, GENRE_SOURCE: "human"}


def update_document(session: Session, document: Document, changes: dict[str, Any]) -> Document:
    """Apply metadata edits: title, authors, year, tags, language, genre and category."""
    unknown = set(changes) - _EDITABLE
    if unknown:
        raise InvalidInputError(f"Not editable: {', '.join(sorted(unknown))}.")
    if "tags" in changes:
        changes["tags"] = list(dict.fromkeys(changes["tags"]))  # dedupe, keep order
    if "category" in changes:
        changes["category"] = catalogue.shelf_spelling(
            session, changes["category"], exclude=document.id
        )
    if "genre" in changes:
        document.meta = human_genre_meta(document.meta)
    for name, value in changes.items():
        setattr(document, name, value)
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


def delete_document(session: Session, document: Document, *, remove_original: bool = False) -> None:
    """Delete the row; nodes, notes, artifacts and jobs cascade. The original file in
    `library/` is kept unless `remove_original` (it can be ingested again later).

    Derived stores follow (D1): the document's part of the idea graph (its concept links'
    and diagram seeds' edges, and concepts only they kept alive) is withdrawn in the same
    transaction, and its search points, which live outside Postgres, are purged by an
    `embed` job without a document (so it survives the cascade). Its narrations and media
    (figure crops, cover), on disk, go with it.
    """
    from app.graph.application import (
        pipeline as graph,  # the graph imports services; keep this one-way
    )
    from app.papers.application.materialize import drop_document_claim_edges

    settings = get_settings()
    # Resolved before the row goes, so a path that escapes the library fails the delete.
    original = library.original_file(settings.library_dir, document) if remove_original else None
    document_id, slug = document.id, document.slug
    drop_document_claim_edges(session, document_id)  # claim edges have no foreign key
    session.delete(document)
    session.flush()  # the cascade is gone before the graph is re-synced without it
    graph.refresh_document(session, document_id)  # commits the delete with the withdrawal
    app_settings.forget_document(session, document_id)  # never focus on a book that is gone
    enqueue_or_live(session, purge_job(document_id))
    audio_store.remove_document(settings.audio_dir, document_id)  # its narrations
    prune_document_media(settings.media_dir, slug, referenced=())  # its crops and cover
    if original is not None:
        original.unlink(missing_ok=True)


def purge_job(document_id: uuid.UUID) -> JobSpec:
    """The `embed` job that drops a deleted (or archived) document's points from search."""
    return JobSpec(
        kind=JobKind.EMBED, input_hash=f"purge:{document_id}", payload={PURGE: str(document_id)}
    )


def outline_job(document: Document, chapters: list[dict[str, Any]]) -> JobSpec:
    """The forced re-parse for an outline override. Its `input_hash` comes from the
    override, so it is a new job even while another parse of the document is live (that
    one would miss the override; the parse handler discards its stale result)."""
    return JobSpec(
        kind=JobKind.PARSE,
        document_id=document.id,
        input_hash=input_hash("outline-override", "1", {"chapters": chapters}),
        payload={"force": True},
    )


def set_outline(
    session: Session, document: Document, chapters: list[dict[str, Any]]
) -> tuple[Job, bool]:
    """Store (or, with `[]`, clear) the outline override and queue a forced re-parse.

    Pages are checked against `page_count` when it is known (the shape and ordering rules
    are the parser's own, `app.schemas.outline`). Returns the parse job and whether an
    identical live job (same override) was reused.
    """
    if document.page_count is not None:
        for chapter in chapters:
            sections = chapter.get("sections") or []
            last = max(
                chapter["page_from"],
                chapter.get("page_to") or 0,
                *(section["page_from"] for section in sections),
            )
            if last > document.page_count:
                raise InvalidInputError(
                    f"'{chapter['title']}' reaches page {last}, "
                    f"but the document has {document.page_count} pages.",
                    field="body.chapters",
                )
    # `null()`: SQL NULL, not a JSON `null` value, so "no override" reads the same in SQL.
    document.outline_override = chapters or null()  # type: ignore[assignment]
    session.add(document)
    session.flush()
    return enqueue_or_live(session, outline_job(document, chapters))


def confirm_outline(session: Session, document: Document) -> list[Job]:
    """A human accepts the guessed outline as is: `needs_review` → `parsed`, and the
    pipeline starts (§7 "human fixes outline"). Returns the jobs it queued."""
    from app.distillation.application import (
        orchestrator,  # the pipeline imports services; keep this one-way
    )

    if document.status is not DocumentStatus.NEEDS_REVIEW:
        raise ConflictError(
            f"Only a document whose outline needs review can be confirmed "
            f"(this one is {document.status.value}).",
            details=[{"field": "status", "status": document.status.value}],
        )
    document.status = DocumentStatus.PARSED
    session.add(document)
    session.commit()
    return orchestrator.on_document_parsed(session, document)


def resume(
    session: Session, document: Document, *, max_runs: int | None, default: int
) -> list[Job]:
    """Lift a run-ceiling pause (§14) and requeue what it stopped."""
    from app.distillation.application import (
        ceiling,  # the pipeline imports services; keep this one-way
    )
    from app.distillation.application.execution import SKILL_JOB_KINDS

    return ceiling.resume(session, document, SKILL_JOB_KINDS, default=default, max_runs=max_runs)
