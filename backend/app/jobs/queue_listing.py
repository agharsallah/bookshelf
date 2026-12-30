"""Reading the queue: its jobs, how many there are, and each one's place in line."""

import uuid
from typing import Any

from sqlalchemy import func, text
from sqlmodel import Session, select
from sqlmodel.sql.expression import SelectOfScalar

from app.core.config import get_settings
from app.jobs.steering import (
    BOOK_WAITS,
    FIRST_ORDER,
    KIND_MODE,
    RUN_NOW_PRIORITY,
    book_exempt_kinds,
)
from app.jobs.vocabulary import JobKind, JobState
from app.models import Job


def positions(session: Session) -> dict[uuid.UUID, int]:
    """Each queued job's place in line (1 = next), in `claim()`'s order: runnable jobs
    first, then held ones (a kind on `hold`, a held book, a book outside the focus), then
    jobs still waiting out a retry backoff."""
    rows = session.execute(
        text(
            f"""
            select id, row_number() over (
              order by run_after > now(),
                       (({KIND_MODE} = 'hold' or {BOOK_WAITS}) and priority > :run_now),
                       {FIRST_ORDER}, created_at
            ) as place
            from jobs j where state = 'queued'
            """  # noqa: S608  (constant fragments, values are bound)
        ),
        {"run_now": RUN_NOW_PRIORITY, "book_exempt": book_exempt_kinds(get_settings())},
    ).all()
    return {row[0]: int(row[1]) for row in rows}


def _filtered[Q: SelectOfScalar[Any]](
    query: Q,
    *,
    state: JobState | None,
    kind: JobKind | None,
    document_id: uuid.UUID | None,
) -> Q:
    if state is not None:
        query = query.where(Job.state == state)
    if kind is not None:
        query = query.where(Job.kind == kind)
    if document_id is not None:
        query = query.where(Job.document_id == document_id)
    return query


def count_jobs(
    session: Session,
    *,
    state: JobState | None = None,
    kind: JobKind | None = None,
    document_id: uuid.UUID | None = None,
) -> int:
    query = _filtered(
        select(func.count()).select_from(Job), state=state, kind=kind, document_id=document_id
    )
    return int(session.exec(query).one())


def list_jobs(
    session: Session,
    *,
    state: JobState | None = None,
    kind: JobKind | None = None,
    document_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Job]:
    query = _filtered(select(Job), state=state, kind=kind, document_id=document_id)
    query = query.order_by(Job.created_at.desc()).offset(offset).limit(limit)  # type: ignore[attr-defined]
    return list(session.exec(query))
