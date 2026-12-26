"""Discover, learning (docs/DISCOVERY.md §11): find a paper, have it explained, remember it."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import LimitDep, OffsetDep, SessionDep
from app.api.routes.search import EmbedderDep
from app.core.security import require_api_key
from app.discovery.application import cards, explanations, find, quiz, refresh, reports
from app.discovery.application.library import get_paper
from app.discovery.application.views import paper_public
from app.schemas.common import Page
from app.schemas.discovery import AnswerPublic, DiscoveryPaperPublic
from app.schemas.discovery_learning import (
    AnswerRequest,
    ExplainRequest,
    ExplanationPublic,
    FoundPaper,
    RefreshRequest,
    RememberRequest,
    ReportRequest,
    Within,
)
from app.schemas.job import JobPublic

router = APIRouter(prefix="/discovery", tags=["discovery"])
KEY = [Depends(require_api_key)]


@router.get(
    "/papers",
    response_model=Page[FoundPaper],
    summary="Find a paper by its words or its meaning",
    description="Searches every paper Discover has seen, or only those of your digests or your "
    "saved ones. Without `q`, the papers of your digests, newest first.",
)
def find_papers(
    session: SessionDep,
    embedder: EmbedderDep,
    q: Annotated[str, Query(max_length=200)] = "",
    within: Within = "all",
    limit: LimitDep = 20,
    offset: OffsetDep = 0,
) -> Page[FoundPaper]:
    items, total = find.find(
        session, q.strip(), within, embedder=embedder, limit=limit, offset=offset
    )
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/papers/{paper_id}", response_model=DiscoveryPaperPublic, summary="One paper")
def read_paper(paper_id: uuid.UUID, session: SessionDep) -> DiscoveryPaperPublic:
    return paper_public(session, get_paper(session, paper_id))


@router.get(
    "/papers/{paper_id}/explanations",
    response_model=list[ExplanationPublic],
    summary="What was explained about a paper",
)
def list_explanations(paper_id: uuid.UUID, session: SessionDep) -> list[ExplanationPublic]:
    paper = get_paper(session, paper_id)
    return [
        ExplanationPublic(
            id=row.id,
            kind=row.kind,
            question=row.question or None,
            created_at=row.created_at,
            **row.body,
        )
        for row in explanations.of_paper(session, paper.id)
    ]


@router.post(
    "/papers/{paper_id}/explanations",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Explain a paper simply, draw it, or answer a question about it",
    description="Queues `explain_pick`; its result names the explanation. The same request "
    "made again replaces the earlier one.",
)
def explain(paper_id: uuid.UUID, body: ExplainRequest, session: SessionDep) -> JobPublic:
    paper = get_paper(session, paper_id)
    return JobPublic.model_validate(explanations.ask(session, paper, body.kind, body.question))


@router.post(
    "/papers/{paper_id}/cards",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Remember a paper",
    description="Keeps one question about it, first asked tomorrow, then when FSRS says.",
)
def remember(
    paper_id: uuid.UUID, body: RememberRequest, session: SessionDep
) -> DiscoveryPaperPublic:
    paper = get_paper(session, paper_id)
    cards.remember(session, paper, body.explanation_id)
    return paper_public(session, paper)


@router.delete(
    "/papers/{paper_id}/cards",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Stop asking about a paper",
)
def forget(
    paper_id: uuid.UUID, session: SessionDep, explanation_id: uuid.UUID | None = None
) -> DiscoveryPaperPublic:
    paper = get_paper(session, paper_id)
    cards.forget(session, paper, explanation_id)
    return paper_public(session, paper)


@router.post(
    "/papers/{paper_id}/refresh",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Write a paper's overview or connections again",
    description="Queues `refresh_pick`. What you marked as wrong is told to the model.",
)
def refresh_part(paper_id: uuid.UUID, body: RefreshRequest, session: SessionDep) -> JobPublic:
    return JobPublic.model_validate(refresh.ask(session, get_paper(session, paper_id), body.part))


@router.put(
    "/papers/{paper_id}/reports",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Mark a text about a paper as wrong",
    description="Its overview, its connections or an explanation. The text is no longer used as "
    "evidence for answers, and the model is told when it writes it again.",
)
def report(paper_id: uuid.UUID, body: ReportRequest, session: SessionDep) -> DiscoveryPaperPublic:
    paper = get_paper(session, paper_id)
    reports.report(session, paper, body.source_key, body.problem, body.note)
    return paper_public(session, paper)


@router.delete(
    "/papers/{paper_id}/reports/{source_key}",
    response_model=DiscoveryPaperPublic,
    dependencies=KEY,
    summary="Take a report back",
)
def take_report_back(
    paper_id: uuid.UUID, source_key: str, session: SessionDep
) -> DiscoveryPaperPublic:
    paper = get_paper(session, paper_id)
    reports.take_back(session, paper, source_key)
    return paper_public(session, paper)


@router.post(
    "/answers",
    response_model=AnswerPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=KEY,
    summary="Answer the digest's question, or skip it",
    description="Queues `grade_answer`; ask for the answer again until its `state` is `graded`.",
)
def answer(body: AnswerRequest, session: SessionDep) -> AnswerPublic:
    paper = get_paper(session, body.paper_id)
    row = quiz.give(session, paper, body.kind, body.source_key, body.answer)
    return quiz.public(session, row)


@router.get("/answers/{answer_id}", response_model=AnswerPublic, summary="An answer and its grade")
def read_answer(answer_id: uuid.UUID, session: SessionDep) -> AnswerPublic:
    return quiz.public(session, quiz.get_answer(session, answer_id))


@router.post(
    "/answers/{answer_id}/grade",
    response_model=AnswerPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=KEY,
    summary="Try a grade that failed again",
)
def grade_again(answer_id: uuid.UUID, session: SessionDep) -> AnswerPublic:
    row = quiz.get_answer(session, answer_id)
    if row.verdict is None:
        quiz.queue_grade(session, row)
    return quiz.public(session, row)
