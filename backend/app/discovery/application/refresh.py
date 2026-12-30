"""Write one paper's overview or connections again, when you ask (docs/DISCOVERY.md §12).

POST …/refresh → `refresh_pick` job → overview-paper (with your report, if you made one)
  → relate-paper, since the connections rest on the overview
"""

import uuid
from typing import Any, Literal, cast, get_args

from sqlmodel import Session

from app.discovery.application.connections import connect
from app.discovery.application.explanations import PRIORITY
from app.discovery.application.profile import get_interests
from app.discovery.application.reports import OVERVIEW
from app.discovery.application.skillrun import Metered, discovery_skill
from app.discovery.application.write import OVERVIEW_SKILL, write_overview
from app.discovery.infrastructure.fulltext import FullTextReader
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.application.model_runner import ModelRunner, OutputError
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind
from app.models import DiscoveryPaper, Job
from app.retrieval.infrastructure.embedding import Embedder
from app.shared.errors import InvalidInputError

Part = Literal["overview", "connections"]


def ask(session: Session, paper: DiscoveryPaper, part: Part) -> Job:
    """Queue it, or return the live job already doing it. Commits."""
    if part == "connections" and not paper.overview:
        raise InvalidInputError("This paper has no overview to relate to what you know.")
    if not paper.abstract and not paper.arxiv_id and not paper.pdf_url:
        raise InvalidInputError("There is no text of this paper to read.")
    payload = {"paper_id": str(paper.id), "part": part}
    spec = JobSpec(
        kind=JobKind.REFRESH_PICK,
        input_hash=f"{paper.id}:{part}",
        payload=payload,
        priority=PRIORITY,
    )
    return enqueue_or_live(session, spec)[0]


def request_of(session: Session, job: Job) -> tuple[DiscoveryPaper, Part]:
    payload = job.payload or {}
    part = payload.get("part")
    try:
        paper = session.get(DiscoveryPaper, uuid.UUID(str(payload.get("paper_id"))))
    except ValueError:
        paper = None
    if paper is None or part not in get_args(Part):
        raise PermanentJobError(f"{job.kind} needs a paper and a part, got {payload!r}.")
    return paper, cast(Part, part)


def run_refresh(
    session: Session,
    paper: DiscoveryPaper,
    part: Part,
    *,
    reader: FullTextReader,
    embedder: Embedder,
    runner: ModelRunner,
) -> tuple[dict[str, Any], int | None]:
    meter = Metered(runner)
    if part == OVERVIEW:
        skill = discovery_skill(OVERVIEW_SKILL)
        if not write_overview(session, paper, skill, reader=reader, runner=meter):
            raise PermanentJobError("The overview could not be written; the old one is kept.")
    try:
        connect(session, paper, get_interests(session), embedder=embedder, runner=meter)
    except OutputError as exc:
        if part == OVERVIEW:  # what you asked for is there
            return {"overview": True, "connections": False}, meter.tokens
        raise PermanentJobError(f"relate-paper gave no usable reply: {exc}") from exc
    return {"overview": part == OVERVIEW, "connections": True}, meter.tokens
