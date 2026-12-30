"""One question a day, inside the digest (docs/DISCOVERY.md §12).

today's question: a card that is due → else a paper of an earlier digest never asked about
  → else today's first paper, as a guess before reading
your answer → `grade_answer` job → grade-answer → verdict, feedback, gap
  → the paper's card is scheduled by the verdict, and the gap steers the next digests (`gaps`)
"""

import uuid
from datetime import datetime, time
from typing import Any

from sqlmodel import Session, col, select

from app.discovery.application import cards
from app.discovery.application.reports import OVERVIEW
from app.discovery.application.skillrun import Metered, discovery_skill, run_skill, version_tag
from app.discovery.domain.vocabulary import AnswerVerdict, DiscoveryStage, QuestionKind
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.application.model_runner import ModelRunner, OutputError
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind, JobState
from app.models import (
    DiscoveryAnswer,
    DiscoveryCard,
    DiscoveryPaper,
    DiscoveryPick,
    DiscoveryRun,
    Job,
)
from app.schemas.discovery import AnswerPublic, AnswerState, DigestQuestion, Gap
from app.shared.errors import InvalidInputError, NotFoundError

SKILL_NAME = "grade-answer"
PRIORITY = 15  # someone looks at the page while this runs
EARLIER_PICKS = 60  # how far back an unasked paper is looked for
RATINGS = {AnswerVerdict.KNEW: 3, AnswerVerdict.PARTLY: 2, AnswerVerdict.MISSED: 1}


# --- Which question ------------------------------------------------------------------


def todays_question(
    session: Session, run: DiscoveryRun | None, now: datetime
) -> DigestQuestion | None:
    """The question for today, or the one you already answered or skipped today."""
    if (given := _answered_today(session, now)) is not None:
        paper = session.get(DiscoveryPaper, given.paper_id)
        return _public(given.kind, given.source_key, given.question, paper, given=given, of=session)
    if (card := _due_card(session, now)) is not None:
        paper = session.get(DiscoveryPaper, card.paper_id)
        return _public(QuestionKind.RECALL, card.source_key, card.prompt, paper)
    if run is None:
        return None
    if (paper := _unasked(session, run)) is not None:
        check = cards.overview_check(paper)
        kind = QuestionKind.RECALL
    else:
        paper = _first_pick(session, run)
        check = cards.overview_check(paper) if paper else None
        kind = QuestionKind.GUESS
    if paper is None or check is None or (kind is QuestionKind.GUESS and _asked(session, paper.id)):
        return None
    return _public(kind, OVERVIEW, check.question, paper)


def _public(
    kind: QuestionKind,
    source_key: str,
    question: str,
    paper: DiscoveryPaper | None,
    *,
    given: DiscoveryAnswer | None = None,
    of: Session | None = None,
) -> DigestQuestion | None:
    if paper is None:
        return None
    return DigestQuestion(
        kind=kind,
        paper_id=paper.id,
        paper_title=paper.title,
        source_key=source_key,
        question=question,
        answer=public(of, given) if given is not None and of is not None else None,
    )


def _answered_today(session: Session, now: datetime) -> DiscoveryAnswer | None:
    start = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
    return session.exec(
        select(DiscoveryAnswer)
        .where(col(DiscoveryAnswer.created_at) >= start)
        .order_by(col(DiscoveryAnswer.created_at).desc())
        .limit(1)
    ).first()


def _due_card(session: Session, now: datetime) -> DiscoveryCard | None:
    return session.exec(
        select(DiscoveryCard)
        .where(col(DiscoveryCard.due) <= now)
        .order_by(col(DiscoveryCard.due), col(DiscoveryCard.id))
        .limit(1)
    ).first()


def _asked(session: Session, paper_id: uuid.UUID) -> bool:
    query = select(DiscoveryAnswer.id).where(DiscoveryAnswer.paper_id == paper_id)
    return session.exec(query.limit(1)).first() is not None


def _unasked(session: Session, run: DiscoveryRun) -> DiscoveryPaper | None:
    """The newest paper of an earlier day's digest with a question, never asked and not on a card
    already: the leading paper of its digest first."""
    rows = session.exec(
        select(DiscoveryPaper)
        .join(DiscoveryPick, col(DiscoveryPick.paper_id) == col(DiscoveryPaper.id))
        .join(DiscoveryRun, col(DiscoveryRun.id) == col(DiscoveryPick.run_id))
        .where(
            DiscoveryRun.run_date < run.run_date,
            DiscoveryRun.stage == DiscoveryStage.DONE,
            col(DiscoveryPaper.overview)["check"].as_string().is_not(None),
            col(DiscoveryPaper.id).not_in(select(DiscoveryAnswer.paper_id)),
            col(DiscoveryPaper.id).not_in(select(DiscoveryCard.paper_id)),
        )
        .order_by(
            col(DiscoveryRun.run_date).desc(),
            col(DiscoveryRun.sequence).desc(),
            col(DiscoveryPick.position),
        )
        .limit(1)
    )
    return rows.first()


def _first_pick(session: Session, run: DiscoveryRun) -> DiscoveryPaper | None:
    return session.exec(
        select(DiscoveryPaper)
        .join(DiscoveryPick, col(DiscoveryPick.paper_id) == col(DiscoveryPaper.id))
        .where(DiscoveryPick.run_id == run.id)
        .order_by(col(DiscoveryPick.position))
        .limit(1)
    ).first()


# --- Your answer ---------------------------------------------------------------------


def give(
    session: Session,
    paper: DiscoveryPaper,
    kind: QuestionKind,
    source_key: str,
    answer: str | None,
) -> DiscoveryAnswer:
    """Store your answer and queue its grade; without one, the question is skipped. Commits."""
    question, expected = _question_of(session, paper, source_key)
    row = DiscoveryAnswer(
        paper_id=paper.id,
        kind=kind,
        source_key=source_key,
        question=question,
        expected=expected,
        answer=answer,
    )
    session.add(row)
    session.flush()
    if answer is None:
        session.commit()
    else:
        queue_grade(session, row)
    session.refresh(row)
    return row


def _question_of(session: Session, paper: DiscoveryPaper, source_key: str) -> tuple[str, str]:
    card = session.exec(
        select(DiscoveryCard).where(
            DiscoveryCard.paper_id == paper.id, DiscoveryCard.source_key == source_key
        )
    ).first()
    if card is not None:
        return card.prompt, card.answer
    check = cards.overview_check(paper) if source_key == OVERVIEW else None
    if check is None:
        raise InvalidInputError("There is no such question about this paper.")
    return check.question, check.answer


def queue_grade(session: Session, row: DiscoveryAnswer) -> Job:
    """Also the retry of a grade that failed. Commits."""
    if row.answer is None:
        raise InvalidInputError("This question was skipped: there is nothing to grade.")
    spec = JobSpec(
        kind=JobKind.GRADE_ANSWER,
        input_hash=str(row.id),
        payload={"answer_id": str(row.id)},
        priority=PRIORITY,
    )
    return enqueue_or_live(session, spec)[0]


def get_answer(session: Session, answer_id: uuid.UUID) -> DiscoveryAnswer:
    if (row := session.get(DiscoveryAnswer, answer_id)) is None:
        raise NotFoundError(f"Answer {answer_id} does not exist.")
    return row


def public(session: Session, row: DiscoveryAnswer) -> AnswerPublic:
    """With its grade, the expected answer and the card's next date."""
    state: AnswerState = "skipped" if row.answer is None else "graded" if row.verdict else "grading"
    error = None
    if state == "grading":
        job = session.exec(
            select(Job)
            .where(Job.kind == JobKind.GRADE_ANSWER, Job.input_hash == str(row.id))
            .order_by(col(Job.created_at).desc())
            .limit(1)
        ).first()
        if job is None or job.state in (JobState.FAILED, JobState.SKIPPED):
            state, error = "failed", (job.error if job else None) or "Its job no longer exists."
    due = session.exec(
        select(DiscoveryCard.due).where(
            DiscoveryCard.paper_id == row.paper_id, DiscoveryCard.source_key == row.source_key
        )
    ).first()
    return AnswerPublic(
        id=row.id,
        state=state,
        error=error,
        answer=row.answer,
        verdict=row.verdict,
        feedback=row.feedback,
        gap=Gap.model_validate(row.gap) if row.gap else None,
        expected=None if state == "grading" else row.expected,
        due=due if row.verdict else None,
    )


# --- The grade -----------------------------------------------------------------------


def run_grade(
    session: Session, answer_id: uuid.UUID, *, runner: ModelRunner
) -> tuple[dict[str, Any], int | None]:
    row = session.get(DiscoveryAnswer, answer_id)
    paper = session.get(DiscoveryPaper, row.paper_id) if row else None
    if row is None or paper is None or row.answer is None:
        raise PermanentJobError("The answer to grade no longer exists.")
    if row.verdict is not None:  # a repeated job must not rate the card twice
        return {"verdict": row.verdict.value}, None
    overview = paper.overview or {}
    skill = discovery_skill(SKILL_NAME)
    inputs = {
        "kind": row.kind.value,
        "question": row.question,
        "expected": row.expected,
        "answer": row.answer,
        "paper": {
            "title": paper.title,
            **{part: overview.get(part) for part in ("takeaway", "idea", "key_result")},
        },
    }
    meter = Metered(runner)
    try:
        output = run_skill(session, skill, inputs, runner=meter)
    except OutputError as exc:
        raise PermanentJobError(f"{SKILL_NAME} gave no usable grade: {exc}") from exc
    row.verdict = AnswerVerdict(output["verdict"])
    row.feedback, row.gap, row.version = output["feedback"], output["gap"], version_tag(skill)
    session.add(row)
    session.flush()
    _schedule(session, paper, row, row.verdict)
    session.commit()
    return {"verdict": row.verdict.value, "gap": bool(row.gap)}, meter.tokens


def _schedule(
    session: Session, paper: DiscoveryPaper, row: DiscoveryAnswer, verdict: AnswerVerdict
) -> None:
    """Keep the point as a card. What you recalled is rated by the verdict; a guess before reading
    says nothing about memory, so that card first comes back tomorrow."""
    card = cards.keep(session, paper, row.source_key, prompt=row.question, answer=row.expected)
    if row.kind is QuestionKind.RECALL:
        cards.review(card, RATINGS[verdict])
        session.add(card)
