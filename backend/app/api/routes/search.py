"""Search (§10, §13): address-first routing, two-tier hybrid search, cited answers.

* `POST /search` — grouped results. Read-only, so no API key; rules-only routing keeps it
  model-free and fast.
* `POST /search/answer` — Server-Sent Events: `status`, `hits`, then `answer` or `error`.
  It spends model runs, so it is guarded by the API key like any write. Its router may
  ask the explore tier when no rule fires (bounded by `ROUTER_TIMEOUT_SECONDS`).
* `GET /search/suggest?q=` — typeahead from Postgres.
* `/search/answers` — the answers you saved.

Docs: https://fastapi.tiangolo.com/tutorial/server-sent-events/ (SSE with POST)
"""

import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlmodel import Session

from app.api.deps import LimitDep, OffsetDep, SessionDep
from app.core.security import require_api_key
from app.db.session import get_engine
from app.distillation.application.model_runner import ModelRunner
from app.distillation.infrastructure.factory import make_runner
from app.retrieval.application import saved_answers, suggest
from app.retrieval.application.router import QueryRouter
from app.retrieval.infrastructure.embedding import Embedder, get_embedder
from app.schemas.common import Page
from app.schemas.saved_answer import AnswerMark, SaveAnswerRequest, SavedAnswerPublic
from app.schemas.search import SearchRequest, SearchResponse, SuggestResponse

router = APIRouter(prefix="/search", tags=["search"])

ROUTER_TIMEOUT_SECONDS = 20
# One answer is one model run; bounded so a stream (and a reload waiting on it) is too.
ANSWER_TIMEOUT_SECONDS = 180


@lru_cache
def get_search_router() -> QueryRouter:
    """Rules only: `/search` never waits on a model."""
    return QueryRouter()


@lru_cache
def get_answer_router() -> QueryRouter:
    """Rules, then a short, cached explore-tier classification."""
    return QueryRouter(make_runner(timeout_seconds=ROUTER_TIMEOUT_SECONDS))


@lru_cache
def get_answer_runner() -> ModelRunner:
    return make_runner(timeout_seconds=ANSWER_TIMEOUT_SECONDS)


def get_search_embedder() -> Embedder:
    return get_embedder()


EmbedderDep = Annotated[Embedder, Depends(get_search_embedder)]


@router.post("", response_model=SearchResponse, summary="Search the library")
def search_library(
    body: SearchRequest,
    session: SessionDep,
    embedder: EmbedderDep,
    query_router: Annotated[QueryRouter, Depends(get_search_router)],
) -> SearchResponse:
    """Route the query (addressed, lexical, discovery, synthesis) and return hits grouped
    by document. Addressed queries return the tree node and its approved artifacts.

    Qdrant is opened only for vector intents: addressed and lexical queries work without
    it, and vector queries degrade to no groups with `index_state` `empty` / `unavailable`."""
    from app.retrieval.application import search

    return search.run(session, body, router=query_router, embedder=embedder).response


@router.post(
    "/answer",
    response_class=EventSourceResponse,
    dependencies=[Depends(require_api_key)],
    summary="Stream a cited answer (SSE)",
)
def answer_question(
    body: SearchRequest,
    embedder: EmbedderDep,
    query_router: Annotated[QueryRouter, Depends(get_answer_router)],
    runner: Annotated[ModelRunner, Depends(get_answer_runner)],
) -> Iterator[ServerSentEvent]:
    """Events: `status` {stage, message} · `hits` (a `SearchResponse`) · `answer`
    {blocks, sources, dropped_cites, model} with cites `<slug>:<anchor>` · `error`
    {code, message}. The stream ends after `answer` or `error`; the model run is bounded
    (`ANSWER_TIMEOUT_SECONDS`) and skipped once the server is shutting down."""
    from app.retrieval.application import answer

    with Session(get_engine()) as session:
        events = answer.stream(session, body, router=query_router, embedder=embedder, runner=runner)
        for event, payload in events:
            yield ServerSentEvent(event=event, data=payload)


@router.get("/suggest", response_model=SuggestResponse, summary="Typeahead suggestions")
def suggest_terms(
    session: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> SuggestResponse:
    """Document titles, chapter headings and concept names containing `q`."""
    return SuggestResponse(items=suggest.suggest(session, q.strip(), limit=limit))


@router.get("/answers", response_model=Page[SavedAnswerPublic], summary="Answers you saved")
def list_answers(
    session: SessionDep, limit: LimitDep = 20, offset: OffsetDep = 0
) -> Page[SavedAnswerPublic]:
    rows, total = saved_answers.page(session, limit=limit, offset=offset)
    items = [SavedAnswerPublic.model_validate(r) for r in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/answers",
    response_model=SavedAnswerPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key)],
    summary="Save an answer",
    description="Send the `answer` event back with its question. It is then found by later "
    "searches; it is never used as evidence for another answer.",
)
def save_answer(body: SaveAnswerRequest, session: SessionDep) -> SavedAnswerPublic:
    return SavedAnswerPublic.model_validate(saved_answers.save(session, body))


@router.get("/answers/{answer_id}", response_model=SavedAnswerPublic, summary="One saved answer")
def get_answer(answer_id: uuid.UUID, session: SessionDep) -> SavedAnswerPublic:
    return SavedAnswerPublic.model_validate(saved_answers.get(session, answer_id))


@router.put(
    "/answers/{answer_id}/mark",
    response_model=SavedAnswerPublic,
    dependencies=[Depends(require_api_key)],
    summary="Mark a saved answer as wrong, or take that back",
)
def mark_answer(answer_id: uuid.UUID, body: AnswerMark, session: SessionDep) -> SavedAnswerPublic:
    row = saved_answers.mark(session, answer_id, body.problem, body.note)
    return SavedAnswerPublic.model_validate(row)


@router.delete(
    "/answers/{answer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_api_key)],
    summary="Forget a saved answer",
)
def forget_answer(answer_id: uuid.UUID, session: SessionDep) -> Response:
    saved_answers.forget(session, answer_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
