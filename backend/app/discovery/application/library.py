"""What the Discover pages ask for: today, past runs, the best of the last months, saved
papers, and the interests with their proposal."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Text, cast, or_
from sqlmodel import Session, col, func, select

from app.db.derived import derived
from app.discovery.application import proven as proven_view
from app.discovery.application.cards import count_due
from app.discovery.application.profile import get_interests, get_profile, is_set_up
from app.discovery.application.quiz import todays_question
from app.discovery.application.runs import latest_run, local_today
from app.discovery.application.views import detail, papers_public, progress
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.schedule import next_run_at
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, DiscoveryStage
from app.distillation.application.job_requests import enqueue_or_live
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind
from app.models import (
    DiscoveryFeedback,
    DiscoveryPaper,
    DiscoveryPick,
    DiscoveryProfile,
    DiscoveryRun,
    Job,
)
from app.schemas.discovery import (
    DiscoveryPaperPublic,
    InterestsProposal,
    InterestsPublic,
    ProvenPaper,
    RunDetail,
    TodayPublic,
)
from app.shared.errors import NotFoundError

_NEWEST = (col(DiscoveryRun.run_date).desc(), col(DiscoveryRun.sequence).desc())


def get_run(session: Session, run_id: uuid.UUID) -> DiscoveryRun:
    if (run := session.get(DiscoveryRun, run_id)) is None:
        raise NotFoundError(f"Discover run {run_id} does not exist.")
    return run


def get_paper(session: Session, paper_id: uuid.UUID) -> DiscoveryPaper:
    if (paper := session.get(DiscoveryPaper, paper_id)) is None:
        raise NotFoundError(f"Discover paper {paper_id} does not exist.")
    return paper


def _digest(session: Session, run: DiscoveryRun) -> RunDetail:
    session.refresh(run)  # read again here: the digest is kept until what it reads changes
    return detail(session, run)


def today(session: Session, now: datetime) -> TodayPublic:
    """The newest finished run with papers; `live` is a newer one without papers to show yet:
    in progress, failed, or finished with nothing good enough."""
    picked = select(DiscoveryPick.run_id)
    shown = session.exec(
        select(DiscoveryRun)
        .where(DiscoveryRun.stage == DiscoveryStage.DONE, col(DiscoveryRun.id).in_(picked))
        .order_by(*_NEWEST)
        .limit(1)
    ).first()
    newest = latest_run(session)
    live = newest if newest and (shown is None or newest.id != shown.id) else None
    return TodayPublic(
        run=derived(session, ("digest", shown.id), lambda: _digest(session, shown))
        if shown
        else None,
        live=progress(session, live) if live else None,
        next_run_at=next_run_at(get_interests(session), newest.run_date if newest else None, now)
        if is_set_up(session, newest)
        else None,
        cards_due=count_due(session, now),
        question=todays_question(session, shown, now),
    )


def search_runs(
    session: Session, q: str | None, *, limit: int, offset: int
) -> tuple[Sequence[DiscoveryRun], int]:
    """Newest first; every word of `q` must be in the digest, or in one paper's title or
    overview."""
    query = select(DiscoveryRun)
    for word in (q or "").split():
        pattern = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        papers = (
            select(DiscoveryPick.run_id)
            .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryPick.paper_id))
            .where(
                or_(
                    col(DiscoveryPaper.title).ilike(pattern),
                    cast(DiscoveryPaper.overview, Text).ilike(pattern),
                )
            )
        )
        query = query.where(
            or_(cast(DiscoveryRun.digest, Text).ilike(pattern), col(DiscoveryRun.id).in_(papers))
        )
    total = session.exec(select(func.count()).select_from(query.subquery())).one()
    return session.exec(query.order_by(*_NEWEST).limit(limit).offset(offset)).all(), int(total)


def proven(
    session: Session, months: int, topic: str | None, *, limit: int, offset: int
) -> tuple[list[ProvenPaper], int]:
    ranked, total = proven_view.best_of(
        session, months=months, topic=topic, limit=limit, offset=offset, today=local_today()
    )
    ids = [r.paper_id for r in ranked]
    papers = session.exec(select(DiscoveryPaper).where(col(DiscoveryPaper.id).in_(ids))).all()
    public = papers_public(session, papers)
    return [
        ProvenPaper(rank=r.rank, score=r.score, score_parts=dict(r.parts), paper=public[r.paper_id])
        for r in ranked
    ], total


def saved(session: Session, *, limit: int, offset: int) -> tuple[list[DiscoveryPaperPublic], int]:
    query = (
        select(DiscoveryPaper)
        .join(DiscoveryFeedback, col(DiscoveryFeedback.paper_id) == col(DiscoveryPaper.id))
        .where(DiscoveryFeedback.kind == DiscoveryFeedbackKind.SAVE)
    )
    total = session.exec(select(func.count()).select_from(query.subquery())).one()
    newest = (col(DiscoveryFeedback.created_at).desc(), col(DiscoveryPaper.id))
    papers = session.exec(query.order_by(*newest).limit(limit).offset(offset)).all()
    public = papers_public(session, papers)
    return [public[p.id] for p in papers], int(total)


def interests_public(profile: DiscoveryProfile | None) -> InterestsPublic:
    if profile is None:
        return InterestsPublic(interests=DEFAULT_INTERESTS, proposal=None, updated_at=None)
    return InterestsPublic.model_validate(profile, from_attributes=True)


def queue_tune(session: Session) -> Job:
    job, _ = enqueue_or_live(session, JobSpec(kind=JobKind.TUNE_INTERESTS))
    return job


def pending_proposal(session: Session) -> InterestsProposal:
    profile = get_profile(session)
    if profile is None or profile.proposal is None:
        raise NotFoundError("There are no suggested changes to your interests.")
    return InterestsProposal.model_validate(profile.proposal)


def drop_proposal(session: Session) -> None:
    profile = get_profile(session)
    if profile is not None and profile.proposal is not None:
        profile.proposal = None
        session.add(profile)
        session.commit()
