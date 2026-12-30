"""Attention, minute by minute: what the browser's attention clock reports (`POST /activity`).

Each report is seconds counted on one surface, at one place, within one minute. Reports for
the same minute and place add up, and a row never holds more than the minute it covers.
Reports older than `MAX_AGE` or from the future are refused: the clock flushes within a
minute, so anything else is a bad clock, not a late report. A report naming a document that
no longer exists is dropped (a book deleted while its page was open), not an error.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import ActivityMinute, Document
from app.study.domain.attention import MINUTE_SECONDS, Report, check_time, merge


def _resolve(session: Session, refs: Iterable[str]) -> dict[str, uuid.UUID]:
    """Each ref (uuid or slug) to its document id; refs to no document are left out."""
    refs = set(refs)
    if not refs:
        return {}
    ids: set[uuid.UUID] = set()
    for ref in refs:
        try:
            ids.add(uuid.UUID(ref))
        except ValueError:
            continue
    rows = session.exec(
        select(Document.id, Document.slug).where(
            or_(col(Document.id).in_(ids), col(Document.slug).in_(refs))
        )
    ).all()
    out: dict[str, uuid.UUID] = {}
    for doc_id, slug in rows:
        out[slug] = doc_id
        out[str(doc_id)] = doc_id
    return out


def record(session: Session, reports: Sequence[Report], *, now: datetime | None = None) -> int:
    """Add the reports to their minutes; returns how many rows they touched."""
    check_time(reports, now or datetime.now(UTC))
    merged = merge(reports, _resolve(session, (r.document for r in reports if r.document)))
    if not merged:
        return 0
    table = ActivityMinute.__table__  # type: ignore[attr-defined]
    stmt = insert(table).values(
        [
            {"minute": m, "surface": s.value, "document_id": d, "unit": u, "anchor": a,
             "detail": x, "seconds": seconds}
            for (m, s, d, u, a, x), seconds in merged.items()
        ]
    )  # fmt: skip
    stmt = stmt.on_conflict_do_update(
        constraint="activity_minutes_key",
        set_={"seconds": func.least(MINUTE_SECONDS, table.c.seconds + stmt.excluded.seconds)},
    )
    session.execute(stmt)
    session.commit()
    return len(merged)
