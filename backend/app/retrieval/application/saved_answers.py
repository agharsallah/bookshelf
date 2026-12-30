"""Search answers you keep. They are found again by their words, and never used as evidence for
another answer: a mistake in one would then cite itself.
"""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlmodel import Session, col, func, select

from app.db.sql import WORD_SHARE
from app.discovery.domain.vocabulary import ReportProblem
from app.distillation.domain.bodies import iter_objects
from app.models import SavedAnswer
from app.retrieval.application.refs import snippet
from app.retrieval.domain.parts import block_text
from app.schemas.saved_answer import SaveAnswerRequest
from app.schemas.search import AnswerHit
from app.shared.errors import InvalidInputError, NotFoundError

ENOUGH_WORDS = 0.6
_FIND = f"""
    select a.id from saved_answers a
    where a.problem is distinct from 'wrong'
      and {WORD_SHARE.format(words="a.words")} >= :enough
    order by {WORD_SHARE.format(words="a.words")} desc,
      ts_rank(a.words, plainto_tsquery('english', :q), 1) desc, a.created_at desc, a.id
    limit :cap
"""  # noqa: S608  (constant fragments)


def save(session: Session, request: SaveAnswerRequest) -> SavedAnswer:
    """Keep an answer; the same one twice is kept once."""
    from app.retrieval.application.answer import (
        shape_problems,  # imports qdrant_client: not at start
    )

    if problems := shape_problems({"blocks": request.blocks}):
        raise InvalidInputError(f"Not an answer: {problems[0]}", field="body.blocks")
    cited = _cites(request.blocks)
    if lost := sorted(cited - request.sources.keys()):
        raise InvalidInputError(f"No source for {lost[0]}.", field="body.sources")
    twin = session.exec(
        select(SavedAnswer).where(
            SavedAnswer.question == request.question, SavedAnswer.blocks == request.blocks
        )
    ).first()
    if twin is not None:
        return twin
    row = SavedAnswer(
        question=request.question,
        blocks=request.blocks,
        sources={k: s.model_dump(mode="json") for k, s in request.sources.items() if k in cited},
        model=request.model,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _cites(blocks: list[dict[str, Any]]) -> set[str]:
    return {
        cite
        for obj in iter_objects(blocks)
        if isinstance(obj.get("cites"), list)
        for cite in obj["cites"]
    }


def page(session: Session, *, limit: int, offset: int) -> tuple[Sequence[SavedAnswer], int]:
    total = session.exec(select(func.count()).select_from(SavedAnswer)).one()
    newest = (col(SavedAnswer.created_at).desc(), col(SavedAnswer.id))
    return session.exec(
        select(SavedAnswer).order_by(*newest).limit(limit).offset(offset)
    ).all(), total


def get(session: Session, answer_id: uuid.UUID) -> SavedAnswer:
    if (row := session.get(SavedAnswer, answer_id)) is None:
        raise NotFoundError(f"Saved answer {answer_id} does not exist.")
    return row


def mark(
    session: Session, answer_id: uuid.UUID, problem: ReportProblem | None, note: str
) -> SavedAnswer:
    row = get(session, answer_id)
    row.problem, row.note = problem, note
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def forget(session: Session, answer_id: uuid.UUID) -> None:
    session.delete(get(session, answer_id))
    session.commit()


def find(session: Session, q: str, *, limit: int) -> list[AnswerHit]:
    params = {"q": q, "enough": ENOUGH_WORDS, "cap": limit}
    ids = [row[0] for row in session.execute(text(_FIND), params)]
    rows = {r.id: r for r in session.exec(select(SavedAnswer).where(col(SavedAnswer.id).in_(ids)))}
    return [
        AnswerHit(
            id=i,
            question=rows[i].question,
            snippet=snippet(block_text(rows[i].blocks)),
            created_at=rows[i].created_at,
        )
        for i in ids
        if i in rows
    ]
