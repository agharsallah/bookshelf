"""One queue of what is due (ARCHITECTURE.md, reviews): items about your books and the cards of
Discover's papers, which are not documents and so live in a table of their own.

An id belongs to one or the other, so revealing and rating need no hint of which.
"""

import uuid
from datetime import datetime

from sqlmodel import Session

from app.discovery.application import cards
from app.models import DiscoveryCard
from app.models._columns import utcnow
from app.schemas.review import DueCard, DueCards, Rated, Revealed, ReviewPaper
from app.study.application import reviews


def due(session: Session, *, limit: int, now: datetime | None = None) -> DueCards:
    """Everything due, most overdue first."""
    at = now or utcnow()
    items, of_books = reviews.due_items(session, before=at, limit=limit)
    waiting = [DueCard.from_due(d) for d in items]
    waiting += [
        DueCard(
            id=card.id,
            document=None,
            paper=ReviewPaper(id=card.paper_id, title=title),
            anchor=None,
            source="paper",
            prompt=card.prompt,
            due=card.due,
        )
        for card, title in cards.due_cards(session, limit=limit, now=at)
    ]
    waiting.sort(key=lambda c: (c.due, str(c.id)))
    return DueCards(items=waiting[:limit], total=of_books + cards.count_due(session, at))


def reveal(session: Session, item_id: uuid.UUID, answer: str) -> Revealed:
    if (card := session.get(DiscoveryCard, item_id)) is not None:
        reviews.attempt(answer)
        return Revealed(id=card.id, anchor=None, answer=[{"text": card.answer, "cites": []}])
    item = reviews.reveal(session, item_id, answer)
    return Revealed(id=item.id, anchor=item.anchor, answer=item.answer)


def rate(session: Session, item_id: uuid.UUID, rating: int, answer: str) -> Rated:
    if session.get(DiscoveryCard, item_id) is not None:
        reviews.attempt(answer)
        card = cards.rate(session, item_id, rating)
        return Rated(id=card.id, due=card.due, last_rating=rating)
    item = reviews.rate(session, item_id, rating, answer)
    return Rated(id=item.id, due=item.due, last_rating=item.last_rating or rating)
