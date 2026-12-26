"""What you chose to remember (docs/DISCOVERY.md §11): one question per card, brought back by the
same FSRS scheduler as the rest of the shelf (`app.services.reviews`).

Papers in a digest are not documents, so their cards cannot be `review_items`, which belong to
one; `app.services.review_queue` puts the two in one queue. A card copies its text: replacing an
explanation does not change what you are learning.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import cast

from fsrs import Card, Rating
from fsrs.card import CardDict
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, delete, func, select

from app.core.errors import NotFoundError
from app.discovery.application.explanations import get_explanation
from app.discovery.application.reports import OVERVIEW
from app.models import DiscoveryCard, DiscoveryPaper
from app.models._columns import utcnow
from app.schemas.discovery import SelfCheck
from app.services.errors import InvalidInputError
from app.services.reviews import scheduler, tomorrow


def remember(session: Session, paper: DiscoveryPaper, explanation_id: uuid.UUID | None) -> None:
    """Keep the overview's point, or an explanation's. You have just read it, so it first comes
    back tomorrow; keeping it twice changes nothing. Commits."""
    if explanation_id is None:
        key, check = OVERVIEW, overview_check(paper)
    else:
        key = str(explanation_id)
        stored = get_explanation(session, paper.id, explanation_id).body.get("check")
        check = SelfCheck.model_validate(stored) if stored else None
    if check is None:
        raise InvalidInputError("There is nothing to ask you about here.")
    keep(session, paper, key, prompt=check.question, answer=check.answer)
    session.commit()


def keep(
    session: Session, paper: DiscoveryPaper, source_key: str, *, prompt: str, answer: str
) -> DiscoveryCard:
    """The card of this point, made now if there is none. Does not commit."""
    due = tomorrow()
    session.execute(
        insert(DiscoveryCard.__table__)  # type: ignore[attr-defined]
        .values(
            id=uuid.uuid4(),
            paper_id=paper.id,
            source_key=source_key,
            prompt=prompt,
            answer=answer,
            card=dict(Card(due=due).to_dict()),
            due=due,
        )
        .on_conflict_do_nothing(index_elements=["paper_id", "source_key"])
    )
    return session.exec(
        select(DiscoveryCard).where(
            DiscoveryCard.paper_id == paper.id, DiscoveryCard.source_key == source_key
        )
    ).one()


def overview_check(paper: DiscoveryPaper) -> SelfCheck | None:
    overview = paper.overview
    if not overview:
        return None
    if overview.get("check"):
        return SelfCheck.model_validate(overview["check"])
    return SelfCheck(  # written before overview-paper@2
        question=f"What did “{paper.title}” find?"[:2000], answer=overview["key_result"]
    )


def forget(session: Session, paper: DiscoveryPaper, explanation_id: uuid.UUID | None) -> None:
    session.exec(
        delete(DiscoveryCard).where(
            col(DiscoveryCard.paper_id) == paper.id,
            col(DiscoveryCard.source_key) == (str(explanation_id) if explanation_id else OVERVIEW),
        )
    )
    session.commit()


def count_due(session: Session, now: datetime | None = None) -> int:
    due = col(DiscoveryCard.due) <= (now or utcnow())
    return session.exec(select(func.count()).select_from(DiscoveryCard).where(due)).one()


def due_cards(
    session: Session, *, limit: int, now: datetime | None = None
) -> Sequence[tuple[DiscoveryCard, str]]:
    """Cards due now, most overdue first, each with its paper's title."""
    return session.exec(
        select(DiscoveryCard, DiscoveryPaper.title)
        .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryCard.paper_id))
        .where(col(DiscoveryCard.due) <= (now or utcnow()))
        .order_by(col(DiscoveryCard.due), col(DiscoveryCard.id))
        .limit(limit)
    ).all()


def get_card(session: Session, card_id: uuid.UUID) -> DiscoveryCard:
    if (card := session.get(DiscoveryCard, card_id)) is None:
        raise NotFoundError(f"Card {card_id} does not exist.")
    return card


def rate(
    session: Session, card_id: uuid.UUID, rating: int, *, now: datetime | None = None
) -> DiscoveryCard:
    """Schedule the card's return by how well you knew it. Commits."""
    row = get_card(session, card_id)
    review(row, rating, now=now)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def review(row: DiscoveryCard, rating: int, *, now: datetime | None = None) -> None:
    state = Card.from_dict(cast(CardDict, row.card))
    card, _ = scheduler().review_card(state, Rating(rating), review_datetime=now or utcnow())
    row.card, row.due, row.last_rating = dict(card.to_dict()), card.due, rating
