"""Discover (docs/DISCOVERY.md §7): digests, the best of the last months, your interests.

Reads are open; writes need the API key and slow work answers `202`.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AfterValidator

from app.api.deps import LimitDep, OffsetDep, SessionDep
from app.api.encoded import kept
from app.core.security import require_api_key
from app.discovery.application import feedback, library, news
from app.discovery.application.profile import get_profile, save_interests, update_interests
from app.discovery.application.runs import start_run
from app.discovery.application.shelf import deep_read
from app.discovery.application.views import detail, paper_public, progress, summaries
from app.discovery.domain.interests import known_period
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, DiscoveryTrigger
from app.schemas.common import Page
from app.schemas.discovery import (
    DiscoveryPaperPublic,
    FeedbackCreate,
    InterestsPublic,
    InterestsUpdate,
    ProvenPaper,
    RunDetail,
    RunProgress,
    RunSummary,
    TodayPublic,
)
from app.schemas.job import JobPublic

router = APIRouter(prefix="/discovery", tags=["discovery"])
KEY = [Depends(require_api_key)]


@router.get("/today", response_model=TodayPublic, summary="The newest digest and any live run")
def today(session: SessionDep) -> TodayPublic:
    return library.today(session, datetime.now().astimezone())


@router.get("/runs", response_model=Page[RunSummary], summary="Past digests, newest first")
def list_runs(
    session: SessionDep,
    q: Annotated[
        str | None, Query(max_length=200, description="Words in a digest or its papers.")
    ] = None,
    limit: LimitDep = 20,
    offset: OffsetDep = 0,
) -> Page[RunSummary]:
    rows, total = library.search_runs(session, q, limit=limit, offset=offset)
    return Page(items=summaries(session, rows), total=total, limit=limit, offset=offset)


@router.post(
    "/runs",
    response_model=RunProgress,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Start the day's run, or find more papers",
    description="The first run of a day is its digest; later ones deliver the next best papers. "
    "A run in progress is returned as it is, and a failed run of today resumes.",
)
def create_run(session: SessionDep) -> RunProgress:
    run, _ = start_run(session, DiscoveryTrigger.MANUAL)
    return progress(session, run)


@router.get("/runs/{run_id}", response_model=RunDetail, summary="One digest and how it was made")
@kept
def get_run(run_id: uuid.UUID, session: SessionDep) -> RunDetail:
    return detail(session, library.get_run(session, run_id))


@router.get(
    "/runs/{run_id}/progress",
    response_model=RunProgress,
    summary="What a run is doing now",
    description="Small enough to ask every few seconds while a run is live.",
)
def get_progress(run_id: uuid.UUID, session: SessionDep) -> RunProgress:
    return progress(session, library.get_run(session, run_id))


@router.post(
    "/runs/{run_id}/news",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Write only the news of today's digest",
    description="Queues `refresh_news`. The papers stay as they are; news it already has is "
    "replaced when the new page is ready.",
)
def refresh_news(run_id: uuid.UUID, session: SessionDep) -> JobPublic:
    return JobPublic.model_validate(news.ask(session, library.get_run(session, run_id)))


@router.get(
    "/proven",
    response_model=Page[ProvenPaper],
    summary="The best of the last months",
    description="Well-cited papers for their age, ranked from stored data. Papers a digest "
    "already delivered stay in the list, marked by `delivered_on`.",
)
def list_proven(
    session: SessionDep,
    months: Annotated[
        int, AfterValidator(known_period), Query(description="1, 3, 6, 12 or 24.")
    ] = 12,
    topic: Annotated[str | None, Query(max_length=80)] = None,
    limit: LimitDep = 20,
    offset: OffsetDep = 0,
) -> Page[ProvenPaper]:
    items, total = library.proven(session, months, topic, limit=limit, offset=offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/saved", response_model=Page[DiscoveryPaperPublic], summary="Papers you saved")
def list_saved(
    session: SessionDep, limit: LimitDep = 20, offset: OffsetDep = 0
) -> Page[DiscoveryPaperPublic]:
    items, total = library.saved(session, limit=limit, offset=offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/papers/{paper_id}/feedback",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Save, dismiss, or ask for more like it",
)
def give_feedback(
    paper_id: uuid.UUID, body: FeedbackCreate, session: SessionDep
) -> DiscoveryPaperPublic:
    paper = library.get_paper(session, paper_id)
    feedback.give(session, paper, body.kind)
    return paper_public(session, paper)


@router.delete(
    "/papers/{paper_id}/feedback/{kind}",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Take feedback back",
)
def take_feedback_back(
    paper_id: uuid.UUID, kind: DiscoveryFeedbackKind, session: SessionDep
) -> DiscoveryPaperPublic:
    paper = library.get_paper(session, paper_id)
    feedback.take_back(session, paper, kind)
    return paper_public(session, paper)


@router.post(
    "/papers/{paper_id}/shelf",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Deep read: put the paper on the shelf",
    description="Queues `paper_fetch`, then the paper pipeline. `409` when it is already on "
    "the shelf, `422` without an open-access PDF.",
)
def read_deeply(paper_id: uuid.UUID, session: SessionDep) -> JobPublic:
    return JobPublic.model_validate(deep_read(session, library.get_paper(session, paper_id)))


@router.get("/interests", response_model=InterestsPublic, summary="What you want to read")
def read_interests(session: SessionDep) -> InterestsPublic:
    return library.interests_public(get_profile(session))


@router.patch(
    "/interests", response_model=InterestsPublic, dependencies=KEY, summary="Change interests"
)
def patch_interests(body: InterestsUpdate, session: SessionDep) -> InterestsPublic:
    return library.interests_public(update_interests(session, body.interests))


@router.post(
    "/interests/tune",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Suggest changes from your feedback",
)
def tune(session: SessionDep) -> JobPublic:
    return JobPublic.model_validate(library.queue_tune(session))


@router.post(
    "/interests/proposal/accept",
    response_model=InterestsPublic,
    dependencies=KEY,
    summary="Apply the suggested changes",
)
def accept_proposal(session: SessionDep) -> InterestsPublic:
    proposed = library.pending_proposal(session)
    return library.interests_public(save_interests(session, proposed.interests))


@router.delete(
    "/interests/proposal",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=KEY,
    summary="Drop the suggested changes",
)
def drop_proposal(session: SessionDep) -> Response:
    library.drop_proposal(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
