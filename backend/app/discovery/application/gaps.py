"""Ideas your answers showed you do not have yet, which steer the next digests
(docs/DISCOVERY.md §12)."""

from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.discovery.domain.focus import Gap
from app.discovery.domain.vocabulary import AnswerVerdict
from app.models import DiscoveryAnswer
from app.models._columns import utcnow

GAP_DAYS = 21  # then the digest has had its chances
MAX_GAPS = 3  # a few at a time: more would take the digest over


def open_gaps(session: Session, now: datetime | None = None) -> list[Gap]:
    """The newest gaps, unless you have answered the same question well since."""
    since = (now or utcnow()) - timedelta(days=GAP_DAYS)
    rows = session.exec(
        select(DiscoveryAnswer)
        .where(col(DiscoveryAnswer.created_at) >= since, col(DiscoveryAnswer.verdict).is_not(None))
        .order_by(col(DiscoveryAnswer.created_at).desc(), col(DiscoveryAnswer.id))
    )
    settled: set[tuple[object, str]] = set()
    concepts: set[str] = set()
    gaps: list[Gap] = []
    for row in rows:
        asked = (row.paper_id, row.source_key)
        if asked in settled:
            continue
        settled.add(asked)  # only the newest answer to a question counts
        if row.verdict is AnswerVerdict.KNEW or not row.gap:
            continue
        gap = Gap(concept=row.gap["concept"], text=row.gap["text"])
        if gap.concept.casefold() not in concepts:
            concepts.add(gap.concept.casefold())
            gaps.append(gap)
    return gaps[:MAX_GAPS]
