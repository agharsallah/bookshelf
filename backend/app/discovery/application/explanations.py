"""Explanations made when you ask (docs/DISCOVERY.md §11): from zero, as a picture, or the answer
to your question.

    POST …/explanations → `explain_pick` job → full text (else the abstract) → the kind's skill
      → drawings and numbers checked → discovery_explanations

Asking for one that exists replaces it once the new one is ready.
"""

import hashlib
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application import reports
from app.discovery.application.skillrun import Metered, discovery_skill, run_skill, version_tag
from app.discovery.application.write import MAX_AUTHORS
from app.discovery.domain.explanation import (
    SourceCheck,
    drawing_problems,
    has_picture,
    without_cites,
)
from app.discovery.domain.vocabulary import ExplanationKind
from app.discovery.infrastructure.fulltext import FullTextReader
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.application.model_runner import ModelRunner, OutputError
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind
from app.models import DiscoveryExplanation, DiscoveryPaper, Job
from app.models._columns import utcnow
from app.shared.errors import InvalidInputError, NotFoundError

SKILLS = {
    ExplanationKind.SIMPLE: "explain-paper",
    ExplanationKind.VISUAL: "draw-paper",
    ExplanationKind.QUESTION: "ask-paper",
}
PRIORITY = 20  # someone is waiting on the result


def ask(
    session: Session, paper: DiscoveryPaper, kind: ExplanationKind, question: str | None
) -> Job:
    """Queue the explanation, or return the live job already making it. Commits."""
    if not paper.abstract and not paper.arxiv_id and not paper.pdf_url:
        raise InvalidInputError("There is no text of this paper to explain.")
    asked = question or ""
    key = hashlib.sha256(f"{paper.id}\n{kind.value}\n{asked}".encode()).hexdigest()
    payload = {"paper_id": str(paper.id), "kind": kind.value, "question": asked}
    job, _ = enqueue_or_live(
        session,
        JobSpec(kind=JobKind.EXPLAIN_PICK, input_hash=key, payload=payload, priority=PRIORITY),
    )
    return job


def of_paper(session: Session, paper_id: uuid.UUID) -> Sequence[DiscoveryExplanation]:
    return session.exec(
        select(DiscoveryExplanation)
        .where(DiscoveryExplanation.paper_id == paper_id)
        .order_by(col(DiscoveryExplanation.created_at))
    ).all()


def get_explanation(
    session: Session, paper_id: uuid.UUID, explanation_id: uuid.UUID
) -> DiscoveryExplanation:
    row = session.get(DiscoveryExplanation, explanation_id)
    if row is None or row.paper_id != paper_id:
        raise NotFoundError(f"Explanation {explanation_id} of this paper does not exist.")
    return row


def request_of(session: Session, job: Job) -> tuple[DiscoveryPaper, ExplanationKind, str]:
    payload = job.payload or {}
    try:
        paper = session.get(DiscoveryPaper, uuid.UUID(str(payload.get("paper_id"))))
        kind = ExplanationKind(str(payload.get("kind")))
    except ValueError as exc:
        raise PermanentJobError(f"{job.kind} needs a paper and a kind, got {payload!r}.") from exc
    if paper is None:
        raise PermanentJobError("The paper to explain no longer exists.")
    return paper, kind, str(payload.get("question") or "")


def run_explain(
    session: Session,
    paper: DiscoveryPaper,
    kind: ExplanationKind,
    question: str,
    *,
    reader: FullTextReader,
    runner: ModelRunner,
) -> tuple[dict[str, Any], int | None]:
    """Write and store one explanation; returns the job's result and the tokens spent."""
    paper_id = paper.id
    release(session)  # no transaction open through the download
    text = reader.read(arxiv_id=paper.arxiv_id, pdf_url=paper.pdf_url)
    if text is None and not paper.abstract:
        raise PermanentJobError("Neither the paper's text nor its abstract could be read.")
    source = SourceCheck(f"{paper.title}\n\n{paper.abstract or ''}\n\n{text or ''}")
    drawn = kind is ExplanationKind.VISUAL
    skill = discovery_skill(SKILLS[kind])

    def drawable(output: dict[str, Any]) -> list[str]:
        found = drawing_problems(output["blocks"])
        if drawn and not has_picture(output["blocks"]):
            found.append("blocks: there is no diagram and no chart")
        return found

    fixing = _correction(session, paper_id, kind, question)
    inputs = {
        "title": paper.title,
        "authors": paper.authors[:MAX_AUTHORS],
        "abstract": paper.abstract,
        "full_text": text,
        **({"question": question} if question else {}),
        **fixing,
    }
    meter = Metered(runner)
    try:
        output = run_skill(
            session,
            skill,
            inputs,
            runner=meter,
            must=drawable,
            should=lambda output: source.problems(output["blocks"]),
        )
    except OutputError as exc:
        raise PermanentJobError(f"{skill.name} gave no usable explanation: {exc}") from exc
    blocks = without_cites(source.keep(output["blocks"]))
    if not blocks or (drawn and not has_picture(blocks)):
        raise PermanentJobError(
            "The numbers or quotes in the reply are not in the paper, so it was not kept."
        )
    body = {
        "title": output["title"],
        "blocks": blocks,
        "check": output["check"],
        "basis": "full_text" if text is not None else "abstract",
    }
    row_id = _store(session, paper_id, kind, question, body, version_tag(skill))
    left_out = len(output["blocks"]) - len(blocks)
    return {"explanation_id": str(row_id), "left_out": left_out}, meter.tokens


def _correction(
    session: Session, paper_id: uuid.UUID, kind: ExplanationKind, question: str
) -> dict[str, Any]:
    """What you said was wrong with the explanation this one replaces."""
    existing = _id_of(session, paper_id, kind, question)
    return reports.correction(session, paper_id, str(existing)) if existing else {}


def _id_of(
    session: Session, paper_id: uuid.UUID, kind: ExplanationKind, question: str
) -> uuid.UUID | None:
    return session.exec(
        select(DiscoveryExplanation.id).where(
            DiscoveryExplanation.paper_id == paper_id,
            DiscoveryExplanation.kind == kind,
            DiscoveryExplanation.question == question,
        )
    ).first()


def _store(
    session: Session,
    paper_id: uuid.UUID,
    kind: ExplanationKind,
    question: str,
    body: dict[str, Any],
    version: str,
) -> uuid.UUID:
    table = DiscoveryExplanation.__table__  # type: ignore[attr-defined]
    fresh = {"body": body, "version": version, "created_at": utcnow()}
    session.execute(
        insert(table)
        .values(id=uuid.uuid4(), paper_id=paper_id, kind=kind.value, question=question, **fresh)
        .on_conflict_do_update(index_elements=["paper_id", "kind", "question"], set_=fresh)
    )
    row_id = _id_of(session, paper_id, kind, question)
    if row_id is None:  # pragma: no cover - the insert above made it
        raise RuntimeError("The explanation was not stored.")
    reports.resolve(session, paper_id, str(row_id))
    session.commit()
    return row_id
