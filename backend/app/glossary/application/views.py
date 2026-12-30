"""What the glossary page shows: every word once, with papers that use it."""

import uuid
from collections import defaultdict

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.glossary.application.texts import all_texts
from app.glossary.infrastructure import store
from app.models import DiscoveryPaper, Document, GlossaryReading, GlossaryUse
from app.schemas.glossary import GlossaryEntry, GlossaryPaper, GlossaryPublic

SHOWN_PAPERS = 3


def _papers(session: Session) -> dict[uuid.UUID, list[GlossaryPaper]]:
    """Per word, the papers that use it, the last read first."""
    rows = session.exec(
        select(
            GlossaryUse.term_id,
            func.coalesce(DiscoveryPaper.title, Document.title),
            DiscoveryPaper.id,
            Document.slug,
        )
        .join(GlossaryReading, col(GlossaryReading.id) == col(GlossaryUse.reading_id))
        .outerjoin(DiscoveryPaper, col(DiscoveryPaper.id) == col(GlossaryReading.paper_id))
        .outerjoin(Document, col(Document.id) == col(GlossaryReading.document_id))
        .order_by(col(GlossaryReading.read_at).desc(), col(GlossaryReading.id))
    ).all()
    out: dict[uuid.UUID, list[GlossaryPaper]] = defaultdict(list)
    for term_id, title, paper_id, slug in rows:
        out[term_id].append(GlossaryPaper(title=title, paper_id=paper_id, slug=slug))
    return out


def glossary(session: Session) -> GlossaryPublic:
    papers = _papers(session)
    return GlossaryPublic(
        entries=[
            GlossaryEntry(
                key=row.key,
                term=row.term,
                names=row.names,
                meaning=row.meaning,
                example=row.example,
                papers=papers[row.id][:SHOWN_PAPERS],
                paper_count=len(papers[row.id]),
            )
            for row in store.terms(session)
        ],
        unread=len(store.unread(session, all_texts(session))),
    )
