"""What you marked as wrong in the model's texts about a paper (docs/QUALITY.md).

A report keeps the text as it was. It is handed to the skill when that text is written again,
which closes it; until then the text is not used as evidence for an answer.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import update
from sqlmodel import Session, col, select

from app.discovery.domain.vocabulary import ReportProblem
from app.models import DiscoveryExplanation, DiscoveryPaper, DiscoveryReport
from app.models._columns import utcnow
from app.shared.errors import InvalidInputError

# What a report or a review card is about; else it is an explanation's id.
OVERVIEW = "overview"
CONNECTIONS = "connections"
_SAID = {
    ReportProblem.WRONG: "Something in it is wrong.",
    ReportProblem.UNCLEAR: "It is hard to understand.",
    ReportProblem.MISSING: "It leaves out something that matters.",
}


def report(
    session: Session, paper: DiscoveryPaper, source_key: str, problem: ReportProblem, note: str
) -> None:
    """Mark a text as wrong; doing it again replaces what you said. Commits."""
    snapshot, version = _text_of(session, paper, source_key)
    row = _open(session, paper.id, source_key) or DiscoveryReport(
        paper_id=paper.id,
        source_key=source_key,
        problem=problem,
        version=version,
        snapshot=snapshot,
    )
    row.problem, row.note = problem, note
    session.add(row)
    session.commit()


def take_back(session: Session, paper: DiscoveryPaper, source_key: str) -> None:
    if row := _open(session, paper.id, source_key):
        session.delete(row)
        session.commit()


def _text_of(
    session: Session, paper: DiscoveryPaper, source_key: str
) -> tuple[dict[str, Any], str]:
    body: dict[str, Any] | None
    if source_key == OVERVIEW:
        body, version = paper.overview, paper.overview_version
    elif source_key == CONNECTIONS:
        body, version = paper.connections, paper.connections_version
    else:
        try:
            made = session.get(DiscoveryExplanation, uuid.UUID(source_key))
        except ValueError as exc:
            raise InvalidInputError("Nothing has this key.", field="body.source_key") from exc
        own = made if made is not None and made.paper_id == paper.id else None
        body, version = (own.body, own.version) if own else (None, None)
    if body is None:
        raise InvalidInputError("There is no text here to report.", field="body.source_key")
    return body, version or "unknown"


def _open(session: Session, paper_id: uuid.UUID, source_key: str) -> DiscoveryReport | None:
    return session.exec(
        select(DiscoveryReport).where(
            DiscoveryReport.paper_id == paper_id,
            DiscoveryReport.source_key == source_key,
            col(DiscoveryReport.resolved_at).is_(None),
        )
    ).first()


def open_reports(
    session: Session, paper_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[DiscoveryReport]]:
    out: dict[uuid.UUID, list[DiscoveryReport]] = defaultdict(list)
    for row in session.exec(
        select(DiscoveryReport)
        .where(
            col(DiscoveryReport.paper_id).in_(list(paper_ids)),
            col(DiscoveryReport.resolved_at).is_(None),
        )
        .order_by(col(DiscoveryReport.created_at))
    ):
        out[row.paper_id].append(row)
    return out


def correction(session: Session, paper_id: uuid.UUID, source_key: str) -> dict[str, Any]:
    """The skill inputs that carry an open report; empty without one."""
    row = _open(session, paper_id, source_key)
    if row is None:
        return {}
    said = " ".join(s for s in (_SAID[row.problem], row.note) if s)
    return {"correction": said, "previous": row.snapshot}


def resolve(session: Session, paper_id: uuid.UUID, source_key: str) -> None:
    """The text was written again. Commits with the caller."""
    session.execute(
        update(DiscoveryReport)
        .where(
            col(DiscoveryReport.paper_id) == paper_id,
            col(DiscoveryReport.source_key) == source_key,
            col(DiscoveryReport.resolved_at).is_(None),
        )
        .values(resolved_at=utcnow())
    )
