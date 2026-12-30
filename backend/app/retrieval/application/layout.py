"""Rebuild the index once after its layout changes.

Points are only rewritten when their document is embedded again, so an upgrade that cuts or
weighs texts differently would reach old books late or never. `INDEX_LAYOUT` numbers the
layout; when the API starts with another number stored, it queues one whole-index `embed`
job. That job re-embeds only the points whose text changed.
"""

import logging

from sqlmodel import Session, select

from app.db.session import get_engine
from app.jobs import queue
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind
from app.models import Document
from app.settings.application.index_layout import index_layout, set_index_layout

logger = logging.getLogger(__name__)

INDEX_LAYOUT = 2  # 2: long artifacts are indexed in parts (`parts`)


def queue_rebuild_if_outdated(session: Session) -> bool:
    """Queue the rebuild when the stored layout is not this one; whether it did."""
    if index_layout(session) == INDEX_LAYOUT:
        return False
    outdated = session.exec(select(Document.id).limit(1)).first() is not None
    if outdated:
        spec = JobSpec(kind=JobKind.EMBED, input_hash=f"layout:{INDEX_LAYOUT}")
        queue.enqueue(session, spec)
    set_index_layout(session, INDEX_LAYOUT)
    return outdated


def check_at_start() -> None:
    """`queue_rebuild_if_outdated` for the lifespan: startup never fails on it."""
    try:
        with Session(get_engine()) as session:
            if queue_rebuild_if_outdated(session):
                logger.info("Search index is out of date: a rebuild is queued")
    except Exception as exc:  # the database may not be up yet
        logger.warning("Index layout not checked", extra={"error": str(exc)[:200]})
