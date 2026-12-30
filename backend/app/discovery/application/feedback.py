"""What you did with a paper. Save and dismiss exclude each other."""

from sqlmodel import Session, col, delete

from app.discovery.domain.vocabulary import DiscoveryFeedbackKind as Kind
from app.models import DiscoveryFeedback, DiscoveryPaper

_OPPOSITE = {Kind.SAVE: Kind.DISMISS, Kind.MORE_LIKE_THIS: Kind.DISMISS}


def _remove(session: Session, paper: DiscoveryPaper, kinds: list[Kind]) -> None:
    session.exec(
        delete(DiscoveryFeedback).where(
            col(DiscoveryFeedback.paper_id) == paper.id, col(DiscoveryFeedback.kind).in_(kinds)
        )
    )


def give(session: Session, paper: DiscoveryPaper, kind: Kind) -> None:
    """Record `kind`, dropping what it contradicts; repeating it changes nothing. Commits."""
    against = [_OPPOSITE[kind]] if kind in _OPPOSITE else [Kind.SAVE, Kind.MORE_LIKE_THIS]
    _remove(session, paper, against)
    if session.get(DiscoveryFeedback, (paper.id, kind)) is None:
        session.add(DiscoveryFeedback(paper_id=paper.id, kind=kind))
    session.commit()


def take_back(session: Session, paper: DiscoveryPaper, kind: Kind) -> None:
    _remove(session, paper, [kind])
    session.commit()
